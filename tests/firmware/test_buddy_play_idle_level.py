"""A finished Buddy Play voice must not leave the Rhythm's saved mixer trim silent."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

import test_native_blunt as blunt


def ordered_events(midi):
    return [(int(s, 16), int(k, 16), int(v, 16)) for s, k, v in
            re.findall(r"ms: ([89B][0-9A-F]) ([0-9A-F]{2}) ([0-9A-F]{2}) -> USBH", midi, re.I)]


class BuddyPlayIdleLevel(unittest.TestCase):
    def play(self, steps, lanes=(4, 5, 6)):
        return blunt.BuddyPlayKnobs().play(steps, lanes=lanes)

    def assert_restored(self, midi, channel=3, output=100):
        events = ordered_events(midi)
        end = max(i for i, (s, _, _) in enumerate(events) if s == 0x80 + channel)
        before = [v for s, k, v in events[:end] if s == 0xb0 + channel and k == 29]
        after = [v for s, k, v in events[end+1:] if s == 0xb0 + channel and k == 29]
        self.assertLess(before[-1], output, midi)
        self.assertEqual(after, [output], midi)
        self.assertFalse(any(s != 0xb0 + channel and s & 0xf0 == 0xb0 and k == 29 for s, k, _ in events), midi)

    def test_compiled_queue_retry_and_context_invalidation(self):
        source = Path(__file__).with_name("buddy_play_idle_level_test.c")
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder) / "buddy-idle-level"
            subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function",
                            str(source), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)

    def test_completed_release_restores_only_the_used_track(self):
        midi = self.play(["turn SELECT 2", "turn K4 -40 5", "turn SELECT -1", "turn K4 40 5",
                          "key 7 down", "wait 100", "key 7 up", "wait 1500"])
        self.assert_restored(midi, output=60)

    def test_zero_release_and_quiet_sustain_restores_output(self):
        midi = self.play(["turn SELECT 1", "turn K3 -127 2", "turn K4 -38 2",
                          "key 7 down", "wait 200", "key 7 up", "wait 100"])
        self.assert_restored(midi)

    def test_home_stops_voice_before_restoring_output(self):
        midi = self.play(["turn SELECT 1", "turn K1 100 2", "key 7 down", "wait 70", "tap HOME", "wait 100"])
        self.assert_restored(midi)

    def test_new_mono_note_does_not_restore_level_between_attacks(self):
        midi = self.play(["turn SELECT 1", "turn K1 100 2", "turn K4 -38 2",
                          "key 7 down", "wait 70", "key 9 down", "wait 70",
                          "key 7 up", "key 9 up", "wait 100"], lanes=(4,))
        events = ordered_events(midi)
        first_off = events.index((0x83, 60, 0))
        second_on = next(i for i, (s, k, _) in enumerate(events) if s == 0x93 and k == 62)
        self.assertFalse(any(s == 0xb3 and k == 29 and v == 100 for s, k, v in events[first_off:second_on]))
        self.assert_restored(midi)

    def test_project_switch_releases_without_writing_old_trim(self):
        beacon, pulse, _ = blunt.announcement((4,))
        out, _, midi = blunt.run(blunt.open_blunt(beacon, "80_Blunt.wav") +
                                  ["turn SELECT 1", pulse, "turn K1 100 2", pulse,
                                   "key 7 down", "wait 60", pulse, "usbh pkt 0ccf0600",
                                   "wait 100", "expect bp_ready 0"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        events = ordered_events(midi)
        off = events.index((0x83, 60, 0))
        self.assertFalse(any(s == 0xb3 and k == 29 for s, k, _ in events[off+1:]), midi)

    def test_unverified_single_track_one_shot_mode_does_not_raise_level(self):
        beacon, pulse, _ = blunt.announcement((4,))
        out, _, midi = blunt.run(blunt.open_blunt(beacon, "80_Switchyard.wav") +
                                  ["turn SELECT 1", pulse, "turn K1 100 2", pulse,
                                   "turn K4 -38 2", pulse, "key 7 down", "wait 60",
                                   "key 7 up", pulse, "wait 80"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        events = ordered_events(midi)
        off = events.index((0x83, 60, 0))
        self.assertFalse(any(s == 0xb3 and k == 12 for s, k, _ in events), midi)
        self.assertFalse(any(s == 0xb3 and k == 29 for s, k, _ in events[off+1:]), midi)
