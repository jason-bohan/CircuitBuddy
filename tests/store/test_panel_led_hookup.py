"""Exercise the actual CircuitBuddy firmware frame via the native simulator."""
from pathlib import Path
import subprocess
import tempfile
import unittest


HOST = Path(__file__).resolve().parents[2] / "firmware/build/host/circuitbuddy_host"


@unittest.skipUnless(HOST.is_file(), "build the CircuitBuddy host simulator first")
class PanelLEDHookup(unittest.TestCase):
    def replay(self, *script):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "panel.txt"
            path.write_text("\n".join(script) + "\n")
            run = subprocess.run([str(HOST), str(path), tmp], cwd=tmp,
                                 check=True, capture_output=True, text=True)
        return [line.split() for line in run.stdout.splitlines() if "leds: buttons" in line]

    def test_modes_keys_and_transport(self):
        rows = self.replay(
            "wait 80", "leds", "key 7 down", "wait 60", "leds",
            "key 7 up", "tap FX", "wait 40", "leds",
            "midi USB F8", "wait 30", "leds",
            "midi USB FA", "wait 30", "leds",
            "tap HOME", "midi USB F8", "wait 40", "leds",
            "midi USB FC", "midi USB F8", "wait 40", "leds",
            "midi USB FB", "wait 30", "leds",
            "wait 2100", "midi USB F8", "wait 30", "leds",
        )
        buttons = [set(row[2:row.index("|")]) for row in rows]
        self.assertEqual(buttons, [
            {"HOME"}, {"HOME"}, {"FX"}, {"FX"}, {"FX", "PLAY"},
            {"HOME", "PLAY"}, {"HOME"}, {"HOME", "PLAY"}, {"HOME"},
        ])
        self.assertEqual(rows[0][rows[0].index("white") + 1], "." * 16)
        self.assertEqual(rows[1][rows[1].index("white") + 1].count("#"), 1)
        self.assertEqual(rows[2][rows[2].index("white") + 1], "." * 16)

    def test_sounding_notes_light_their_keys(self):
        rows = self.replay(
            "wait 80", "leds",
            "midi USB 9E 3B 64", "wait 40", "leds",      # primary WTS stream
            "midi USB 8E 3B 00", "wait 40", "leds",
            "midi USB 98 41 64", "wait 40", "leds",      # a synth slot's stream
            "key 2 down", "wait 40", "leds",             # held and sounding together
            "key 2 up", "midi USB B8 7B 00", "wait 40", "leds",   # all notes off
            "midi USB 9E 3B 64", "midi USB FA", "midi USB FC", "wait 40", "leds",
        )
        lit = [row[row.index("white") + 1] + row[row.index("black") + 1] for row in rows]
        self.assertEqual([keys.count("#") for keys in lit], [0, 1, 0, 1, 2, 0, 0])
        self.assertNotEqual(lit[1], lit[3])

    def test_local_record_does_not_light_play(self):
        rows = self.replay(
            "wait 80", "sysex f0 7d 43 42 41 04 03 f7", "wait 40",
            "tap REC", "wait 60", "leds", "tap REC", "wait 60", "leds",
        )
        buttons = [set(row[2:row.index("|")]) for row in rows]
        self.assertEqual(len(buttons), 2)
        self.assertIn("REC", buttons[0])
        self.assertNotIn("PLAY", buttons[0])
        self.assertNotIn("REC", buttons[1])
