"""Open the native FM-1 Packs screen through the production bridge and a private Rhythm guest."""
from collections import deque
import json
from pathlib import Path
from queue import Empty, Queue
import re
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "rhythm-renode"))
from live_usb_bridge import DEFAULT_HOST_BIN, LiveRhythmBridge, encode_midi_bytes_to_usb_packets, to_wsl_path

PACKS = bytes([240, 125, 67, 66, 113])
OPEN = ["wait 100", "press HOME", "tap EDIT", "release HOME", "wait 50", "expect packs_overlay 1"]
REFRESH = ["tap SEL", "wait 30"]
MAX_GUEST_EXCHANGES = 600
SCAN_DEADLINE_SECONDS = 60
SETTINGS_QUERY = bytes([240, 0, 32, 41, 1, 99, 73, 247])
READY_POLL_MS = 250
READY_BUDGET_MS = 15000


class GuestMidi:
    """Decode cable zero; keep incomplete SysEx across USB reads and pass real-time events immediately."""
    def __init__(self):
        self.partial = bytearray()

    def receive(self, packets):
        for packet in packets:
            pkt = bytes.fromhex(packet)
            if len(pkt) != 4 or pkt[0] >> 4:
                continue
            cin = pkt[0] & 15
            if cin == 15 and pkt[1] in (250, 251, 252):
                yield [pkt[1]]
            elif cin in (4, 5, 6, 7):
                body = pkt[1:4 if cin == 4 else cin - 3]
                if body[0] == 240:
                    self.partial.clear()
                if self.partial or body[0] == 240:
                    self.partial.extend(body)
                    if cin != 4:
                        if self.partial[-1] == 247:
                            yield list(self.partial)
                        self.partial.clear()


class _Lines:
    """Line-oriented child with bounded reads and EOF-driven cleanup."""
    def __init__(self, command, cwd):
        self.process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True, encoding="utf-8")
        self.output = Queue()
        self.reader = Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        try:
            for line in self.process.stdout:
                self.output.put(line.rstrip("\r\n"))
        finally:
            self.output.put(None)

    def send(self, text):
        self.process.stdin.write(text + "\n")
        self.process.stdin.flush()

    def line(self, deadline):
        try:
            line = self.output.get(timeout=max(0, deadline - monotonic()))
        except Empty:
            raise TimeoutError("A paired emulator process timed out") from None
        if line is None:
            raise RuntimeError("A paired emulator process closed before replying")
        return line

    def close(self):
        try:
            self.process.stdin.close()
        except BrokenPipeError:
            pass
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=3)
        self.reader.join(timeout=1)
        self.process.stdout.close()


def _rows(reply):
    offset, rows = 20, []
    while offset < len(reply) - 1:
        slot, length = reply[offset:offset + 2]
        name = bytes(reply[offset + 2:offset + 2 + length]).decode("ascii")
        rows.append({"slot": slot, "name": name})
        offset += length + 2
    return rows


class PairedPacksSession:
    """One native FM-1 process, Rhythm guest and JS bridge until the session closes.

    Its caller serializes actions. A panel driver takes (guest, action) and returns
    USB IN packets from that guest. Only those observations can change transport.
    """
    def __init__(self, sd_image=None, guest_factory=None, transport_driver=None):
        self.image = Path(sd_image).resolve() if sd_image else None
        self.guest_factory = guest_factory or LiveRhythmBridge
        self.transport_driver = transport_driver
        self.guest = self.adapter = self.fm1 = self.work = None
        self.decoder = GuestMidi()
        self.transport_uncertain = True
        self.read_refusal = None
        self.trace = deque(maxlen=128)
        self.state = {"status": "Unavailable", "detail": "", "png_bytes": None, "pack_names": [], "packs": [],
                      "active_slot": None, "highlighted_slot": None, "session_open": False,
                      "transport_state": "Unknown", "transport_source": "Rhythm panel" if transport_driver else "External MIDI"}

    def snapshot(self):
        return dict(self.state, trace=list(self.trace))

    def close(self):
        self.state["session_open"] = False
        try:
            if self.guest:
                self.guest.close()
        finally:
            self.guest = None
            for name in ("adapter", "fm1"):
                proc = getattr(self, name)
                if proc:
                    proc.close()
                    setattr(self, name, None)
            if self.work:
                self.work.cleanup()
                self.work = None

    def _failure(self, exc):
        self.close()
        self.state.update(status="Unavailable" if isinstance(exc, FileNotFoundError) else "Failed",
                          detail=str(exc), transport_state="Unknown", active_slot=None,
                          highlighted_slot=None, packs=[], pack_names=[])
        return self.snapshot()

    def _fm(self, commands):
        # Stock host script commands, delivered through stdin so serial tags, selected
        # rows and the framebuffer remain those of the same native process.
        tail = ["sysex_out", "expect packs_active >-2", "expect packs_highlight >-2",
                "expect packs_count >-1", "shot packs.png", "echo END_PACKS_BATCH"]
        self.fm1.send("\n".join([*commands, *tail]))
        deadline = monotonic() + 12
        probes, requests = {}, []
        while (line := self.fm1.line(deadline)) != "END_PACKS_BATCH":
            if "FAIL" in line:
                raise RuntimeError("The native FM-1 Packs control check failed: " + line.strip())
            probe = re.match(r"\s*ok (\w+) == (-?\d+)", line)
            if probe:
                probes[probe[1]] = int(probe[2])
            if line.startswith("  sysex< "):
                frame = bytes.fromhex(line[9:])
                if frame.startswith(PACKS):
                    requests.append(frame)
        self.state["png_bytes"] = (Path(self.work.name) / "packs.png").read_bytes()
        return requests, probes

    def _post(self, port, message):
        self.trace.append({"source": "FM-1" if port == "fm1" else "Rhythm", "data": bytes(message).hex(" ")})
        self.adapter.send(json.dumps({"port": port, "bytes": list(message)}))

    def _incoming(self, packets):
        events = []
        for message in self.decoder.receive(packets):
            if message in ([250], [251], [252]):
                self.state["transport_state"] = "Stopped" if message == [252] else "Playing"
                self.transport_uncertain = False
                events.append(message[0])
            self._post("rhythm", message)
        return events

    def _serve_request(self, request):
        self._post("fm1", request)
        deadline = monotonic() + SCAN_DEADLINE_SECONDS
        for _ in range(MAX_GUEST_EXCHANGES):
            if monotonic() >= deadline:
                raise TimeoutError("A paired emulator process timed out")
            packet = json.loads(self.adapter.line(deadline))
            if packet["port"] == "directory-error":
                self.read_refusal = packet["code"]
                continue
            port, data = packet["port"], bytes(packet["bytes"])
            self.trace.append({"source": "Bridge → " + port, "data": data.hex(" ")})
            if port == "fm1":
                if not data.startswith(PACKS + bytes([2, 1])) or data[7:12] != request[7:12]:
                    raise RuntimeError("The bridge returned a stale or invalid Packs page")
                return data
            if port != "rhythm":
                raise RuntimeError("Unknown Packs MIDI destination")
            self._incoming(self.guest.send_usb_midi(encode_midi_bytes_to_usb_packets(data), tick_ms=100))
        raise RuntimeError("Packs request exceeded the guest exchange limit")

    def _update_map(self, requests, expected_op):
        # An automatic status poll can already be pending when SEL queues a refresh.
        # Deliver both requests in native order, each with its own transaction tag.
        seen = False
        for _ in range(4):
            if len(requests) != 1:
                raise RuntimeError("Native FM-1 did not emit a single Packs request")
            request = requests[0]
            seen |= request[5] == expected_op
            reply = self._serve_request(request)
            requests, probes = self._fm(["sysex " + reply.hex(" "), "wait 30"])
            if not requests:
                break
        if requests or not seen:
            raise RuntimeError("Native FM-1 did not complete the requested Packs operation")
        rows = _rows(reply)
        active = reply[13] if reply[13] < 32 else -1
        valid_highlights = {row["slot"] for row in rows} or {-1}
        if (probes.get("packs_count") != reply[14] or probes.get("packs_active") != active
                or probes.get("packs_highlight") not in valid_highlights):
            raise RuntimeError("Native FM-1 did not accept the advertised directory")
        self.state.update(packs=rows, pack_names=[row["name"] for row in rows],
                          active_slot=None if active == -1 else active,
                          highlighted_slot=probes["packs_highlight"] if rows else None)
        return reply

    def open(self):
        if self.state["session_open"]:
            return self.snapshot()
        self.trace.clear()
        self.decoder = GuestMidi()
        self.transport_uncertain = True
        self.state.update(transport_state="Unknown", png_bytes=None)
        try:
            self.work = tempfile.TemporaryDirectory(prefix="cb-packs-fm1-")
            command = ["stdbuf", "-oL", to_wsl_path(DEFAULT_HOST_BIN), "/dev/stdin", to_wsl_path(self.work.name)]
            if sys.platform == "win32":
                # WSL interop stdin cannot be reopened as a script. Give the host
                # a Linux pipe and keep the Windows launcher out of the temp cwd.
                command = ["wsl", "-e", "sh", "-c", 'cd "$1" && cat | stdbuf -oL "$2" /dev/stdin .',
                           "packs", to_wsl_path(self.work.name), to_wsl_path(DEFAULT_HOST_BIN)]
            self.fm1 = _Lines(command, ROOT if sys.platform == "win32" else self.work.name)
            requests, _ = self._fm(OPEN)
            node = shutil.which("node") or shutil.which("node.exe")
            if not node:
                raise FileNotFoundError("Install Node.js to run the CircuitBuddy Packs bridge")
            self.guest = self.guest_factory(sd_image=self.image)
            self.guest.start()
            identity = self.guest.enum_info or {}
            if (identity.get("vid"), identity.get("pid")) != ("1235", "0138"):
                raise RuntimeError("Rhythm USB identity did not match 1235:0138")
            self.adapter = _Lines([node, "tools/emulation_dashboard/paired_packs_bridge.mjs"], ROOT)
            self._incoming([*self.guest.initial_packets, *self.guest.tick(50)])
            self._update_map(requests, 0)
            self.state["session_open"] = True
            return self.refresh()
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
            return self._failure(exc)

    def refresh(self):
        if not self.state["session_open"]:
            raise RuntimeError("Open a paired Packs session before refreshing")
        try:
            self._incoming(self.guest.tick(50))
            requests, _ = self._fm(REFRESH)
            self.read_refusal = None
            reply = self._update_map(requests, 1)
            flags = reply[12]
            if flags & 2:
                self.state.update(status="Blocked", detail="The FM-1 shows STOP RHYTHM FIRST. "
                                  "The bridge needs a Stop from this Rhythm guest before scanning the card.",
                                  packs=[], pack_names=[], highlighted_slot=None)
            elif flags & 4 or not flags & 1:
                detail = "Packs opened. The Rhythm directory read did not complete."
                if self.read_refusal is not None:
                    detail = f"The Rhythm refused the SD file session ({self.read_refusal:02X})."
                self.state.update(status="Blocked", detail=detail,
                                  packs=[], pack_names=[], highlighted_slot=None)
            else:
                self.state.update(status="Passed", detail=f"The FM-1 accepted {reply[14]} Rhythm directory entries. "
                                  f"The first page shows {len(self.state['packs'])}. Its Packs map is view-only.")
            return self.snapshot()
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
            return self._failure(exc)

    def _await_guest(self):
        # A card guest reads the card and loads its sound chip before it answers USB MIDI.
        # A panel tap before then is lost, so wait for a reply to the settings query first.
        for _ in range(READY_BUDGET_MS // READY_POLL_MS):
            packets = self.guest.send_usb_midi(encode_midi_bytes_to_usb_packets(SETTINGS_QUERY), tick_ms=READY_POLL_MS)
            answered = any(packet[1] in "4567" for packet in packets)  # a SysEx CIN, not only a clock byte
            self._incoming(packets)
            if answered:
                return
        raise RuntimeError("The Rhythm guest did not answer USB MIDI before the transport tap")

    def _gesture(self, action):
        self.adapter.send(json.dumps({"port": "transport-request"}))
        self.transport_uncertain = True
        if self.transport_driver:
            packets = self.transport_driver(self.guest, action)
        else:
            target = bytes([250 if action == "play" else 252])
            self.trace.append({"source": "Bench → rhythm", "data": target.hex()})
            packets = self.guest.send_usb_midi(encode_midi_bytes_to_usb_packets(target), tick_ms=250)
        events = self._incoming(packets)
        events.extend(self._incoming(self.guest.tick(350)))
        return events[-1] if events else None

    def transport(self, action):
        if action not in ("play", "stop") or not self.state["session_open"]:
            raise ValueError("Open a paired session and choose Play or Stop")
        try:
            self._incoming(self.guest.tick(20))
            if self.transport_driver:
                target_state = "Playing" if action == "play" else "Stopped"
                if not self.transport_uncertain and self.state["transport_state"] == target_state:
                    self.state.update(status="Passed", detail=f"The Rhythm already reported {target_state.lower()}.")
                    return self.snapshot()
            initial_stop = self.transport_driver and self.transport_uncertain and action == "stop"
            if self.transport_uncertain:
                self._await_guest()
            event = self._gesture(action)
            corrective_tap = initial_stop and event in (250, 251)
            if corrective_tap:
                # A private, initially stopped guest just started on its single toggle.
                # Send exactly one corrective tap after the genuine start/continue.
                event = self._gesture("stop")
            reported = event in ((250, 251) if action == "play" else (252,))
            source = self.state["transport_source"]
            if corrective_tap:
                detail = ("The first tap briefly started the Rhythm. The second tap "
                          + ("confirmed Stop." if reported else "has no confirmed Stop."))
            else:
                detail = (f"{source} {action} confirmed by the Rhythm guest." if reported else
                          f"{source} {action} requested. The Rhythm guest has not confirmed that change.")
            self.state.update(status="Passed" if reported else "Blocked", detail=detail)
            return self.snapshot()
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
            return self._failure(exc)


def open_packs(sd_image=None):
    """One-shot API for automation. Interactive callers keep the session open."""
    session = PairedPacksSession(sd_image=sd_image)
    try:
        return dict(session.open(), session_open=False)
    finally:
        session.close()
