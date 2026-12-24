"""Recorded parts for Tracks 3-8 on the hub, without the laptop bridge (firmware/hub-parts.h).

Buddy Grid's Note grid on an FM-1 engine track edits a part the FM-1 keeps in pages leased
from the Resample pool, the FM-1 shows its roll page, and the Rhythm's clock plays it. REC on
the FM-1 records its keys into the part, and holding REC undoes the pass. The real Buddy
Grid module drives the FM-1 host through tests/linked/hub_rig.py."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linked"))
from hub_rig import NOTE, PATTERNS, SAMPLE, HubRig

CB_ROLL, CB_BASS = 10, 13
PITCH, VELOCITY, LENGTH = 0, 1, 3           # Buddy Grid macro knobs on the Note grid, zero-based


def bass_on_track_3(rig):
    rig.rhythm_tap(SAMPLE)
    rig.rhythm_tap(2)                    # number 3: Track 3, Choose engine
    rig.fm1("spin SELECT 2", "tap SEL")  # WTS -> Resample -> Bass
    rig.expect("track_kind3", 4)
    rig.expect("cb_page", CB_BASS)


def tap(rig, pad):
    rig.rhythm_pad(pad)
    rig.wait(60)
    rig.rhythm_pad(pad, 0)


def clocks(rig, n, start=False):
    """The Rhythm's clock: Buddy Grid hears it too (its section cue needs it playing)."""
    if start:
        rig.pos = 0
        rig._send([tuple(m) + (0,) * (3 - len(m)) for m in rig.rhythm.clock(1) + rig.rhythm.clock(2, 0)])
        rig._send([[0xFA, 0, 0]])
    for _ in range(n):
        rig.pos = (getattr(rig, "pos", 0) + 1) % 96
        rig._send([tuple(m) + (0,) * (3 - len(m)) for m in rig.rhythm.clock(2, rig.pos)])
        rig._send([[0xF8, 0, 0]])
        rig.script.append("wait 20")


def stop(rig):
    rig._send([tuple(m) + (0,) * (3 - len(m)) for m in rig.rhythm.clock(3)])
    rig._send([[0xFC, 0, 0]])


class HubParts(unittest.TestCase):
    def test_note_grid_draws_shows_and_plays_a_part(self):
        rig = HubRig()
        bass_on_track_3(rig)
        rig.rhythm_tap(NOTE)                 # Track 3's Note grid
        rig.expect("cb_page", CB_ROLL)
        tap(rig, 0)                          # step 1, the top row's pitch
        tap(rig, 4)                          # step 5
        rig.expect("hub_part_notes", 2)
        rig.expect("cb_page", CB_ROLL)
        clocks(rig, 30, start=True)          # Start, then 30 pulses: steps 1 and 5 play (pulses 0 and 24)
        rig.expect("hub_part_plays", 2)
        stop(rig)
        tap(rig, 0)                          # tap a drawn step again: the note goes
        rig.expect("hub_part_notes", 1)
        tap(rig, 4)
        rig.expect("hub_part_notes", 0)      # an empty part gives its note page back
        result = rig.run()
        self.assertIn(0xAB, [s for s, _, _ in rig.sent], "Buddy Grid sent its step taps")
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_rec_records_the_keys_and_a_hold_undoes_the_pass(self):
        rig = HubRig()
        bass_on_track_3(rig)
        rig.fm1("press REC", "wait 100", "release REC")   # a tap, stopped: armed
        rig.expect("hub_part_rec", 1)
        clocks(rig, 4, start=True)           # Start begins the pass
        rig.expect("hub_part_rec", 3)
        rig.fm1("key 0 down")
        clocks(rig, 10)
        rig.fm1("key 0 up")                  # held about 10 pulses: that is its gate
        clocks(rig, 8)
        rig.fm1("key 7 down")
        clocks(rig, 3)
        rig.fm1("key 7 up")
        rig.expect("hub_part_notes", 2)
        stop(rig)            # Stop ends the pass
        rig.expect("hub_part_rec", 4)
        clocks(rig, 30, start=True)          # the recorded notes play back (steps 2 and 5)
        rig.expect("hub_part_plays", 4)       # both notes, in the pass that recorded them and again now
        stop(rig)
        rig.fm1("press REC", "wait 800", "release REC")   # hold: undo the last pass
        rig.expect("hub_part_notes", 0)
        rig.expect("hub_part_rec", 4)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_track_2_wts_records_and_plays_its_part(self):
        """FM-1 REC on Track 2 (the FM-1's own WTS) keeps a part too, as the bridge's WTS take does."""
        rig = HubRig()
        rig.rhythm_tap(SAMPLE)
        rig.rhythm_tap(1)                    # number 2: Track 2 in front
        rig.fm1("wait 200")
        rig.expect("slot_number", 1)
        rig.fm1("press REC", "wait 100", "release REC")
        rig.expect("hub_part_rec", 1)
        clocks(rig, 4, start=True)
        rig.expect("hub_part_rec", 3)
        rig.fm1("key 0 down")
        clocks(rig, 10)
        rig.fm1("key 0 up")
        rig.expect("hub_part_notes", 1)
        rig.expect("hub_part_gate", 10)      # the gate it was held for, found by its step and pitch
        stop(rig)
        rig.expect("hub_part_rec", 4)
        clocks(rig, 30, start=True)
        rig.expect("hub_part_plays", 2)       # in the pass that recorded it and again now
        stop(rig)
        rig.fm1("press REC", "wait 800", "release REC")
        rig.expect("hub_part_notes", 0)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    @staticmethod
    def select_track_two_bass(rig, bass=True):
        rig.rhythm_tap(SAMPLE)
        rig.rhythm_tap(1)
        rig.rhythm_hold(1)
        rig.fm1(f"spin SELECT {1 if bass else -1}", "wait 100", "tap SEL")
        rig.expect("track_two_bass", int(bass))

    def test_track_two_bass_records_both_keyboards_and_replays(self):
        rig = HubRig()
        self.select_track_two_bass(rig)
        rig.fm1("press REC", "wait 100", "release REC")
        rig.expect("hub_part_rec", 1)
        rig.expect("cb_record_lamp", 1)
        clocks(rig, 4, start=True)
        rig.expect("hub_part_rec", 3)
        rig.fm1("key 0 down")
        clocks(rig, 12)
        rig.fm1("key 0 up")
        rig.expect("hub_part_bass_notes", 1)
        rig.expect("hub_part_gate", 12)
        rig.rhythm_pad(24)
        clocks(rig, 6)
        rig.rhythm_pad(24, 0)
        rig.expect("hub_part_bass_notes", 2)
        rig.expect("hub_part_wts_notes", 0)
        stop(rig)
        clocks(rig, 30, start=True)
        rig.expect("hub_part_plays", 4)
        stop(rig)
        rig.fm1("press REC", "wait 800", "release REC")
        rig.expect("hub_part_bass_notes", 0)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_track_two_switches_keep_separate_wts_and_bass_phrases(self):
        rig = HubRig()
        rig.rhythm_tap(SAMPLE)
        rig.rhythm_tap(1)
        rig.fm1("press REC", "wait 100", "release REC")
        clocks(rig, 4, start=True)
        rig.fm1("key 0 down")
        clocks(rig, 10)
        rig.fm1("key 0 up")
        stop(rig)
        rig.expect("hub_part_wts_notes", 1)
        self.select_track_two_bass(rig)
        rig.fm1("press REC", "wait 100", "release REC")
        clocks(rig, 4, start=True)
        rig.fm1("key 7 down")
        clocks(rig, 8)
        rig.fm1("key 7 up")
        stop(rig)
        rig.expect("hub_part_bass_notes", 1)
        rig.expect("hub_part_pitch", 60)
        self.select_track_two_bass(rig, False)
        rig.expect("hub_part_pitch", 53)
        rig.expect("hub_part_wts_notes", 1)
        self.select_track_two_bass(rig)
        rig.expect("hub_part_pitch", 60)
        rig.expect("hub_part_bass_notes", 1)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_a_pass_past_the_end_grows_the_part(self):
        rig = HubRig()
        bass_on_track_3(rig)
        rig.fm1("press REC", "wait 100", "release REC")
        clocks(rig, 4, start=True)
        rig.fm1("key 0 down")
        clocks(rig, 4)
        rig.fm1("key 0 up")                  # a note in bar 1
        clocks(rig, 100)                     # on into bar 2: the pass grows the part
        rig.expect("hub_part_bars", 2)
        rig.fm1("key 4 down")
        clocks(rig, 4)
        rig.fm1("key 4 up")                  # a note in bar 2
        stop(rig)
        rig.expect("hub_part_bars", 2)
        rig.expect("hub_part_notes", 2)
        rig.expect("hub_part_rec", 4)
        rig.rhythm_tap(NOTE)                 # the Note grid edits the bar playing: bar 2, where Stop left it
        rig.expect("hub_part_view_bar", 1)
        clocks(rig, 200, start=True)         # two laps of two bars play both notes twice
        rig.expect("hub_part_plays", 5)      # and bar 1's once in the pass (bar 2's came in after its step)
        stop(rig)
        rig.fm1("press REC", "wait 800", "release REC")   # undo takes the bar back too
        rig.expect("hub_part_notes", 0)
        rig.expect("hub_part_bars", 1)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_the_section_cue_swaps_parts_at_the_bar_line(self):
        rig = HubRig()
        bass_on_track_3(rig)
        rig.rhythm_tap(NOTE)
        tap(rig, 0)                          # Verse: one note on step 1
        clocks(rig, 20, start=True)
        rig.rhythm_press(PATTERNS)           # hold Patterns, tap pad 2: cue Fill
        rig.wait(100)
        tap(rig, 1)
        rig.rhythm_press(PATTERNS, False)
        rig.expect("hub_part_cue", 2)
        rig.expect("hub_part_section", 1)    # Verse plays until the bar line
        clocks(rig, 80)
        rig.expect("hub_part_section", 2)    # Fill, a copy of the Verse to start with
        rig.expect("hub_part_cue", 0)
        rig.expect("hub_part_notes", 1)
        tap(rig, 0)                          # clear the Fill's note: the Verse keeps its own
        rig.expect("hub_part_notes", 0)
        rig.rhythm_press(PATTERNS)           # cue the Verse back
        rig.wait(100)
        tap(rig, 0)
        rig.rhythm_press(PATTERNS, False)
        clocks(rig, 100)
        rig.expect("hub_part_section", 1)
        rig.expect("hub_part_notes", 1)
        stop(rig)
        result = rig.run()
        self.assertIn(120, [c for s, c, _ in rig.sent if s == 0xAF], "Buddy Grid sent its section cue")
        self.assertFalse(result.failures, "\n".join(result.failures))

    def recorded_pitch53(self, kind):
        rig = HubRig()
        rig.rhythm_tap(SAMPLE)
        rig.rhythm_tap(2)
        rig.fm1(f"spin SELECT {kind-2}", "wait 100", "tap SEL")
        rig.expect("track_kind3", kind)
        rig.fm1("press REC", "wait 100", "release REC")
        clocks(rig, 0, start=True)
        rig.fm1("key 0 down")
        clocks(rig, 20)
        rig.fm1("key 0 up")
        rig.expect("hub_part_pitch", 53)
        rig.expect("hub_part_gate", 20)
        stop(rig)
        return rig

    def test_live_release_does_not_cut_playback_or_vice_versa(self):
        for kind in (2, 4, 5, 6, 7):  # WTS, Bass, Chord, FM, Organ
            with self.subTest(kind=kind):
                rig = self.recorded_pitch53(kind)
                rig.rhythm_pad(15)  # top C matches FM-1 key 0
                rig.expect("hub_gate_53", 1)
                clocks(rig, 1, start=True)
                rig.expect("hub_gate_53", 3)
                rig.rhythm_pad(15, 0)
                rig.expect("hub_gate_53", 2)
                clocks(rig, 24)
                rig.expect("hub_gate_53", 0)
                stop(rig)
                rig.rhythm_pad(15)
                clocks(rig, 1, start=True)
                rig.expect("hub_gate_53", 3)
                clocks(rig, 24)
                rig.expect("hub_gate_53", 1)
                rig.rhythm_pad(15, 0)
                rig.expect("hub_gate_53", 0)
                stop(rig)
                clocks(rig, 1, start=True)
                rig.fm1("key 0 down")
                rig.expect("hub_gate_53", 3)
                rig.fm1("key 0 up")
                rig.expect("hub_gate_53", 2)
                clocks(rig, 24)
                rig.expect("hub_gate_53", 0)
                stop(rig)
                result = rig.run()
                self.assertFalse(result.failures, "\n".join(result.failures))

    def test_playback_note_does_not_join_wts_live_arp_chord(self):
        rig = self.recorded_pitch53(2)
        rig.rhythm_press(14)  # Mixer + Note opens ARP on actual guest
        rig.rhythm_tap(NOTE)
        rig.rhythm_press(14, False)
        rig.fm1("spin SELECT 1", "wait 100", "tap HOME")
        rig.expect("cb_arp_mode", 1)
        clocks(rig, 1, start=True)
        rig.expect("hub_gate_53", 2)
        rig.expect("keys_held3", 0)
        clocks(rig, 24)
        rig.expect("hub_gate_53", 0)
        stop(rig)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_overlapping_same_pitch_sequence_gates_end_independently(self):
        rig = self.recorded_pitch53(4)
        rig.fm1("press REC", "wait 100", "release REC")
        clocks(rig, 6, start=True)
        rig.fm1("key 0 down")
        clocks(rig, 20)
        rig.fm1("key 0 up")
        rig.expect("hub_part_notes", 2)
        stop(rig)
        clocks(rig, 7, start=True)
        rig.expect("hub_gate_53", 2)
        clocks(rig, 15)  # first gate has expired, second still sounding
        rig.expect("hub_gate_53", 2)
        clocks(rig, 8)
        rig.expect("hub_gate_53", 0)
        stop(rig)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_switch_engine_releases_old_local_sequence_gate(self):
        rig = self.recorded_pitch53(4)
        clocks(rig, 1, start=True)
        rig.expect("track3_bass_keys", 1)
        rig.rhythm_tap(SAMPLE)
        rig.rhythm_press(2)
        rig.wait(450)
        rig.expect("cb_page", 12)
        rig.rhythm_tap(20)  # Up twice while held: Bass -> Chord -> FM
        rig.rhythm_tap(20)
        rig.rhythm_press(2, False)
        rig.expect("track_kind3", 6)
        rig.expect("track3_bass_keys", 0)
        rig.rhythm_pad(15)
        rig.expect("hub_gate_53", 1)
        clocks(rig, 24)
        rig.expect("hub_gate_53", 1)
        rig.rhythm_pad(15, 0)
        rig.expect("hub_gate_53", 0)
        stop(rig)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_bass_panic_releases_both_owners(self):
        rig = self.recorded_pitch53(4)
        rig.rhythm_pad(15)
        clocks(rig, 1, start=True)
        rig.expect("hub_gate_53", 3)
        rig._send([[0xbc, 123, 0]])  # Buddy Grid double Stop panic word
        rig.wait(100)
        rig.expect("hub_gate_53", 0)
        rig.rhythm_pad(15, 0)
        stop(rig)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_recording_skips_cue_without_switching_or_losing_gate_and_undo(self):
        rig = HubRig()
        bass_on_track_3(rig)
        rig.fm1("press REC", "wait 100", "release REC")
        clocks(rig, 4, start=True)
        rig.fm1("key 0 down")
        clocks(rig, 16)
        rig.rhythm_press(PATTERNS)
        tap(rig, 1)
        rig.rhythm_press(PATTERNS, False)
        rig.expect("hub_part_cue", 2)
        clocks(rig, 80)
        rig.expect("hub_part_section", 1)
        rig.expect("hub_part_cue", 0)
        rig.expect("hub_part_rec", 3)
        rig.expect("cb_band", 2)
        from test_hub_track8_ownership import text_hash
        rig.expect("cb_band_hash", text_hash("Recording - Live: Verse"))
        rig.fm1("key 0 up")
        rig.expect("hub_part_notes", 1)
        rig.expect("hub_part_gate", 96)
        stop(rig)
        rig.fm1("press REC", "wait 800", "release REC")
        rig.expect("hub_part_notes", 0)
        # The output-only Rhythm module's cue LEDs advance independently.
        # Re-select Verse to reconcile it, then cue Fill again with REC idle.
        clocks(rig, 20, start=True)
        rig.rhythm_press(PATTERNS)
        tap(rig, 0)
        rig.rhythm_press(PATTERNS, False)
        clocks(rig, 80)
        rig.expect("hub_part_section", 1)
        rig.rhythm_press(PATTERNS)
        tap(rig, 1)
        rig.rhythm_press(PATTERNS, False)
        rig.expect("hub_part_cue", 2)
        clocks(rig, 96)
        rig.expect("hub_part_section", 2)
        rig.expect("hub_part_cue", 0)
        stop(rig)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_replace_pass_keeps_its_undo_in_the_live_section(self):
        rig = HubRig()
        bass_on_track_3(rig)
        rig.rhythm_tap(NOTE)
        tap(rig, 0)
        tap(rig, 4)
        rig.expect("hub_part_notes", 2)
        rig.fm1("spin K3 1", "wait 100")
        rig.expect("hub_part_replace", 1)
        rig.fm1("press REC", "wait 100", "release REC")
        clocks(rig, 4, start=True)
        rig.fm1("key 0 down")
        clocks(rig, 16)
        rig.fm1("key 0 up")
        rig.rhythm_press(PATTERNS)
        tap(rig, 1)
        rig.rhythm_press(PATTERNS, False)
        rig.expect("hub_part_cue", 2)
        clocks(rig, 80)
        rig.expect("hub_part_section", 1)
        stop(rig)
        rig.expect("hub_part_notes", 1)
        rig.fm1("press REC", "wait 800", "release REC")
        rig.expect("hub_part_notes", 2)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_input_armed_after_cue_also_skips_the_boundary(self):
        rig = HubRig()
        bass_on_track_3(rig)
        rig.rhythm_tap(NOTE)
        tap(rig, 0)
        clocks(rig, 20, start=True)
        rig.rhythm_press(PATTERNS)
        tap(rig, 1)
        rig.rhythm_press(PATTERNS, False)
        rig.expect("hub_part_cue", 2)
        rig.fm1("press REC", "press PLAY", "wait 100", "release PLAY", "release REC")
        rig.expect("hub_part_rec", 2)
        clocks(rig, 80)
        rig.expect("hub_part_section", 1)
        rig.expect("hub_part_cue", 0)
        rig.expect("hub_part_rec", 2)
        rig.fm1("key 0 down")
        clocks(rig, 8)
        rig.fm1("key 0 up")
        rig.expect("hub_part_rec", 3)
        rig.expect("hub_part_notes", 2)
        stop(rig)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_cue_can_launch_if_recording_ends_before_boundary(self):
        rig = HubRig()
        bass_on_track_3(rig)
        rig.fm1("press REC", "wait 100", "release REC")
        clocks(rig, 4, start=True)
        rig.fm1("key 0 down")
        clocks(rig, 16)
        rig.rhythm_press(PATTERNS)
        tap(rig, 1)
        rig.rhythm_press(PATTERNS, False)
        rig.expect("hub_part_cue", 2)
        rig.fm1("key 0 up", "press REC", "wait 100", "release REC")
        rig.expect("hub_part_rec", 4)
        clocks(rig, 80)
        rig.expect("hub_part_section", 2)
        rig.expect("hub_part_cue", 0)
        stop(rig)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_a_held_step_edits_its_note(self):
        rig = HubRig()
        bass_on_track_3(rig)
        rig.rhythm_tap(NOTE)
        tap(rig, 0)                          # step 1
        rig.expect("hub_part_gate", 5)
        rig.expect("hub_part_velocity", 96)
        rig.rhythm_pad(0)                    # hold step 1
        rig.wait(60)
        rig.rhythm_knob(LENGTH, 16)          # Length: the held note's gate grows by 16 ticks
        rig.wait(100)
        rig.rhythm_pad(0, 0)
        rig.wait(100)
        rig.expect("hub_part_gate", 21)
        rig.expect("hub_part_notes", 1)      # holding the pad did not toggle it again
        rig.rhythm_pad(0)
        rig.wait(60)
        rig.rhythm_knob(VELOCITY, -10)       # macro 2: velocity
        rig.wait(100)
        rig.rhythm_pad(0, 0)
        rig.wait(100)
        rig.expect("hub_part_velocity", 86)
        rig.expect("hub_part_pitch", 63)     # the top row of the Note grid
        rig.rhythm_pad(0)
        rig.wait(60)
        rig.rhythm_knob(PITCH, 2)            # macro 1: up two semitones
        rig.wait(100)
        rig.rhythm_pad(0, 0)
        rig.wait(100)
        rig.expect("hub_part_pitch", 65)
        rig.rhythm_knob(LENGTH, 16)          # nothing held: nothing changes
        rig.wait(100)
        rig.expect("hub_part_gate", 21)
        result = rig.run()
        self.assertIn(0xAA, [s for s, _, _ in rig.sent], "Buddy Grid sent its held-step select")
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_assigned_resample_note_grid_draws_part_and_returns_to_audio_page(self):
        rig = HubRig()
        rig.rhythm_tap(SAMPLE)
        rig.rhythm_tap(2)
        rig.fm1("spin SELECT 1", "wait 100", "tap SEL")  # WTS -> Resample
        rig.expect("track_kind3", 3)
        rig.rhythm_tap(NOTE)
        rig.expect("cb_page", CB_ROLL)
        tap(rig, 0)
        rig.expect("hub_part_notes", 1)
        clocks(rig, 8, start=True)
        rig.expect("hub_part_plays", 0)  # empty sample slot has no audible hit yet
        stop(rig)
        rig.rhythm_tap(SAMPLE)
        rig.expect("cb_page", 6)
        rig.expect("take_slot", 0)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))

    def test_resample_rec_records_keys_without_replacing_audio(self):
        rig = HubRig()
        rig.rhythm_tap(SAMPLE)
        rig.rhythm_tap(2)
        rig.fm1("spin SELECT 1", "wait 100", "tap SEL")
        rig.fm1("tap ENV", "key 0 down")   # capture a test tone, not a phrase
        rig.wait(250)
        rig.fm1("key 0 up", "tap ENV")
        rig.expect("cb_page", 6)
        rig.fm1("tap REC")
        rig.expect("hub_part_rec", 1)
        clocks(rig, 4, start=True)
        rig.expect("hub_part_rec", 3)
        rig.fm1("key 0 down")
        clocks(rig, 12)
        rig.fm1("key 0 up")
        rig.expect("hub_part_notes", 1)
        rig.rhythm_pad(24)
        clocks(rig, 6)
        rig.rhythm_pad(24, 0)
        rig.expect("hub_part_notes", 2)
        stop(rig)
        clocks(rig, 30, start=True)
        rig.expect("hub_part_plays", 4)
        stop(rig)
        rig.rhythm_tap(NOTE)
        rig.expect("cb_page", CB_ROLL)
        rig.expect("take_slot", 0)
        result = rig.run()
        self.assertFalse(result.failures, "\n".join(result.failures))


if __name__ == "__main__":
    unittest.main()
