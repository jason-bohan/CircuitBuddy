"""Verify Organ on the sender/decoder and in the native drawing scene."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "ios/CircuitBuddyDisplay"


def frame(command, *payload):
    return bytes([240, 125, 70, 83, command, *payload, 247])


class OrganSecondScreen(unittest.TestCase):
    def test_sender_and_decoder(self):
        includes = ["platform/fm1-base/" + part for part in ("device", "include", "lib")]
        includes += ["firmware", "firmware/build/gen", str(APP)]
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "organ-sender"
            subprocess.run(
                ["cc", "-std=c11", "-DPLAT_HOST", "-ffunction-sections", "-fdata-sections",
                 "-Wl,--gc-sections", *["-I" + i for i in includes],
                 "tests/firmware/logical_organ_screen.c", str(APP / "LogicalState.c"),
                 "-lm", "-o", str(binary)], cwd=ROOT, check=True)
            subprocess.run([str(binary)], check=True)

    def test_native_scene_and_legacy_fallback(self):
        wire = frame(16, 1, 0) + frame(17, 16, 4, 7, 1, 0)
        base = [32, 0, 70] + [0] * 12
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "organ-scene"
            subprocess.run(
                ["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(APP),
                 *map(str, APP.glob("*.c")), "tests/firmware/iphone_scene_dump.c",
                 "-lm", "-o", str(binary)], cwd=ROOT, check=True)
            for index, name, rate, drawbars in [
                (0, "Flute", "0.7 Hz", (0, 8, 0, 0, 0)),
                (1, "Warm", "3.8 Hz", (4, 8, 5, 0, 0)),
                (2, "Gospel", "3.8 Hz", (6, 8, 6, 4, 1)),
                (3, "Full", "6.7 Hz", (6, 8, 7, 6, 5)),
            ]:
                speed = [0, 65, 65, 127][index]
                scene = subprocess.check_output([binary], input=wire + frame(22, *base, index, speed)).decode()
                for label in ["ORGAN", "K1  Stops", "K2  Rotor", name, rate]:
                    self.assertIn(" " + label + "\n", scene)
                for i, level in enumerate(drawbars):
                    self.assertIn(f"box {125+138*i:.2f} {122+14*level:.2f} 44.00 16.00", scene)
            for tail in [[], [3], [4, 127]]:
                scene = subprocess.check_output([binary], input=wire + frame(22, *base, *tail)).decode()
                self.assertNotIn("K2  Rotor", scene)
                self.assertNotIn("K1  Stops", scene)
