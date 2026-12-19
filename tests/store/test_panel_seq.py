"""Protect existing native editors while assigning the FM-1 SEQ shortcut."""
import unittest

from test_chord_engine import run, sysex
from test_fm1_mvp import packet


class NativeSequencerNavigation(unittest.TestCase):
    def replay(self, script):
        result, wavs, _ = run(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return wavs

    def test_browser_cancel_drops_late_pcm_and_back_keeps_the_library(self):
        # Pack / file replies use a fresh request token at each level.
        script = [
            "wait 120", "tap EDIT", packet(32, 1, 0, [0, *b"Kit"]),
            packet(35, 1, 1, []), "expect cb_page 2", "tap SEL",
            packet(32, 2, 0, [4, *b"Kick"]), packet(35, 2, 1, []),
            "expect cb_page 3", "expect cb_rows 1",
            "tap SEL", "expect cb_page 3", "tap SEQ", "out",
            # One valid sample for the cancelled LOAD. Without the cancel this
            # would become the waveform page and replace the active sample.
            packet(33, 3, 0, [1, 0, 0, 34, 44, 1, *([32, 96] * 100)]),
            packet(34, 3, 1, [0, 64, 0]), packet(35, 3, 2, []),
            "expect cb_page 3", "expect cb_count 0", "expect cb_rows 1",
            "expect_no_out USB AF 75 02", "expect_no_out USB FA",
            "wait 400", "tap SEQ", "expect cb_page 2",
        ]
        self.replay(script)

    def test_rhythm_roll_opens_without_cutting_held_organ_or_starting_transport(self):
        slot = 3  # Zero-based wire slot (track 4 on the panel).
        script = [
            "wait 100", "master 2200", sysex(74, slot, 7),
            sysex(65, slot, 7), sysex(98, slot, 2, 70),
            "expect cb_page 16", "key 0 down", "wait 90",
            "wav before.wav", "wait 100", "wavstop", "out",
            # A stopped, two-note observation from the Rhythm-owned phrase.
            sysex(57, 4, 0, 1, 0, 0, 5, 0, 0, 1, 60, 8, 64, 12, *([0] * 28)),
            "expect cb_page 10", "expect organ_stops 2", "expect organ_speed 70",
            "expect_no_out USB 8E 35 00", "expect_no_out USB AF 75 02",
            "expect_no_out USB FA", "wav after.wav", "wait 100", "wavstop",
            "key 0 up", "wait 40", "expect_out USB 8E 35 00", "tap PLAY",
            "expect_out USB AF 75 02",
        ]
        wavs = self.replay(script)
        for stage in ("before", "after"):
            self.assertGreater(max(map(abs, wavs[stage][0])), 200, stage)

    def test_crop_cancel_stays_on_sample_and_sends_no_write(self):
        script = [
            "wait 100", sysex(5, 1, 1),
            sysex(52, 0, 4, 0, 127, 4, *b"Kick", *([32, 96] * 100), 1),
            packet(33, 1, 0, [1, 0, 0, 34, 44, 1, *([32, 96] * 100)]),
            packet(34, 1, 1, [0, 64, 0]), packet(35, 1, 2, []),
            "expect cb_page 8", "tap SAVE", "spin SELECT 1", "tap SEQ",
            "expect cb_page 8", "tap SEL",
            # Positive control: a fresh prompt can still save in this fixture.
            "tap SAVE", "spin SELECT 2", "tap SEL", "sysex_out",
        ]
        result, _, _ = run(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        writes = [line.strip() for line in result.stdout.splitlines()
                  if "sysex< F0 7D 43 42 45 " in line]
        self.assertEqual(writes, ["sysex< F0 7D 43 42 45 01 00 01 00 04 02 00 00 7F 7F F7"])
