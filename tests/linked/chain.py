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
from rhythm_card import SyntheticCard  # noqa: E402
from rhythm_standin import RhythmStandin  # noqa: E402

BUILD = ROOT / "platform/fm1-base/tools/build.py"
BUTTONS = ["FX", "SEL", "ENV", "LFO", "EDIT", "GLO", "HOME", "SAVE", "ARP", "SEQ", "PLAY", "REC", "OCT-", "OCT+"]
ENCODERS = ["SELECT", "ALGO", "PRESET", "K1", "K2", "K3", "K4"]


def node_ok():
    node = shutil.which("node")
    if not node:
        return False
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()
    return int(version.lstrip("v").split(".")[0] or 0) >= 26


def build_serve_host(folder):
    """An isolated FM-1 host build with the simulator-only --serve SysEx path
    (FM1B_COMPANION), as tests/store/test_track_two_capture_order.py builds it."""
    app = Path(folder) / "firmware"
    shutil.copytree(ROOT / "firmware", app, ignore=shutil.ignore_patterns("build"))
    companion = Path(folder) / "rhythm-companion"
    companion.mkdir()
    shutil.copy2(ROOT / "rhythm-companion/drum-engine.c", companion / "drum-engine.c")
    result = subprocess.run([sys.executable, str(BUILD), str(app), "--host"], cwd=ROOT,
                            env={**os.environ, "FM1B_COMPANION": "1"}, capture_output=True, text=True, timeout=180)
    if result.returncode:
        raise AssertionError(result.stdout + result.stderr)
    # Stopgap (#544): see fm1_midi_line_buffer.c for why and the cleaner fix.
    shim = Path(folder) / "fm1_midi_line_buffer.so"
    subprocess.run(["cc", "-shared", "-fPIC", "-O2", "-o", str(shim),
                    str(ROOT / "tests/linked/fm1_midi_line_buffer.c"), "-ldl"], check=True, timeout=60)
    return app / "build/host/circuitbuddy_host", shim


def lane_storage(notes=None, pack=7, project=5):
    """Bridge storage for a followed project with Track 3 assigned to Bass.
    notes: {step: {"pitch", "velocity", "gate"}} for its phrase."""
    phrase = {"version": 1, "bars": 1, "notes": {str(k): v for k, v in (notes or {}).items()},
              "chords": {}, "automation": {}}
    slots = [None, {"type": 2, "patch": [32, 1, 70]},
             {"type": 4, "patch": [50, 20, 0, 0, 80, 52, 96, 24, 0, 64], "phrase": phrase}]
    return {"circuitbuddy.rhythm.followProject": json.dumps({"pack": pack, "project": project}),
            f"CircuitBuddy.Slots.{pack}.{project}": json.dumps(slots)}


class Chain:
    def __init__(self, host, storage, pack=7, card=None, track8_module=None, bridge_options=None):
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
        self.bridge = subprocess.Popen(["node", str(ROOT / "tests/linked/bridge-harness.mjs"), json.dumps(storage),
                                        json.dumps(bridge_options or {})],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self.lines = queue.Queue()
        threading.Thread(target=self._read_bridge, daemon=True).start()
        self.rhythm = RhythmStandin(pack=pack, track8_module=track8_module)
        self.reports, self.to_fm1, self.to_rhythm = [], [], []
        self.fm1_out = []
        self.now = 0
        self.playing, self.pos = False, 0
        self._wait_bridge_ready()

    def _read_bridge(self):
        for line in self.bridge.stdout:
            self.lines.put(json.loads(line))

    def _wait_bridge_ready(self):
        while True:
            line = self.lines.get(timeout=20)
            if line.get("ready"):
                return
            self._route(line)

    # --- the FM-1 ------------------------------------------------------------
    def fm1_cmd(self, line, until):
        self.fm1.stdin.write(line + "\n")
        self.fm1.stdin.flush()
        got = []
        while True:
            text = self.fm1.stdout.readline()
            if not text:
                raise AssertionError("FM-1 host stopped")
            got.append(text.rstrip("\n"))
            if until(text):
                return got

    def fm1_run(self, ms):
        for text in self.fm1_cmd(f"run {ms}", lambda t: t.startswith("ok ")):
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
        self.bridge.stdin.write(json.dumps({"port": port, "data": list(data)}) + "\n")
        self.bridge.stdin.flush()

    def bridge_storage(self):
        """The bridge's localStorage now, as a dict."""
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
        while True:
            try:
                self._route(self.lines.get(timeout=wait))
            except queue.Empty:
                return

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
        for proc in (self.fm1, self.bridge):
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
