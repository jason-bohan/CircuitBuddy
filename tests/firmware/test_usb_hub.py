# SPDX-License-Identifier: MPL-2.0
"""The FM-1's USB host driver finds the Rhythm through a powered hub.

fm1-base's own driver test, with the 94-byte configuration a physical Rhythm sent through a
powered dock on 2026-12-19 and the status-stage stall that followed it. The driver is another
project's, so the fix is a patch (platform/patches) and this is what keeps it applied."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from build_fm1 import patched_base  # noqa: E402

CC = ["cc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-Wno-unused-variable",
      "-Wno-missing-field-initializers", "-fsanitize=address,undefined", "-Ichip", "-Itests/stub"]


class UsbHub(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.bsp = patched_base(Path(cls.temp.name) / "fm1-base") / "bsp"

    def drive(self, name, *flags):
        exe = Path(self.temp.name) / name
        subprocess.run([*CC, *flags, "tests/usb_host_test.c", "-o", str(exe)], cwd=self.bsp, check=True, timeout=120)
        return subprocess.run([str(exe)], cwd=self.bsp, capture_output=True, text=True, timeout=120)

    def test_rhythm_connects_through_the_hub_after_a_status_stall(self):
        # The firmware builds the driver with the product name on: it needs the name to know a Rhythm.
        for name, flags in (("host", ()), ("host-name", ("-DFELUCCA_USB_HOST_NAME=1",))):
            with self.subTest(name):
                out = self.drive(name, *flags)
                self.assertEqual(out.returncode, 0, (out.stdout + out.stderr)[-3000:])
                self.assertIn("physical Rhythm config behind hub, stalls and short read: OK", out.stdout)
                self.assertIn("USB host: all OK", out.stdout)

    def test_the_replay_fails_on_the_driver_without_the_patch(self):
        driver = self.bsp / "chip/usb_host.c"
        patched = driver.read_bytes()
        self.addCleanup(driver.write_bytes, patched)
        shutil.copy(ROOT / "platform/fm1-base/bsp/chip/usb_host.c", driver)
        out = self.drive("unpatched")
        self.assertNotEqual(out.returncode, 0, "the library may have its own fix now: drop the patch")
        self.assertIn("test_rhythm_physical_config_through_hub", out.stderr)


if __name__ == "__main__":
    unittest.main()
