"""Songs Open with Buddy Play: the opened project's knob file (#1016).

Compiled FM-1 hub with the shipped 08blunt.mod (Buddy Play) in place of Buddy
Grid, Buddy Play tracks chosen, and two saved projects in one pack whose
`CB Knobs` files carry different Cutoff values. The guide's owner selection is
the Rhythm's own Program Change (08blunt.mod sends no project beacon). See
docs/SONG_OPEN.md.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_song_open as song_open
from chain import Chain
from hub_walkthrough import BLUNT, BP_CARD
from rhythm_card import project as native_project
from rhythm_standin import RhythmStandin
from test_buddy_play_knob_file import DEFAULTS, knob_file, session_row
from test_hub_song_open import text_hash


class BuddyPlaySongOpen(song_open.HubSongOpen):
    """The Open rig's host and probes, on a Blunt + Buddy Play rig."""

    def setUp(self):
        c = self.c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        image = native_project("Song", [80]*8)
        c.card.projects = {5: ("Song A", image), 6: ("Song B", image)}
        for project, slot, cutoff in ((5, 2, 38), (6, 3, 91)):
            knobs = DEFAULTS.copy()
            knobs[0] = cutoff
            c.card.samples[slot] = (f"{slot:02d}_CB Knobs {project + 1:02d}-0001.wav",
                                    knob_file([("Blunt", session_row(knobs))]))
        c.pump(1800)
        c._hub_in([0xfc]); c.pump(100)
        c.to_bridge("rhythm", [0xCF, 5])
        c.rhythm_tap(3)
        c.pump(3000)
        self.assertEqual(c.fm1_value("cb_page"), 18, "Buddy Play page")
        self.assertEqual(self.last_cutoff(0), 38, "project A's knobs")

    def last_cutoff(self, start):
        cutoffs = [m[2] for _, way, m in self.c.hub_log[start:]
                   if way == "F->R" and len(m) == 3 and m[0] & 0xF0 == 0xB0 and m[1] == 27]
        return cutoffs[-1] if cutoffs else None

    def guide_to_project_b(self):
        c = self.c
        self.open_songs()
        c.pump(1500)
        c.fm1_turn("SELECT", 1); c.pump(300)
        self.assertEqual(c.fm1_value("songs_project"), 6)
        c.fm1_tap("SEL"); c.fm1_tap("EDIT"); c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 1,
                         f"Songs error {c.fm1_value('songs_error')}")
        c.fm1_turn("K3", 1); c.pump(100)
        self.manual_pack(7)
        c.to_bridge("rhythm", [0xCF, 6]); c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"), 6)
        c.fm1_tap("SEL"); c.pump(2200)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5, "guide ends in a match")

    def test_open_loads_the_opened_projects_knobs(self):
        c = self.c
        self.guide_to_project_b()
        self.assertEqual(c.fm1_value("bp_ready"), 0, "the notice retired project A's knobs")
        start = len(c.hub_log)
        c.fm1_tap("SEL"); c.pump(200)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Opening song - loading knobs"))
        c.pump(3800)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0, "Open leaves Songs")
        self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(40))
        self.assertEqual(self.last_cutoff(start), 91, "project B's knobs, no PRESET turn")
        self.assertIn((5, 7, 3), c.card.reads)
        # no hub parts file in this project; the knobs came first
        self.assertEqual(c.fm1_value("songs_open_pending"), 0)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Song opened - no Buddy parts"))
        self.assertEqual(c.card.writes, [])


for _name in dir(song_open.HubSongOpen):
    if _name.startswith("test_") and _name not in BuddyPlaySongOpen.__dict__:
        setattr(BuddyPlaySongOpen, _name, None)


if __name__ == "__main__":
    unittest.main()
