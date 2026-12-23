"""Buddy Grid's FM-1 engines on the hub: no laptop bridge (firmware/hub-engines.h).

The real Buddy Grid module drives the FM-1 host through tests/linked/hub_rig.py. Before
hub-engines.h the FM-1 ignored Buddy Grid's engine picker words when it hosted the
Rhythm: only web/engine-slots.js answered them, so tapping or holding a number 3-8 on
the powered hub did nothing."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linked"))
from hub_rig import DOWN, HOLD_MS, SAMPLE, UP, HubRig  # noqa: E402

CB_SYNTH, CB_KIT, CB_SLOT, CB_BASS, CB_CHORD, CB_FM, CB_ORGAN = 0, 11, 12, 13, 14, 15, 16
DRUM_KIT, WTS, BASS, CHORD, FM, ORGAN = 1, 2, 4, 5, 6, 7


def track(n):
    """Buddy Grid's number button for Track n (0-7 = numbers 1-8)."""
    return n - 1


class HubEngines(unittest.TestCase):
    def test_tap_an_empty_track_opens_choose_engine_and_sel_assigns_it(self):
        rig = HubRig()
        rig.rhythm_tap(SAMPLE)
        rig.rhythm_tap(track(3))
        rig.expect("hub_focus", 2)        # rack slots 2-7 are Tracks 3-8
        rig.expect("cb_page", CB_SLOT)
        rig.expect("slot_number", 2)
        rig.expect("slot_kind", WTS)
        rig.expect("track_kind3", 0)
        rig.fm1("spin SELECT 2")         # WTS -> Resample -> Bass
        rig.expect("slot_kind", BASS)
        rig.fm1("tap SEL")
        rig.expect("track_kind3", BASS)
        rig.expect("cb_page", CB_BASS)
        result = rig.run()
        self.assertEqual(rig.sent_cc(119)[-1], 10, "Buddy Grid reports Track 3 in front")
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_hold_browse_and_release_on_the_rhythm(self):
        # Jason's gesture: Sample, then hold a number. Buddy Grid sends AF 108 slot*4+3 after
        # about a third of a second, Up/Down while held step the choice (actions 1/0), and
        # the release picks what the FM-1 shows (action 2), as with the bridge.
        rig = HubRig()
        rig.rhythm_tap(SAMPLE)
        rig.rhythm_press(track(5))
        rig.wait(HOLD_MS)
        rig.expect("cb_page", CB_SLOT)
        rig.expect("slot_number", 4)
        rig.expect("slot_kind", WTS)
        for _ in range(4):               # WTS -> Resample -> Bass -> Chord -> FM
            rig.rhythm_tap(UP)
        rig.expect("slot_kind", FM)
        rig.expect("track_kind5", 0)     # nothing chosen while the number is held
        rig.rhythm_press(track(5), False)
        rig.expect("track_kind5", FM)
        rig.expect("cb_page", CB_FM)
        # Tap away and back: an assigned track opens its engine page, not the picker.
        rig.rhythm_tap(track(6))
        rig.expect("cb_page", CB_SLOT)
        rig.rhythm_tap(track(5))
        rig.expect("cb_page", CB_FM)
        # Hold it again: Choose engine starts on its current engine; Down goes back one.
        rig.rhythm_press(track(5))
        rig.wait(HOLD_MS)
        rig.expect("cb_page", CB_SLOT)
        rig.expect("slot_kind", FM)
        rig.rhythm_tap(DOWN)
        rig.rhythm_press(track(5), False)
        rig.expect("track_kind5", CHORD)
        rig.expect("cb_page", CB_CHORD)
        result = rig.run()
        self.assertIn(4 * 4 + 3, rig.sent_cc(108), "Buddy Grid sent the hold for Track 5 (slot 4)")
        self.assertIn(4 * 4 + 2, rig.sent_cc(108), "and the release")
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_drum_kit_is_one_step_below_wts(self):
        # Drum Kit plays the Rhythm's own drum tracks, so the hub offers it too (the walk-through's
        # grid-kit-keys step hears the notes); the FM-1 shows the pack's kit page.
        rig = HubRig()
        rig.rhythm_tap(SAMPLE)
        rig.rhythm_tap(track(7))
        rig.expect("slot_kind", WTS)
        rig.fm1("spin SELECT -1")
        rig.expect("slot_kind", DRUM_KIT)
        rig.fm1("spin SELECT -1")        # nothing below it
        rig.expect("slot_kind", DRUM_KIT)
        rig.fm1("tap SEL")
        rig.expect("track_kind7", DRUM_KIT)
        rig.expect("cb_page", CB_KIT)
        rig.rhythm_tap(track(3))
        rig.rhythm_tap(track(7))          # back to it: the kit page again, not Choose engine
        rig.expect("cb_page", CB_KIT)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_every_track_three_to_eight_takes_each_fm1_engine(self):
        from rhythm_standin import engine_status
        rig = HubRig()
        rig.rhythm_tap(SAMPLE)
        settings = [0xF0, 0x00, 0x20, 0x29, 0x01, 0x63, 0x09, *range(8), *([0] * 10), 7, 0xF7]
        rig.rhythm_sysex(settings)
        rig.rhythm_sysex(engine_status("samples", 7))
        pages = {WTS: CB_SYNTH, BASS: CB_BASS, CHORD: CB_CHORD, FM: CB_FM, ORGAN: CB_ORGAN}
        picks = [(3, WTS), (4, BASS), (5, CHORD), (6, FM), (7, ORGAN), (8, CHORD)]
        for n, kind in picks:
            rig.rhythm_tap(track(n))
            rig.expect("cb_page", CB_SLOT)
            rig.fm1(f"spin SELECT {kind - WTS}", "tap SEL")
            rig.expect(f"track_kind{n}", kind)
            rig.expect("cb_page", pages[kind])
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_rhythm_keyboard_plays_the_chosen_engine(self):
        rig = HubRig()
        rig.rhythm_tap(SAMPLE)
        rig.rhythm_tap(track(4))
        rig.fm1("spin SELECT 3", "tap SEL")    # Chord
        rig.expect("track_kind4", CHORD)
        rig.expect("keys_held4", 0)
        rig.rhythm_pad(24)                     # bottom row: white keys of the low octave
        rig.rhythm_pad(26)
        rig.expect("keys_held4", 2)
        rig.rhythm_pad(24, 0)
        rig.rhythm_pad(26, 0)
        rig.expect("keys_held4", 0)
        result = rig.run()
        keys = [m for m in rig.sent if m[0] == 0xA5]
        self.assertTrue(keys, "the keyboard sent its A5 words")
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_track_two_keyboard_plays_its_wts(self):
        # Issue 687: the hub dropped A5 while Track 2 was in front, so its keyboard was silent.
        rig = HubRig()
        rig.rhythm_tap(SAMPLE)
        rig.rhythm_tap(track(2))
        rig.expect("hub_focus", 1)
        rig.expect("keys_held2", 0)
        rig.rhythm_pad(24)
        rig.rhythm_pad(28)
        rig.expect("keys_held2", 2)
        rig.rhythm_pad(24, 0)
        rig.rhythm_pad(28, 0)
        rig.expect("keys_held2", 0)
        result = rig.run()
        self.assertTrue([m for m in rig.sent if m[0] == 0xA5], "the keyboard sent its A5 words")
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_hold_track_two_switches_it_to_the_bass_and_back(self):
        # Before: a Track 2 hold on the hub only said "use the bridge". Now the FM-1 shows its
        # own Track 2 picker, and SEL switches there, with no bridge to confirm it.
        rig = HubRig()
        rig.rhythm_tap(SAMPLE)
        rig.rhythm_tap(track(2))
        rig.expect("cb_page", CB_SYNTH)
        rig.rhythm_hold(track(2))
        rig.expect("track_two_picker", 1)
        rig.expect("track_two_picked", 0)          # it opens on what Track 2 is: WTS
        rig.fm1("spin SELECT 1", "tap SEL")
        rig.expect("track_two_picker", 0)
        rig.expect("track_two_bass", 1)
        rig.rhythm_pad(24)                         # Track 2's keyboard now plays the Bass
        rig.expect("track_two_bass_keys", 1)
        rig.expect("keys_held2", 0)
        rig.rhythm_pad(24, 0)
        rig.expect("track_two_bass_keys", 0)
        rig.rhythm_hold(track(2))
        rig.expect("track_two_picked", 1)
        rig.fm1("spin SELECT -1", "tap SEL")       # back to WTS
        rig.expect("track_two_bass", 0)
        rig.rhythm_pad(24)
        rig.expect("keys_held2", 1)
        rig.rhythm_pad(24, 0)
        rig.rhythm_hold(track(2))
        rig.fm1("tap HOME")                        # leaving without SEL changes nothing
        rig.expect("track_two_picker", 0)
        rig.expect("track_two_bass", 0)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))
        self.assertFalse([m for m in rig.sent if m[:5] == [0xF0, 0x7D, 0x43, 0x42, 111]],
                         "no bridge picker message on the hub")


if __name__ == "__main__":
    unittest.main()
