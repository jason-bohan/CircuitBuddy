"""Standalone Buddy Grid recording with a real Rhythm module and the FM-1 host."""
import unittest

from test_hub_parts import CB_ROLL, NOTE, PATTERNS, HubRig, bass_on_track_3, clocks, stop, tap


class HubRecording(unittest.TestCase):
    def roll(self):
        rig = HubRig()
        bass_on_track_3(rig)
        rig.rhythm_tap(NOTE)
        rig.expect("cb_page", CB_ROLL)
        return rig

    def check(self, rig):
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_stop_after_exactly_one_bar_does_not_append_silence(self):
        rig = self.roll()
        rig.fm1("tap REC")
        clocks(rig, 1, start=True)
        rig.fm1("key 5 down")
        clocks(rig, 95)
        rig.fm1("key 5 up")
        stop(rig)
        rig.expect("hub_part_bars", 1)
        rig.expect("hub_part_view_bar", 0)
        self.check(rig)

    def test_fixed_overdub_wraps_without_erasing_and_locks_both_settings(self):
        rig = self.roll()
        tap(rig, 4)
        rig.fm1("spin PRESET -1", "tap REC")
        rig.expect("hub_part_fixed", 1)
        rig.expect("hub_part_rec", 1)
        clocks(rig, 1, start=True)
        rig.fm1("key 5 down", "spin K3 1", "spin PRESET 1")
        rig.expect("hub_part_replace", 0)
        rig.expect("hub_part_fixed", 1)
        clocks(rig, 96)
        rig.fm1("key 5 up")
        rig.expect("hub_part_notes", 2)
        rig.expect("hub_part_bars", 1)
        rig.expect("hub_part_cursor", 0)
        rig.fm1("tap REC", "spin K3 1", "spin PRESET 1")
        rig.expect("hub_part_fixed", 0)
        rig.expect("hub_part_replace", 1)
        self.check(rig)

    def test_grow_and_pin_change_on_the_downbeat_and_hide_other_bar_cursor(self):
        rig = self.roll()
        rig.fm1("spin PRESET -1", "spin K3 1", "spin PRESET 1", "tap REC")
        rig.expect("hub_part_fixed", 0)
        rig.expect("hub_part_replace", 1)
        clocks(rig, 1, start=True)
        rig.fm1("key 5 down")
        clocks(rig, 95)
        rig.expect("hub_part_bars", 1)
        rig.expect("hub_part_cursor", 15)
        rig.rhythm_tap(PATTERNS)
        clocks(rig, 1)
        rig.expect("hub_part_bars", 2)
        rig.expect("hub_part_view_bar", 0)
        rig.expect("hub_part_cursor", 127)
        rig.rhythm_tap(PATTERNS)
        clocks(rig, 6)
        rig.expect("hub_part_view_bar", 1)
        rig.expect("hub_part_cursor", 1)
        rig.fm1("key 5 up")
        stop(rig)
        self.check(rig)

    def test_empty_roll_follows_play_then_stops_and_clears_cursor(self):
        rig = self.roll()
        clocks(rig, 49, start=True)
        rig.expect("hub_part_cursor", 8)
        rig.fm1("tap REC")
        rig.expect("hub_part_cursor", 8)
        stop(rig)
        rig.expect("hub_part_cursor", 127)
        self.check(rig)

    def test_one_chord_keeps_both_outside_pitches_and_the_edge_note(self):
        rig = self.roll()
        tap(rig, 0)                       # 63 on the upper visible edge
        rig.rhythm_tap(20)
        tap(rig, 0)                       # 67 above
        rig.rhythm_tap(19)
        rig.rhythm_tap(19)
        tap(rig, 0)                       # 59 below
        rig.rhythm_tap(20)
        rig.fm1("tap EDIT", "tap EDIT")
        rig.expect("cb_roll_base", 60)
        rig.expect("hub_part_notes", 3)
        rig.expect("hub_part_segments", 3)
        self.check(rig)

    def test_fixed_replace_clears_old_hits_and_undo_restores_them(self):
        rig = self.roll()
        tap(rig, 4)
        rig.rhythm_press(16)
        rig.rhythm_tap(7)
        rig.rhythm_press(16, False)
        rig.expect("hub_part_replace", 1)
        rig.fm1("spin PRESET -1", "tap REC")
        clocks(rig, 1, start=True)
        rig.fm1("key 5 down")
        clocks(rig, 12)
        rig.fm1("key 5 up")
        clocks(rig, 180)
        rig.expect("hub_part_bars", 1)
        rig.expect("hub_part_notes", 1)
        rig.expect("hub_part_pitch", 58)
        stop(rig)
        rig.fm1("press REC", "wait 800", "release REC")
        rig.expect("hub_part_notes", 1)
        rig.expect("hub_part_pitch", 63)
        self.check(rig)

    def test_fixed_loop_rounds_a_late_attack_onto_step_one(self):
        rig = self.roll()
        rig.fm1("spin PRESET -1", "tap REC")
        clocks(rig, 96, start=True)
        rig.fm1("key 5 down")
        clocks(rig, 4)
        rig.fm1("key 5 up")
        stop(rig)
        rig.expect("hub_part_bars", 1)
        rig.expect("hub_part_step1", 1)
        self.check(rig)

    def test_drum_taps_land_on_the_pressed_page_during_follow(self):
        for playing in (False, True):
            with self.subTest(playing=playing):
                rig = HubRig()
                rig.rhythm_tap(NOTE)
                if playing:
                    clocks(rig, 46, start=True)
                dim = rig.rhythm.led(6)
                rig.rhythm_pad(6)
                if playing:
                    clocks(rig, 4)  # follow turns to the second page before release
                rig.rhythm_pad(6, 0)
                rig.wait(160)
                if playing:
                    rig.rhythm_tap(0)  # pin the first page to check the LED
                self.assertGreater(sum(rig.rhythm.led(6)), sum(dim))
                rig.rhythm_tap(1)
                tap(rig, 4)
                rig.wait(160)
                row = rig.rhythm.rows[0]
                self.assertEqual([i+1 for i in range(32) if row[5*i+1]], [7, 13])
                tap(rig, 4)
                rig.wait(160)
                self.assertEqual(rig.rhythm.rows[0][5*12+1], 0)
                self.assertTrue(rig.rhythm.rows[0][5*6+1])
                self.check(rig)
