"""Drive the FM-1 host, the real bridge and the Rhythm stand-in as one rig
(docs/LINKED_ROUTE_TESTS.md step 1, #540). Messages pass between them only as
each part sends them: nothing between the parts is written by hand."""
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from rhythm_card import SyntheticCard
from rhythm_standin import RhythmStandin

BUILD = ROOT / "platform/fm1-base/tools/build.py"
# The test hub: CB_LINKED_HUB=1 runs every Chain with the FM-1 hosting the Rhythm, as on the
# powered hub, and no bridge between them (docs/LINKED_ROUTE_TESTS.md, "The test hub").
HUB = os.environ.get("CB_LINKED_HUB") == "1"


def hub_covered(by):
    """A test whose checks are the bridge's own messages, reports or storage, for a job the FM-1
    does itself on the hub: skipped on the test hub, where `by` checks that job."""
    import unittest
    return unittest.skipIf(HUB, f"bridge-only checks; on the hub: {by}")


def hub_gap(item):
    """A job only the bridge does today (hub roadmap item `item`): skipped on the test hub, with
    the item in the reason. CB_LINKED_HUB_GAPS=1 runs these too, to see which have started to pass."""
    import unittest
    gaps = os.environ.get("CB_LINKED_HUB_GAPS") == "1"
    return unittest.skipIf(HUB and not gaps, f"bridge-only job on the hub: roadmap item {item}")
BUTTONS = ["FX", "SEL", "ENV", "LFO", "EDIT", "GLO", "HOME", "SAVE", "ARP", "SEQ", "PLAY", "REC", "OCT-", "OCT+"]
ENCODERS = ["SELECT", "ALGO", "PRESET", "K1", "K2", "K3", "K4"]


def node_ok():
    node = shutil.which("node")
    if not node:
        return False
    version = subprocess.run([node, "--version"], check=False, capture_output=True, text=True).stdout.strip()
    return int(version.lstrip("v").split(".")[0] or 0) >= 26


def build_serve_host(folder, hub=None):
    """An isolated FM-1 host build with the simulator-only --serve SysEx path
    (FM1B_COMPANION), as tests/store/test_track_two_capture_order.py builds it."""
    app = Path(folder) / "firmware"
    shutil.copytree(ROOT / "firmware", app, ignore=shutil.ignore_patterns("build"))
    build = BUILD
    if HUB if hub is None else hub:   # the hub needs platform/patches/serve-usb-host.patch: "usbh" while --serve runs
        from build_fm1 import patched_base
        build = patched_base(Path(folder) / "fm1-base") / "tools/build.py"
    companion = Path(folder) / "rhythm-companion"
    companion.mkdir()
    shutil.copy2(ROOT / "rhythm-companion/drum-engine.c", companion / "drum-engine.c")
    result = subprocess.run([sys.executable, str(build), str(app), "--host"], check=False, cwd=ROOT,
                            env={**os.environ, "FM1B_COMPANION": "1"}, capture_output=True, text=True, timeout=180)
    if result.returncode:
        raise AssertionError(result.stdout + result.stderr)
    # Stopgap (#544): see fm1_midi_line_buffer.c for why and the cleaner fix.
    shim = Path(folder) / "fm1_midi_line_buffer.so"
    subprocess.run(["cc", "-shared", "-fPIC", "-O2", "-o", str(shim),
                    str(ROOT / "tests/linked/fm1_midi_line_buffer.c"), "-ldl"], check=True, timeout=60)
    return app / "build/host/circuitbuddy_host", shim


def grid_kit_beacons(ending="idle"):
    """Actual shipped Grid kit state words, isolated from other guest outputs.

    Deliberately take AF112 only, not realtime MIDI or view-navigation words.
    This tests the accepted playing bit independently of host clock routing.
    """
    r = RhythmStandin()
    r.tap(8); r.tap(0); r.frame()
    messages = r.clock(1) + r.clock(2, 0) + r.frame()
    if ending == "idle":
        messages += r.clock(3) + r.frame()
    elif ending == "exit":
        messages += r.tap(1) + r.frame()
    elif ending != "running":
        raise ValueError(ending)
    result = [m for m in messages if m[:2] == [0xaf, 112]]
    expected = [[0xaf, 112, 24]]
    if ending != "running":
        expected += [[0xaf, 112, 16 if ending == "idle" else 0]]
    assert result == expected, result
    return result


def lane_storage(notes=None, pack=7, project=5):
    """Bridge storage for a followed project with Track 3 assigned to Bass.
    notes: {step: {"pitch", "velocity", "gate"}} for its phrase."""
    phrase = {"version": 1, "bars": 1, "notes": {str(k): v for k, v in (notes or {}).items()},
              "chords": {}, "automation": {}}
    slots = [None, {"type": 2, "patch": [32, 1, 70]},
             {"type": 4, "patch": [50, 20, 0, 0, 80, 52, 96, 24, 0, 64], "phrase": phrase}]
    return {"circuitbuddy.rhythm.followProject": json.dumps({"pack": pack, "project": project}),
            f"CircuitBuddy.Slots.{pack}.{project}": json.dumps(slots)}


HUB_CC = {48: "Mixer pan 1", 56: "kit layout", 75: "Save", 80: "knob 1", 92: "Mixer+Note ARP", 93: "number button",
          94: "slot colour", 95: "Mixer tap", 96: "Tune", 108: "engine button", 109: "slot transport",
          110: "kit bars", 111: "Start", 112: "kit state", 113: "held pad 8", 114: "held pads 1-7",
          115: "drum replace", 116: "kit pad", 118: "record notice", 119: "focus", 120: "section cue"}


def hub_label(m):
    """A short name for a message that crosses the hub."""
    s = m[0]
    if s == 0xF0:
        if m[1:6] == [0, 32, 41, 1, 99]:
            return "Novation file/settings SysEx"
        if len(m) > 4 and m[1:4] == [125, 67, 66]:
            return f"CircuitBuddy SysEx {m[4]}"
        return "SysEx"
    if s >= 0xF8:
        return {0xF8: "clock", 0xFA: "start", 0xFB: "continue", 0xFC: "stop"}.get(s, "realtime")
    kind, ch = s & 0xF0, (s & 15) + 1
    if s == 0xAF and len(m) > 1:
        base = max((k for k in HUB_CC if k <= m[1]), default=None)
        name = HUB_CC.get(m[1]) or (f"{HUB_CC[base]} +{m[1] - base}" if base in (48, 56, 80) and m[1] - base < 11 else "")
        return f"Buddy Grid AF {m[1]} {name}".rstrip()
    if s == 0xAD:
        return "roll snapshot"
    return {0x80: "note off", 0x90: "note on", 0xA0: "poly pressure", 0xB0: "CC", 0xC0: "program",
            0xD0: "pressure", 0xE0: "pitch bend"}.get(kind, "") + f" ch {ch}"


class Chain:
    def __init__(self, host, storage, pack=7, card=None, track8_module=None, bridge_options=None, hub=None,
                 hub_project=True):
        host, shim = host if isinstance(host, tuple) else (host, None)
        self.out_dir = tempfile.TemporaryDirectory()
        env = {**os.environ, **({"LD_PRELOAD": str(shim)} if shim else {})}
        self.fm1 = subprocess.Popen([str(host), "--serve", self.out_dir.name], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, text=True, bufsize=1, env=env)
        self.midi_log, self.midi_at = Path(self.out_dir.name) / "midi_out.txt", 0
        self.fm1_midi = []          # the FM-1's non-SysEx MIDI to the computer, as messages
        # The card: a fixture {name, slots, volumes, samples} becomes the followed project on a
        # synthetic card, which the bridge reads over the Rhythm's file SysEx (#592).
        followed = json.loads(storage.get("circuitbuddy.rhythm.followProject") or "{}")
        self.card = SyntheticCard(card, pack=pack, project_slot=followed.get("project", 5))
        self.hub = HUB if hub is None else hub
        self.hub_project = hub_project
        self.hub_log = []           # (FM-1 ms, "R->F" or "F->R", message): everything that crossed the hub
        self._hub_sysex = []
        self._hub_packets_pending = 0
        self.lines = queue.Queue()
        if self.hub:
            self.bridge = None
        else:
            self.bridge = subprocess.Popen(["node", str(ROOT / "tests/linked/bridge-harness.mjs"), json.dumps(storage),
                                            json.dumps(bridge_options or {})],
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
            threading.Thread(target=self._read_bridge, daemon=True).start()
        self.rhythm = RhythmStandin(pack=pack, track8_module=track8_module)
        self.reports, self.to_fm1, self.to_rhythm = [], [], []
        self.fm1_out = []
        self.now = 0
        self.fm1_ms = 0
        self.playing, self.pos = False, 0
        if self.hub:
            self._hub_connect()
        else:
            self._wait_bridge_ready()

    def _read_bridge(self):
        for line in self.bridge.stdout:
            self.lines.put(json.loads(line))

    def _wait_bridge_ready(self):
        # The seeded project follow reads the card over SysEx after "ready". It runs
        # on the bridge's own clock, not the FM-1's, so a slow CI runner could let
        # a test tap the Rhythm before the bridge knew the project. Wait for it.
        while True:
            line = self.lines.get(timeout=20)
            if line.get("ready"):
                if not line.get("following"):
                    return
            elif line.get("followed"):
                return
            else:
                self._route(line)

    # --- the FM-1 ------------------------------------------------------------
    def fm1_cmd(self, line, until, replies=1):
        self.fm1.stdin.write(line + "\n")
        self.fm1.stdin.flush()
        got = []
        while True:
            text = self.fm1.stdout.readline()
            if not text:
                raise AssertionError("FM-1 host stopped")
            got.append(text.rstrip("\n"))
            if until(text):
                replies -= 1
                if not replies:
                    return got

    def fm1_run(self, ms):
        lines = self.fm1_cmd(f"run {ms}", lambda t: t.startswith("ok "))
        if self.hub and ms >= 2:
            # The default host runs its app loop every millisecond; two
            # passes can drain the entire 48-packet admission budget.
            self._hub_packets_pending = 0
        for text in lines:
            if text.startswith("ok "):
                self.fm1_ms = int(text.split()[1])
            if text.startswith("sx "):
                frame = list(bytes.fromhex(text[3:]))
                self.fm1_out.append(frame)
                self.to_bridge("fm", frame)
        self.read_fm1_midi()

    def read_fm1_midi(self):
        """Notes and CCs the FM-1 sent over USB since the last read (midi_out.txt:
        "306 ms: 9E 3A 64 -> USB"). Needs the line-buffer shim to arrive live."""
        if not self.midi_log.exists():
            return
        with open(self.midi_log) as log:
            log.seek(self.midi_at)
            text = log.read()
        complete = text[:text.rfind("\n") + 1]
        self.midi_at += len(complete.encode())
        for line in complete.splitlines():
            match = re.match(r"\d+ ms: ([0-9A-F]{2}) ([0-9A-F]{2}) ([0-9A-F]{2}) ->(.*)", line)
            if match and self.hub and "USBH" in match.group(4).split():
                self._hub_out([int(match.group(i), 16) for i in (1, 2, 3)])
                continue
            if not match or "USB" not in match.group(4).split():
                continue
            status, d1, d2 = (int(match.group(i), 16) for i in (1, 2, 3))
            msg = [status, d1] if status & 0xF0 in (0xC0, 0xD0) else [status] if status >= 0xF8 else [status, d1, d2]
            self.fm1_midi.append(msg)
            self.to_bridge("fm", msg)

    def fm1_value(self, key):
        lines = self.fm1_cmd(f"expect {key} -12345", lambda t: "expect" in t or t.startswith("fail"))
        match = re.search(r"got (-?\d+)", lines[-1])
        if not match:
            raise AssertionError(f"no value for {key}: {lines}")
        return int(match.group(1))

    def fm1_buttons(self, *names):
        mask = 0
        for name in names:
            mask |= 1 << BUTTONS.index(name)
        self.fm1_cmd(f"buttons {mask}", lambda t: t.startswith("ok"))

    def fm1_tap(self, name):
        self.fm1_buttons(name)
        self.pump(40)
        self.fm1_buttons()
        self.pump(40)

    def fm1_key(self, key, velocity):
        """A key on the FM-1 keyboard (0 = up)."""
        self.fm1_cmd(f"key {key} {velocity}", lambda t: t.startswith("ok"))

    def fm1_turn(self, name, steps):
        self.fm1_cmd(f"turn {ENCODERS.index(name)} {steps}", lambda t: t.startswith("ok"))

    # --- the bridge ------------------------------------------------------------
    def to_bridge(self, port, data):
        if self.hub:
            if port == "rhythm":
                self._hub_in(list(data))
            return
        self.bridge.stdin.write(json.dumps({"port": port, "data": list(data)}) + "\n")
        self.bridge.stdin.flush()

    def bridge_storage(self):
        """The bridge's localStorage now, as a dict."""
        if self.hub:
            raise AssertionError("test hub: there is no bridge, so no bridge storage")
        self.drain()
        self.bridge.stdin.write(json.dumps({"storage": True}) + "\n")
        self.bridge.stdin.flush()
        while True:
            line = self.lines.get(timeout=20)
            if "storage" in line:
                return line["storage"]
            self._route(line)

    def _route(self, line):
        if "report" in line:
            self.reports.append(line["report"])
        elif line.get("port") == "fm":
            data = line["data"]
            self.to_fm1.append(data)
            if data[0] == 0xF0:
                self._fm1_sysex(data)
            else:
                cin = data[0] >> 4
                packet = cin | data[0] << 8 | (data[1] if len(data) > 1 else 0) << 16 | (data[2] if len(data) > 2 else 0) << 24
                self.fm1_cmd(f"midi {packet:08x}", lambda t: t.startswith("ok"))
        elif line.get("port") == "rhythm":
            self.to_rhythm.append(line["data"])
            replies = self.card.answer(line["data"])
            for reply in self.rhythm.receive(line["data"]) if replies is None else replies:
                self.to_bridge("rhythm", reply)

    def _fm1_sysex(self, data):
        # "sx" has no answer line in --serve: what it causes comes out on the next run.
        self.fm1.stdin.write("sx " + bytes(data).hex() + "\n")
        self.fm1.stdin.flush()

    def drain(self, wait=0.004):
        if self.hub:
            return
        while True:
            try:
                self._route(self.lines.get(timeout=wait))
            except queue.Empty:
                return

    # --- the test hub ------------------------------------------------------------
    def _hub_connect(self):
        """Hold ENV to make the FM-1 a USB host, then plug in the Rhythm, as on the powered hub."""
        self.fm1_buttons("ENV")
        self.fm1_run(1300)
        self.fm1_buttons()
        self.fm1_run(50)
        self.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        self.fm1_run(400)
        if self.fm1_value("direct_connected") != 1:
            raise AssertionError("test hub: the FM-1 did not connect to the Rhythm")
        # The player then loads the card's project on the Rhythm, which sends its Program Change.
        # The FM-1 knows the project only from that (#520), never from the saved listing, so a
        # test that wants "no project named yet" passes hub_project=False.
        if self.hub_project and self.card.projects:
            self._hub_in([0xCF, min(self.card.projects)])
            self.fm1_run(50)

    def _hub_in(self, msg):
        """A message from the Rhythm into the FM-1's USB host, as USB-MIDI packets."""
        self.hub_log.append((self.fm1_ms, "R->F", msg))
        if msg[0] == 0xF0:
            packets = []
            for i in range(0, len(msg), 3):
                chunk = msg[i:i + 3]
                cin = 4 if i + 3 < len(msg) else 4 + len(chunk)
                packets.append(bytes([cin]) + bytes(chunk).ljust(3, b"\0"))
        else:
            cin = 0xF if msg[0] >= 0xF8 else msg[0] >> 4
            packets = [bytes([cin]) + bytes(msg).ljust(3, b"\0")]
        at = 0
        while at < len(packets):
            # The 64-slot host raw ring silently drops a packet when full,
            # whereas the physical USB host applies bulk backpressure.
            # Budget across messages, not just within a SysEx: a file's
            # size, data and CRC replies can arrive in one burst.
            if self._hub_packets_pending >= 48:
                self.fm1_cmd("run 2", lambda t: t.startswith("ok "))
                self._hub_packets_pending = 0
            # One pipe write per available burst. The host still processes
            # each packet in order and replies once, even on a dropped packet
            # after unplug. Drain every reply before advancing simulated time.
            batch = packets[at:at + 48 - self._hub_packets_pending]
            commands = "\n".join("usbh pkt " + packet.hex() for packet in batch)
            self.fm1_cmd(commands, lambda t: t.startswith(("ok", "fail")), replies=len(batch))
            self._hub_packets_pending += len(batch)
            at += len(batch)

    def _hub_out(self, data):
        """Bytes the FM-1 sent its USB device (midi_out.txt, USBH): whole messages to the card and the module."""
        if self._hub_sysex or data[0] == 0xF0:
            for b in data:
                self._hub_sysex.append(b)
                if b == 0xF7:
                    msg, self._hub_sysex = self._hub_sysex, []
                    self._hub_deliver(msg)
                    break
            return
        status = data[0]
        size = 2 if status & 0xF0 in (0xC0, 0xD0) else 1 if status >= 0xF8 else 3
        self._hub_deliver(data[:size])

    def _hub_deliver(self, msg):
        self.hub_log.append((self.fm1_ms, "F->R", msg))
        self.to_rhythm.append(msg)
        replies = self.card.answer(msg)
        for reply in self.rhythm.receive(msg) if replies is None else replies:
            self._hub_in(reply)

    def hub_log_text(self, last=40):
        """The last messages across the hub, one a line: time, direction, bytes, what they are."""
        return "\n".join(f"{ms:7d} ms {way} {bytes(m[:24]).hex(' ')}{' ...' if len(m) > 24 else ''}  {hub_label(m)}"
                         for ms, way, m in self.hub_log[-last:])

    # --- time ------------------------------------------------------------------
    def pump(self, ms, step=10):
        """Run all three for ms milliseconds of FM-1 time, about one Rhythm frame a step."""
        for _ in range(max(1, ms // step)):
            self.fm1_run(step)
            if self.playing:
                for _ in range(2):   # 120 bpm: a MIDI clock (one bar pulse) every ~20.8 ms
                    if (self.now // 21) != ((self.now + step // 2) // 21):
                        self.pos = (self.pos + 1) % 96
                        for msg in self.rhythm.clock(2, self.pos):
                            self.to_bridge("rhythm", msg)
                        self.to_bridge("rhythm", [0xF8])
                    self.now += step // 2
            else:
                self.now += step
            for msg in self.rhythm.frame():
                self.to_bridge("rhythm", msg)
            self.drain()

    def rhythm_tap(self, index):
        for msg in self.rhythm.tap(index):
            self.to_bridge("rhythm", msg)
        self.pump(30)

    def rhythm_pad(self, index, velocity=96):
        """Press (velocity > 0) or release a Rhythm pad, 0-31 from the top left."""
        for msg in self.rhythm.pad(index, velocity):
            self.to_bridge("rhythm", msg)

    def rhythm_press(self, index, down=True):
        for msg in self.rhythm.button(index, down):
            self.to_bridge("rhythm", msg)

    def rhythm_start(self):
        self.playing, self.pos = True, 0
        for msg in self.rhythm.clock(1) + self.rhythm.clock(2, 0):
            self.to_bridge("rhythm", msg)
        self.to_bridge("rhythm", [0xFA])

    def rhythm_stop(self):
        self.playing = False
        for msg in self.rhythm.clock(3):
            self.to_bridge("rhythm", msg)
        self.to_bridge("rhythm", [0xFC])

    def close(self):
        for proc in (p for p in (self.fm1, self.bridge) if p):
            try:
                proc.stdin.write("quit\n" if proc is self.fm1 else "")
                proc.stdin.close()
            except (BrokenPipeError, ValueError):
                pass
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            proc.stdout.close()
        self.out_dir.cleanup()
