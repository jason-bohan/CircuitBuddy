"""Replay display controls with constrained MIDI send space; no device required."""
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class DisplayFeedback(unittest.TestCase):
    def test_latest_control_state_survives_constrained_sender(self):
        inc = ["platform/fm1-base/" + part for part in ("device", "include", "lib")]
        inc += ["firmware", "firmware/build/gen", "ios/CircuitBuddyDisplay"]
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "logical-control-pressure"
            subprocess.run(
                ["cc", "-std=c11", "-DPLAT_HOST", "-ffunction-sections", "-fdata-sections",
                 "-Wl,--gc-sections", *["-I" + path for path in inc],
                 "tests/logical_control_pressure.c", "ios/CircuitBuddyDisplay/LogicalState.c",
                 "-lm", "-o", str(binary)],
                cwd=ROOT, check=True,
            )
            subprocess.run([str(binary)], check=True)
