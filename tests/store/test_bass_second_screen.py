"""The firmware sends the 303-class Bass fields on ENGINE when the Bass patch changes."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "ios/CircuitBuddyDisplay"


class BassSecondScreen(unittest.TestCase):
    def test_sender_and_decoder(self):
        includes = ["platform/fm1-base/" + part for part in ("device", "include", "lib")]
        includes += ["firmware", "firmware/build/gen", str(APP)]
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "bass-sender"
            subprocess.run(
                ["cc", "-std=c11", "-DPLAT_HOST", "-ffunction-sections", "-fdata-sections",
                 "-Wl,--gc-sections", *["-I" + i for i in includes],
                 "tests/firmware/logical_bass_screen.c", str(APP / "LogicalState.c"),
                 "-lm", "-o", str(binary)], cwd=ROOT, check=True)
            subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    unittest.main()
