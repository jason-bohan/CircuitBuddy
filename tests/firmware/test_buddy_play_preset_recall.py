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

    def test_no_flash_write_and_simulated_reboot_restores_defaults(self):
        import re

        from test_chord_engine import run
        from test_direct_rhythm import listing
        from test_native_blunt import open_blunt, pack_listing

        beacon = "usbh pkt 0aab7e56"

        def open_pack(rows):
            setup = open_blunt(beacon, "unused")
            return setup[:-len(listing(5, 80, "unused"))] + pack_listing(rows) + ["wait 100"]

        rows = [(3, "03_Ember Bass.wav"), (5, "05_Gilt.wav")]
        script = open_pack(rows) + [
            "turn K1 -27 5", "wait 60", "turn PRESET 1", "wait 90", "turn K1 -72 5",
            "turn PRESET -1", "wait 90", "turn PRESET 1", "wait 90",
            *([beacon, "wait 900"] * 12), "expect store_tries 0", "expect store_writes 0",
            "tap HOME", "wait 60", "reboot", "wait 100",
        ]
        script += open_pack(rows) + ["turn PRESET 1", "wait 100", "expect store_tries 0"]
        out, _, midi = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pairs = re.findall(r"ms: BA (08|1B) ([0-9A-F]{2}) -> USBH", midi)
        self.assertEqual(pairs[-8:], [
            ("08", "03"), ("1B", "64"), ("08", "05"), ("1B", "37"),
            ("08", "03"), ("1B", "7F"), ("08", "05"), ("1B", "7F"),
        ])
