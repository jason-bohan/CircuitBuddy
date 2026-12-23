"""The hub setup in one run: the FM-1 hosts the Rhythm over USB (a powered hub or a
direct cable) and no laptop bridge runs (docs/LINKED_ROUTE_TESTS.md, "Hub rig").

The shipped Buddy Grid module (rhythm-companion/02cbgrid.mod) runs in Unicorn through
tools/rhythm_standin.py. Every MIDI word it sends goes to the FM-1 host simulator
exactly as the FM-1's USB host would receive it (`usbh pkt`), interleaved with the
Rhythm's frames in FM-1 time. Nothing in between is written by hand, and nothing
answers on the bridge's behalf, so a feature that only the bridge implements fails here.

The FM-1 runs as a script (the host simulator's `usbh` commands exist only there), so a
rig collects steps and runs them once: build the steps, then call run(). Each expect()
becomes an `expect` line and run() returns the values the FM-1 reported. Messages the
FM-1 sends back to the Rhythm are counted by the simulator (`usbh_out`) but not fed
back into the module yet.

Typical use:

    rig = HubRig()
    rig.rhythm_tap(SAMPLE); rig.rhythm_tap(2)       # Sample, then number 3
    rig.expect("cb_page", CB_SLOT)
    rig.fm1("spin SELECT 2", "tap SEL")
    rig.expect("hub_kind3", 4)
    result = rig.run()
    assert not result.failures, result.failures
"""
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
HOST = ROOT / "firmware/build/host/circuitbuddy_host"

# Rhythm buttons as the module numbers them (tools/rhythm_standin.py)
SAMPLE, NOTE, PATTERNS, DOWN, UP = 8, 9, 13, 19, 20
FRAME_MS = 10        # one host frame, about 10.6 ms at 94 Hz
HOLD_MS = 450        # longer than Buddy Grid's 33-frame hold

# FM-1 hosting a USB MIDI device named Circuit Rhythm (tests/bench/test_direct_rhythm.py)
CONNECT = ["press ENV", "wait 1300", "release ENV", "usbh plug Circuit_Rhythm", "wait 220",
           "expect direct_connected 1"]


class Result:
    def __init__(self, stdout, midi):
        self.stdout, self.midi = stdout, midi
        self.failures = [line for line in stdout.splitlines() if "FAIL" in line]

    def values(self, name):
        """Every value the FM-1 reported for expect(name, ...), in order."""
        return [int(m.group(1) or m.group(2)) for m in re.finditer(
            rf"^\s*(?:ok {re.escape(name)} == (-?\d+)|FAIL expect {re.escape(name)} == -?\d+, got (-?\d+))",
            self.stdout, re.M)]


class HubRig:
    def __init__(self, settle_frames=20):
        try:
            from rhythm_standin import RhythmStandin
        except ModuleNotFoundError as exc:
            if exc.name == "unicorn":
                raise unittest.SkipTest("The Rhythm stand-in needs Unicorn") from exc
            raise
        if not HOST.exists():
            raise unittest.SkipTest("Build the host first: python platform/fm1-base/tools/build.py firmware --host")
        self.rhythm = RhythmStandin()
        self.script = list(CONNECT)
        self.sent = []          # every word the Rhythm sent the FM-1, as [status, d1, d2]
        self.frames(settle_frames)

    # --- the Rhythm ----------------------------------------------------------
    def _send(self, messages):
        for status, d1, d2 in messages:
            self.sent.append([status, d1, d2])
            cin = status >> 4
            self.script.append("usbh pkt " + bytes([cin, status, d1, d2]).hex())

    def frames(self, n=1):
        """n Rhythm frames, with the FM-1 running alongside."""
        for _ in range(n):
            self._send(self.rhythm.frame())
            self.script.append(f"wait {FRAME_MS}")

    def wait(self, ms):
        self.frames(max(1, ms // FRAME_MS))

    def rhythm_press(self, index, down=True):
        self._send(self.rhythm.button(index, down))
        self.frames(2)

    def rhythm_tap(self, index):
        self.rhythm_press(index, True)
        self.rhythm_press(index, False)

    def rhythm_hold(self, index, ms=HOLD_MS):
        self.rhythm_press(index, True)
        self.wait(ms)
        self.rhythm_press(index, False)

    def rhythm_pad(self, index, velocity=96):
        """Press (velocity > 0) or release a pad, 0-31 from the top left."""
        self._send(self.rhythm.pad(index, velocity))
        self.frames(2)

    def rhythm_knob(self, index, delta):
        self._send(self.rhythm.knob(index, delta))
        self.frames(2)

    def rhythm_sysex(self, msg):
        """Inject a SysEx message from the Rhythm into the FM-1's USB host."""
        for i in range(0, len(msg), 3):
            chunk = msg[i:i + 3]
            cin = 4 if i + 3 < len(msg) else 4 + len(chunk)
            if i and (i // 3) % 48 == 0:
                self.script.append("wait 2")
            self.script.append("usbh pkt " + (bytes([cin]) + bytes(chunk).ljust(3, b"\0")).hex())
        self.frames(2)

    def sent_cc(self, control):
        """Values of Buddy Grid's channel-16 words (AF control value) sent so far."""
        return [v for s, c, v in self.sent if s == 0xAF and c == control]

    # --- the FM-1 --------------------------------------------------------------
    def fm1(self, *lines):
        """Raw host-simulator script lines: tap SEL, spin SELECT 2, key 5 100, ..."""
        self.script.extend(lines)
        self.frames(3)

    def expect(self, name, value):
        self.script.append(f"expect {name} {value}")

    def run(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hub.txt"
            path.write_text("\n".join(self.script) + "\n")
            out = subprocess.run([str(HOST), str(path), tmp], cwd=tmp, capture_output=True, text=True, timeout=300)
            midi_log = Path(tmp) / "midi_out.txt"
            return Result(out.stdout + out.stderr, midi_log.read_text() if midi_log.exists() else "")
