"""Exercise Buddy Play's native voice allocator through real host key input."""
import unittest

import test_native_blunt as bench


class BuddyPlayVoices(unittest.TestCase):
    def notes(self, steps, lanes=(5, 6)):
        midi = bench.BuddyPlayKnobs().play(steps, lanes=lanes)
        channels = {3, 4, 10}
        return [(status, pitch) for _, status, pitch in bench.note_events(midi) if status & 15 in channels]

    def test_full_chord_replaces_oldest_and_old_release_cannot_cut_new_voice(self):
        notes = self.notes(["key 7 down", "wait 30", "key 11 down", "wait 30",
                            "key 14 down", "wait 30", "key 7 up", "wait 200",
                            "key 16 down", "wait 30", "key 11 up", "wait 200", "tap HOME"])
        self.assertEqual(notes, [(0x94, 60), (0x9a, 64), (0x84, 60), (0x94, 67),
                                 (0x8a, 64), (0x9a, 69), (0x84, 67), (0x8a, 69)])

    def test_free_lane_before_tail_and_tail_before_held_note(self):
        notes = self.notes(["turn SELECT 1", "turn K4 90 5",
                            "key 7 down", "wait 50", "key 11 down", "wait 50", "key 11 up",
                            "wait 30", "key 14 down", "wait 30", "key 16 down", "wait 40",
                            "tap HOME"], lanes=(4, 5, 6))
        self.assertEqual(notes[:5], [(0x93, 60), (0x94, 64), (0x9a, 67),
                                     (0x84, 64), (0x94, 69)])
        self.assertEqual(notes[5:], [(0x83, 60), (0x84, 69), (0x8a, 67)])

    def test_reused_lower_lane_no_longer_counts_as_oldest(self):
        notes = self.notes(["key 7 down", "wait 30", "key 11 down", "wait 30",
                            "key 7 up", "wait 200", "key 14 down", "wait 30",
                            "key 16 down", "wait 30", "tap HOME"])
        self.assertEqual(notes[:6], [(0x94, 60), (0x9a, 64), (0x84, 60),
                                     (0x94, 67), (0x8a, 64), (0x9a, 69)])

    def test_single_lane_still_replaces_the_current_note(self):
        notes = self.notes(["key 7 down", "wait 30", "key 11 down", "wait 30",
                            "key 7 up", "wait 200", "tap HOME"], lanes=(6,))
        self.assertEqual(notes, [(0x9a, 60), (0x8a, 60), (0x9a, 64), (0x8a, 64)])

    def test_pairs_replace_an_entire_oldest_voice_before_starting_either_side(self):
        beacon, heartbeat, _ = bench.announcement((3, 4, 5, 6))
        setup = bench.open_blunt(beacon, "unused")
        rows = [(3, "03_Blunt.wav"), (4, "04_Blunt R.wav")]
        script = setup[:-len(bench.listing(5, 80, "unused"))] + bench.pack_listing(rows)
        script += ["wait 60", *bench.PAIRS_ON, "key 7 down", "wait 50", "key 11 down", "wait 50",
                   "key 14 down", "wait 50", "key 7 up", "wait 180", heartbeat, "tap HOME"]
        out, _, midi = bench.run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        notes = [(status, pitch) for _, status, pitch in bench.note_events(midi)
                 if status & 15 in {2, 3, 4, 10}]
        self.assertEqual(notes, [(0x92, 60), (0x93, 60), (0x94, 64), (0x9a, 64),
                                 (0x82, 60), (0x83, 60), (0x92, 67), (0x93, 67),
                                 (0x82, 67), (0x83, 67), (0x84, 64), (0x8a, 64)])
