"""Issue #515: Open FM-1 piano roll (CB_ROLL) for an assigned Formant track."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parents[1]
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from test_fm1_mvp import HOST


def sysex(*body):
    return "sysex " + bytes([240, 125, 67, 66, *body, 247]).hex(" ")


def run_host(lines):
    with tempfile.TemporaryDirectory() as td:
        script = Path(td) / "script.txt"
        script.write_text("\n".join(lines) + "\n")
        proc = subprocess.run(
            [str(HOST), str(script)],
            text=True,
            capture_output=True,
            check=False,
        )
    if proc.returncode != 0:
        raise AssertionError(proc.stdout + proc.stderr)
    return proc.stdout


def roll_snapshot(pitch=64, gate=8):
    notes = [0] * 32
    notes[0] = pitch
    notes[1] = gate
    return [
        sysex(57, 1, 0, 1, 0, 0, 0, 0, 0, 1, *notes),
        sysex(64, 1, 0, 1, 127, 0, 0, 0, pitch, 0, gate, 1),
    ]


class FormantPianoRollTest(unittest.TestCase):
    def test_formant_slot_enters_roll_and_returns_without_closing_formant(self):
        out = run_host([
            "wait 60",
            sysex(65, 7, 8),
            sysex(104, 0, 9, 50, 40, 0),
            "wait 20",
            "expect cb_page 17",
            *roll_snapshot(pitch=64, gate=8),
            "wait 20",
            "expect cb_page 10",
            "key 0 down",
            "wait 20",
            "expect_out USB 9E 35 64",
            "key 0 up",
            "wait 20",
            "expect_out USB 8E 35 00",
            "out",
            "midi USB AD 67 00",
            "wait 20",
            "expect cb_page 17",
        ])
        self.assertIsNone(re.search(r"sysex f0 7d 43 42 69 03 01 f7", out))

    def test_organ_control_in_same_slot(self):
        run_host([
            "wait 60",
            sysex(65, 7, 7),
            "wait 20",
            "expect cb_page 16",
            *roll_snapshot(pitch=62, gate=6),
            "wait 20",
            "expect cb_page 10",
            "midi USB AD 67 00",
            "wait 20",
            "expect cb_page 16",
        ])


if __name__ == "__main__":
    unittest.main()
