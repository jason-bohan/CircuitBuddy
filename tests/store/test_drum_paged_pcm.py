# SPDX-License-Identifier: MPL-2.0
"""Compile and compare opt-in paged kit voices with the ordinary PCM mixer."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class PagedDrumPCM(unittest.TestCase):
    def test_noncontiguous_pages_match_contiguous_audio(self):
        with tempfile.TemporaryDirectory() as scratch:
            exe = Path(scratch) / "paged_kit"
            subprocess.run(
                ["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                 "-fsanitize=address,undefined", "tests/firmware/drum_paged_pcm_test.c", "-o", str(exe)],
                cwd=ROOT, check=True,
            )
            subprocess.run([str(exe)], check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
