"""Exercise the FM-1 Buddy Play input loop and outgoing CCs without hardware."""

import subprocess
import tempfile
import unittest
from pathlib import Path


class BuddyPlayPresetRecall(unittest.TestCase):
    def test_two_presets_keep_separate_knobs_during_a_session(self):
        source = Path(__file__).with_name("buddy_play_preset_recall_test.c")
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "buddy_play_preset_recall"
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function",
                 str(source), "-o", str(binary)],
                check=True,
            )
            subprocess.run([str(binary)], check=True, cwd=tmp)
