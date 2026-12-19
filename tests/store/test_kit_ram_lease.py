# SPDX-License-Identifier: MPL-2.0
"""Native reservation and audio-boundary retirement; no shipping caller yet."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class KitRAMLease(unittest.TestCase):
    def test_transaction_priority_and_retirement(self):
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "kit_ram_lease"
            subprocess.run(
                ["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pthread",
                 "-fsanitize=address,undefined", "tests/firmware/kit_ram_lease_test.c", "-o", str(exe)],
                cwd=ROOT, check=True,
            )
            subprocess.run([str(exe)], check=True, timeout=10)

    def test_dimensions_match_current_firmware_ram(self):
        src = (ROOT / "firmware/kit-ram-lease.h").read_text()
        track = (ROOT / "firmware/track-audio.h").read_text()
        kit = (ROOT / "firmware/fm1-kit.h").read_text()

        def constant(text, name):
            return int(re.search(rf"\b{name}\s*(?:=\s*)?(\d+)\b", re.sub(r"(?<=\d)u\b", "", text))[1])

        page = constant(src, "KIT_RAM_PAGE_FRAMES")
        self.assertEqual(page, constant(track, "TRACK_BLOCK"))
        self.assertEqual(constant(src, "KIT_RAM_CLIP_PAGES"), constant(track, "TRACK_POOL"))
        self.assertEqual(page * constant(src, "KIT_RAM_OWN_PAGES"), constant(kit, "KIT_POOL_FRAMES"))


if __name__ == "__main__":
    unittest.main()
