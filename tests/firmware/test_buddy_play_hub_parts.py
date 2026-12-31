"""Buddy Play parts on the hub (#1280): FM-1 REC on the Buddy Play page records the keys into a
part the FM-1 keeps (firmware/hub-parts.h HP_BUDDY), and the Rhythm's clock plays it back
through Buddy Play's own voices (firmware/buddy-play-direct.h). The compiled 08blunt.mod
chooses the tracks, as in test_native_blunt.py."""
import re
import unittest

from test_chord_engine import run, sample, values
from test_native_blunt import announcement, open_blunt

ZERO_LANES = "usbh pkt 0aab7e50"    # 08blunt.mod: explicit no tracks
BEACON = "usbh pkt 0aab7e56"          # 08blunt.mod: track 6 chosen (channel 10 in open_blunt)


def clocks(n, start=False):
    """The Rhythm's clock, with 08blunt.mod's heartbeat every bar so Buddy Play stays live."""
    script = ["usbh midi FA", "wait 20"] if start else []
    for i in range(n):
        script += ["usbh midi F8", "wait 20"]
        if i % 24 == 0:
            script.append(BEACON)
    return script


STOP = ["usbh midi FC", "wait 40"]
REC_TAP = ["press REC", "wait 100", "release REC", "wait 40"]
REC_HOLD = ["press REC", "wait 800", "release REC", "wait 40"]


def ready():
    beacon, _, _ = announcement()
    return open_blunt(beacon, "80_Blunt.WAV") + ["wait 60", BEACON, "wait 40", "expect bp_ready 2"]


def note_ons(midi, channel=0xA):
    return re.findall(rf"\b9{channel:X} ([0-9A-F]{{2}}) ([0-9A-F]{{2}})", midi.upper())


class BuddyPlayHubParts(unittest.TestCase):
    def test_rec_records_the_keys_and_the_clock_plays_them_back(self):
        script = (ready() + REC_TAP + ["expect hub_part_rec 1"] +
                  clocks(4, start=True) + ["expect hub_part_rec 3", "key 7 down"] +
                  clocks(10) + ["key 7 up"] + clocks(30) +
                  ["expect hub_part_buddy_notes 1", "expect hub_part_buddy_gate >5"] + STOP +
                  ["expect hub_part_rec 4"] +
                  clocks(30, start=True) + ["expect hub_part_plays 2"] + STOP)
        out, _, midi = run(script)
        self.assertEqual(out.returncode, 0, out.stdout[-3000:] + out.stderr)
        ons = note_ons(midi)
        # Played by hand, then again on the next pass. In the recording pass the part's note
        # lands on the key still held by hand and joins it rather than attacking it twice.
        self.assertEqual(len(ons), 2, midi)
        self.assertEqual(len({pitch for pitch, _ in ons}), 1, ons)

    def test_holding_rec_undoes_the_pass(self):
        script = (ready() + REC_TAP + clocks(4, start=True) + ["key 7 down"] + clocks(6) +
                  ["key 7 up"] + clocks(6) + STOP + ["expect hub_part_buddy_notes 1"] +
                  REC_HOLD + ["expect hub_part_buddy_notes 0", "expect hub_part_rec 4"])
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout[-3000:] + out.stderr)

    def test_rec_without_chosen_tracks_says_so(self):
        beacon, _, _ = announcement()
        script = (open_blunt(beacon, "80_Blunt.WAV") + ["wait 2000"] + REC_TAP +
                  ["expect hub_part_rec 0", "expect hub_part_buddy_notes 0"])
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout[-3000:] + out.stderr)

    def clocked_pass(self, pulses):
        """A one-bar REC pass with an early note, Stop after exactly `pulses` F8s, then two
        bars of playback: (stdout, MIDI log)."""
        script = (ready() + REC_TAP + ["usbh midi FA", "wait 20"] + clocks(3) + ["key 7 down"] +
                  clocks(5) + ["key 7 up"] + clocks(pulses - 8) + STOP +
                  ["expect hub_part_buddy_notes 1", sample("hub_part_buddy_bars")] +
                  clocks(192, start=True) + STOP)
        out, _, midi = run(script)
        self.assertEqual(out.returncode, 0, out.stdout[-3000:] + out.stderr)
        return out.stdout, midi

    def test_exactly_one_bar_of_clock_records_a_one_bar_part(self):
        # Pacdot's check with #1283 (hp_tick): Stop after exactly 96 F8s, the last one tick 95,
        # must not leave a silent second bar; the part replays once a bar on the same pulse.
        stdout, midi = self.clocked_pass(96)
        self.assertEqual(values(stdout, "hub_part_buddy_bars"), [1])
        times = [int(t) for t in re.findall(r"(\d+) MS: 9A 3C [0-7][0-9A-F]", midi.upper())]
        self.assertEqual(len(times), 3, midi)          # by hand, then once in each played bar
        gap = times[2] - times[1]                      # one bar of 20 ms F8s plus beacons, not two
        self.assertTrue(96 * 20 <= gap < 96 * 20 * 1.5, (gap, midi))

    def test_a_97th_clock_grows_the_part(self):
        # The control: one clock into the next bar while recording takes a bar more, and the
        # two-bar part then plays its note once in the two bars played back.
        stdout, midi = self.clocked_pass(97)
        self.assertEqual(values(stdout, "hub_part_buddy_bars"), [2])
        self.assertEqual(len(note_ons(midi)), 2, midi)

    def test_leaving_buddy_play_finishes_only_its_active_pass(self):
        for exit_button in ("HOME", "FX", "EDIT", "SEQ"):
            with self.subTest(exit_button=exit_button):
                script = (ready() + REC_TAP + clocks(4, start=True) + ["key 7 down"] +
                          clocks(6) + ["key 7 up"] + clocks(30) +
                          ["expect cb_record_lamp 2", "expect hub_part_buddy_gate 5",
                           "tap " + exit_button, "wait 40", "expect cb_record_lamp 0",
                           "expect hub_part_rec 4", "expect led_playing 1"] + clocks(60) +
                          ["expect hub_part_buddy_bars 1", "expect hub_part_buddy_notes 1",
                           "expect hub_part_buddy_gate 5", "expect led_playing 1"] + STOP)
                out, _, _ = run(script)
                self.assertEqual(out.returncode, 0, out.stdout[-3000:] + out.stderr)

    def test_leaving_buddy_play_finishes_a_held_note(self):
        # The ending gesture closes the recorded gate just as a REC tap would,
        # even if the player hasn't released the physical key yet.
        for gesture in (REC_TAP, ["tap HOME", "wait 40"]):
            with self.subTest(gesture=gesture):
                script = (ready() + REC_TAP + clocks(4, start=True) + ["key 7 down"] +
                          clocks(10) + gesture + ["expect hub_part_rec 4",
                          "expect hub_part_buddy_gate 9"] + clocks(40) + ["key 7 up"] +
                          ["expect hub_part_buddy_gate 9", "expect hub_part_buddy_notes 1"] + STOP)
                out, _, _ = run(script)
                self.assertEqual(out.returncode, 0, out.stdout[-3000:] + out.stderr)

    def test_leaving_disarms_buddy_play_before_start(self):
        first_key = ["press REC", "press PLAY", "wait 100", "release PLAY", "release REC", "wait 40"]
        for arm, state in ((REC_TAP, 1), (first_key, 2)):
            with self.subTest(state=state):
                script = (ready() + arm + [f"expect hub_part_rec {state}", "tap HOME", "wait 40",
                          "expect cb_record_lamp 0", "expect hub_part_rec 4"] + clocks(100, start=True) +
                          ["expect hub_part_rec 4", "expect hub_part_buddy_notes 0", "expect led_playing 1"] + STOP)
                out, _, _ = run(script)
                self.assertEqual(out.returncode, 0, out.stdout[-3000:] + out.stderr)

    def test_zero_lanes_finishes_held_gate_and_no_latent_rec(self):
        script = (ready() + REC_TAP + clocks(4, start=True) + ["key 7 down"] +
                  clocks(10) + [ZERO_LANES, "wait 40", "expect cb_page 18",
                    "expect hub_part_rec 4", "expect cb_record_lamp 0",
                    "expect hub_part_buddy_gate 9", "expect led_playing 1"] +
                  REC_TAP + ["expect hub_part_rec 4", "expect cb_record_lamp 0"] +
                  ["usbh midi F8", "wait 20"] * 100 + ["key 7 up",
                    "expect hub_part_buddy_gate 9", "expect hub_part_buddy_bars 1",
                    "expect hub_part_buddy_notes 1", "expect led_playing 1"] + STOP)
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout[-3000:] + out.stderr)

    def test_zero_lanes_disarms_before_start(self):
        first_key = ["press REC", "press PLAY", "wait 100", "release PLAY", "release REC", "wait 40"]
        for arm, state in ((REC_TAP, 1), (first_key, 2)):
            with self.subTest(state=state):
                script = (ready() + arm + [f"expect hub_part_rec {state}", ZERO_LANES,
                    "wait 40", "expect hub_part_rec 4", "expect cb_record_lamp 0",
                    "usbh midi FA", "wait 20", "key 7 down", "key 7 up",
                    "expect hub_part_rec 4", "expect hub_part_buddy_notes 0",
                    "expect led_playing 1"] + STOP)
                out, _, _ = run(script)
                self.assertEqual(out.returncode, 0, out.stdout[-3000:] + out.stderr)

    def test_rec_tap_ends_pass_when_nonzero_route_temporarily_unready(self):
        # A different nonzero lane starts a preset lookup, not an explicit removal.
        # Merely becoming unready must not end REC, but REC itself must still work.
        script = (ready() + REC_TAP + clocks(4, start=True) + ["key 7 down"] +
                  clocks(6) + ["key 7 up", "usbh pkt 0aab7e55", "wait 20",
                    "expect bp_ready 0", "expect hub_part_rec 3"] +
                  REC_TAP + ["expect hub_part_rec 4", "expect cb_record_lamp 0",
                    "expect hub_part_buddy_notes 1", "expect led_playing 1"] + STOP)
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout[-3000:] + out.stderr)

    def test_buddy_play_knob_page_does_not_finish_rec(self):
        script = (ready() + REC_TAP + clocks(4, start=True) + ["key 7 down"] + clocks(6) +
                  ["key 7 up", "spin SELECT 1", "wait 30", "expect cb_page 18",
                   "expect hub_part_rec 3", "expect cb_record_lamp 2"] + clocks(90) +
                  ["expect hub_part_buddy_bars 2"] + STOP)
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout[-3000:] + out.stderr)

    def test_a_part_made_while_playing_takes_the_shared_bar_phase(self):
        # REC on a running Rhythm makes the part (and the part table) mid-bar: its position
        # follows the bar the clock is in, so a key 40 pulses in lands on step 7, not step 1.
        script = (ready() + ["usbh midi FA", "wait 20"] + clocks(40) + REC_TAP +
                  ["expect hub_part_rec 3"] + clocks(2) + ["key 7 down"] + clocks(4) +
                  ["key 7 up"] + clocks(20) + STOP + ["expect hub_part_buddy_notes 1", sample("hub_part_buddy_step")])
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout[-3000:] + out.stderr)
        step = values(out.stdout, "hub_part_buddy_step")[0]
        self.assertIn(step, (7, 8), out.stdout[-1500:])


if __name__ == "__main__":
    unittest.main()
