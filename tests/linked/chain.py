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
    return app / "build/host/circuitbuddy_host"


class Chain:
    def __init__(self, host, storage, pack=7):
        self.out_dir = tempfile.TemporaryDirectory()
        self.fm1 = subprocess.Popen([str(host), "--serve", self.out_dir.name], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, text=True, bufsize=1)
        self.bridge = subprocess.Popen(["node", str(ROOT / "tests/linked/bridge-harness.mjs"), json.dumps(storage)],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self.lines = queue.Queue()
        threading.Thread(target=self._read_bridge, daemon=True).start()
        self.rhythm = RhythmStandin(pack=pack)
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

    def fm1_turn(self, name, steps):
        self.fm1_cmd(f"turn {ENCODERS.index(name)} {steps}", lambda t: t.startswith("ok"))

    # --- the bridge ------------------------------------------------------------
    def to_bridge(self, port, data):
        self.bridge.stdin.write(json.dumps({"port": port, "data": list(data)}) + "\n")
        self.bridge.stdin.flush()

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
            for reply in self.rhythm.receive(line["data"]):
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

    def rhythm_start(self):
        self.playing, self.pos = True, 0
        for msg in self.rhythm.clock(1) + self.rhythm.clock(2, 0):
            self.to_bridge("rhythm", msg)
        self.to_bridge("rhythm", [0xFA])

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
        self.out_dir.cleanup()
