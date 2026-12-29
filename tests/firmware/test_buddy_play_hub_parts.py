"""Buddy Play parts on the hub (#1280): FM-1 REC on the Buddy Play page records the keys into a
part the FM-1 keeps (firmware/hub-parts.h HP_BUDDY), and the Rhythm's clock plays it back
through Buddy Play's own voices (firmware/buddy-play-direct.h). The compiled 08blunt.mod
chooses the tracks, as in test_native_blunt.py."""
import re
import unittest

from test_chord_engine import run, values
from test_native_blunt import announcement, open_blunt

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


if __name__ == "__main__":
    unittest.main()
