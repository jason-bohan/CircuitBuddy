"""Open the native FM-1 Packs screen through the production bridge and a private Rhythm guest."""
import json
from pathlib import Path
from queue import Empty, Queue
import re
import shutil
import subprocess
import sys
from threading import Thread
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "rhythm-renode"))
from live_usb_bridge import LiveRhythmBridge, encode_midi_bytes_to_usb_packets, run_circuitbuddy_host

PACKS = bytes([240, 125, 67, 66, 113])
OPEN = ["wait 100", "press HOME", "tap EDIT", "release HOME", "wait 50", "expect packs_overlay 1"]
REFRESH = ["tap SEL", "wait 30"]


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


def _host(script):
    result = run_circuitbuddy_host(script + ["echo CB_PACKS_FRAME", "sysex_out", "expect packs_active >-2",
                                            "expect packs_highlight >-2", "expect packs_count >-1"])
    if result["returncode"] or not result["png_bytes"]:
        raise RuntimeError("Native FM-1 Packs controls or LCD capture failed")
    latest = result["stdout"].rsplit("CB_PACKS_FRAME", 1)[-1]
    requests = [bytes.fromhex(frame) for frame in re.findall(r"^  sysex< ([0-9A-F ]+)$", latest, re.M)]
    return result, [frame for frame in requests if frame.startswith(PACKS)]


def _rows(reply):
    offset, rows = 20, []
    while offset < len(reply) - 1:
        slot, length = reply[offset:offset + 2]
        name = bytes(reply[offset + 2:offset + 2 + length]).decode("ascii")
        rows.append({"slot": slot, "name": name})
        offset += length + 2
    return rows


def _read_adapter(stream, responses):
    try:
        for line in stream:
            responses.put(line)
    finally:
        responses.put(None)


def _exchange(guest, process, responses, decoder, request, initial, trace):
    def post(port, message):
        trace.append({"source": "FM-1" if port == "fm1" else "Rhythm", "data": bytes(message).hex(" ")})
        process.stdin.write(json.dumps({"port": port, "bytes": list(message)}) + "\n")
        process.stdin.flush()

    for message in decoder.receive(initial):
        post("rhythm", message)
    post("fm1", request)
    # A one-card directory has bounded traffic. The production bridge owns its
    # MIDI and directory deadlines and returns a status to the actual FM-1.
    deadline = monotonic() + 12
    for _ in range(16):
        try:
            line = responses.get(timeout=max(0, deadline - monotonic()))
        except Empty:
            raise TimeoutError("The Packs bridge timed out waiting for the emulator") from None
        if not line:
            raise RuntimeError("The Packs MIDI adapter exited before replying")
        payload = json.loads(line)
        target, data = payload["port"], bytes(payload["bytes"])
        trace.append({"source": "Bridge → " + target, "data": data.hex(" ")})
        if target == "fm1":
            if not data.startswith(PACKS + bytes([2, 1])) or data[7:12] != request[7:12]:
                raise RuntimeError("The bridge returned a stale or invalid Packs page")
            return data
        if target != "rhythm":
            raise RuntimeError("Unknown Packs MIDI destination")
        incoming = guest.send_usb_midi(encode_midi_bytes_to_usb_packets(data), tick_ms=100)
        for message in decoder.receive(incoming):
            post("rhythm", message)
    raise RuntimeError("Packs request exceeded the guest exchange limit")


def open_packs(sd_image=None):
    """Run HOME+EDIT and SEL on a compiled FM-1. The native Packs overlay is view-only."""
    state = {"status": "Unavailable", "detail": "", "png_bytes": None, "pack_names": [], "packs": [],
             "active_slot": None, "highlighted_slot": None, "trace": []}
    try:
        # Keep a genuine entry frame available even when the guest cannot boot.
        script = list(OPEN)
        host, requests = _host(script)
        state["png_bytes"] = host["png_bytes"]
        node = shutil.which("node") or shutil.which("node.exe")
        if not node:
            raise FileNotFoundError("Install Node.js to run the CircuitBuddy Packs bridge")
        guest = LiveRhythmBridge(sd_image=Path(sd_image).resolve() if sd_image else None)
        try:
            guest.start()
            identity = guest.enum_info or {}
            if (identity.get("vid"), identity.get("pid")) != ("1235", "0138"):
                raise RuntimeError("Rhythm USB identity did not match 1235:0138")
            decoder = GuestMidi()
            adapter = "tools/emulation_dashboard/paired_packs_bridge.mjs"
            with subprocess.Popen([node, adapter], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, encoding="utf-8") as process:
                responses = Queue()
                reader = Thread(target=_read_adapter, args=(process.stdout, responses), daemon=True)
                reader.start()
                try:
                    for op in (0, 1):
                        if len(requests) != 1 or requests[0][5] != op:
                            raise RuntimeError("Native FM-1 did not issue the expected Packs request")
                        extra = guest.initial_packets if op == 0 else []
                        reply = _exchange(guest, process, responses, decoder, requests[0],
                                          [*extra, *guest.tick(50)], state["trace"])
                        script.extend(["sysex_out", "sysex " + reply.hex(" "), "wait 30"])
                        if op == 0:
                            script.extend(REFRESH)
                        host, requests = _host(script)
                        state["png_bytes"] = host["png_bytes"]
                finally:
                    process.stdin.close()
                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=2)
                    reader.join(timeout=1)
        finally:
            guest.close()
        probes = host["probes"]
        rows = _rows(reply)
        active = reply[13] if reply[13] < 32 else -1
        first = rows[0]["slot"] if rows else -1
        if (probes["packs_count"] != reply[14] or probes["packs_active"] != active
                or probes["packs_highlight"] != first):
            raise RuntimeError("Native FM-1 did not accept the advertised directory")
        state.update(packs=rows, pack_names=[row["name"] for row in rows],
                     active_slot=probes["packs_active"] if probes["packs_active"] >= 0 else None,
                     highlighted_slot=probes["packs_highlight"] if probes["packs_highlight"] >= 0 else None)
        flags = reply[12]
        if flags & 2:
            state.update(status="Blocked", detail="Packs opened. The Rhythm guest has not sent MIDI Stop. "
                         "The bridge withheld the card scan and the FM-1 shows STOP RHYTHM FIRST.")
        elif flags & 4 or not flags & 1:
            state.update(status="Blocked", detail="Packs opened. The Rhythm directory read did not complete.")
        else:
            state.update(status="Passed", detail=f"The FM-1 accepted {reply[14]} Rhythm directory entries. "
                         f"The first page shows {len(rows)}. Its Packs map is view-only.")
    except FileNotFoundError as exc:
        state["detail"] = str(exc)
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        state.update(status="Failed", detail=str(exc))
    return state
