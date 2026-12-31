"""Where a Buddy Play part plays on the test hub (#1280, Pacdot's acceptance check on PR 1284).

The part plays only while the FM-1 shows Buddy Play with 08blunt.mod's tracks chosen, but its
position follows the Rhythm's clock everywhere. So leaving the page and coming back resumes
it in phase with the drums, with no stuck or doubled notes, while a Track 3 synth part plays
on throughout. When Buddy Grid comes back (08blunt.mod exits) the Buddy Play part goes quiet
and the FM-1 sends nothing to the Rhythm's tracks; Track 3 plays on."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from hub_walkthrough import BLUNT, BP_CARD  # noqa: E402
from rhythm_standin import RhythmStandin  # noqa: E402

try:
    import unicorn
except ImportError:
    unicorn = None

BUDDY_PLAY = 18
BAR_MS = 96 * 21


def onsets(c, start):
    """Buddy Play note-ons the FM-1 sent since hub_log[start], each with the Rhythm clock pulse
    (mod 96, counted from the last Start) it landed on; and every channel message it sent."""
    pulse, found, sent = 0, [], []
    for _, way, m in c.hub_log[:start]:
        if way == "R->F" and m[:1] == [0xFA]:
            pulse = 0
        elif way == "R->F" and m[:1] == [0xF8]:
            pulse += 1
    for _, way, m in c.hub_log[start:]:
        if way == "R->F" and list(m[:1]) == [0xFA]:
            pulse = 0
        elif way == "R->F" and list(m[:1]) == [0xF8]:
            pulse += 1
        elif way == "F->R" and m and 0x80 <= m[0] < 0xF0:
            sent.append(list(m))
            if m[0] >> 4 == 9 and m[2]:
                found.append((m[0] & 15, m[1], pulse % 96))
    return found, sent


def balanced(sent):
    """Every Buddy Play note-on has its note-off: nothing left sounding."""
    held = {}
    for m in sent:
        if m[0] >> 4 in (8, 9):
            key = (m[0] & 15, m[1])
            held[key] = held.get(key, 0) + (1 if m[0] >> 4 == 9 and m[2] else -1)
    return all(v <= 0 for v in held.values()), held


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class BuddyPlayHubPartsView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def test_leaving_the_page_and_buddy_grid_returning(self):
        self.check_view_playback(end_by_home=False)

    def test_leaving_during_rec_finishes_the_pass_without_stopping_other_parts(self):
        self.check_view_playback(end_by_home=True)

    def test_last_blunt_lane_removed_during_rec_finishes_only_buddy_play(self):
        self.check_view_playback(end_by_home=False, end_by_lane=True)

    def check_view_playback(self, end_by_home, end_by_lane=False):
        c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.pump(1500)
        c.to_bridge("rhythm", [0xCF, 5])
        c.pump(100)
        # Track 3: an FM-1 Bass with two drawn notes, through the real Buddy Grid module.
        grid = c.rhythm
        c.rhythm_tap(8); c.rhythm_tap(2); c.fm1_turn("SELECT", 2)
        c.pump(100); c.fm1_tap("SEL"); c.pump(600)
        c.rhythm_tap(9)
        for pad in (0, 8):
            c.rhythm_pad(pad); c.pump(80); c.rhythm_pad(pad, 0)
        c.pump(300)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        # 08blunt.mod: Track 4 alone for the last-lane test, tracks 4-6 otherwise.
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        lanes = (3,) if end_by_lane else (3, 4, 5)
        for i in lanes:
            c.rhythm_tap(i)
        c.pump(3000)
        self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(40))
        c.fm1_tap("REC")
        if c.fm1_value("hub_part_rec") != 1:   # a first REC may read the project's parts first
            c.pump(2500)
            c.fm1_tap("REC")
        self.assertEqual(c.fm1_value("hub_part_rec"), 1, c.hub_log_text(30))
        c.rhythm_start(); c.pump(400)
        c.fm1_key(7, 100); c.pump(150); c.fm1_key(7, 0)
        c.pump(600)
        # End the pass inside bar 1. Neither HOME nor last-lane removal should
        # grow a silent bar or stop the other part.
        gate = c.fm1_value("hub_part_buddy_gate")
        if end_by_lane:
            # The actual shipped module sends the zero-mask beacon, not a fabricated FM-1 reply.
            c.rhythm_tap(lanes[0]); c.pump(100)
            self.assertEqual(c.fm1_value("cb_page"), BUDDY_PLAY)
            self.assertEqual(c.fm1_value("bp_ready"), 0)
        else:
            c.fm1_tap("HOME" if end_by_home else "REC")
        if end_by_home or end_by_lane:
            self.assertEqual(c.fm1_value("cb_record_lamp"), 0)
            self.assertEqual(c.fm1_value("hub_part_rec"), 4)
            mark, plays = len(c.hub_log), c.fm1_value("hub_part_plays")
            c.pump(2 * BAR_MS)
            self.assertEqual(c.fm1_value("hub_part_buddy_bars"), 1)
            self.assertEqual(c.fm1_value("hub_part_buddy_gate"), gate)
            self.assertEqual(c.fm1_value("led_playing"), 1)
            self.assertGreaterEqual(c.fm1_value("hub_part_plays") - plays, 4)
            self.assertEqual(onsets(c, mark)[0], [])
            self.assertFalse(c.card.writes)
            if end_by_lane:
                # REC with no lane must refuse a new pass, not arm a latent one.
                c.fm1_tap("REC")
                self.assertEqual(c.fm1_value("hub_part_rec"), 4)
                self.assertEqual(c.fm1_value("cb_record_lamp"), 0)
        c.rhythm_stop(); c.pump(200)
        if end_by_lane:
            c.rhythm_tap(lanes[0]); c.pump(3000)
            self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(40))
        if end_by_home:
            c.fm1_turn("PRESET", 1); c.pump(1500)
            self.assertEqual(c.fm1_value("cb_page"), BUDDY_PLAY)
            self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(40))
        self.assertEqual(c.fm1_value("hub_part_buddy_notes"), 1)
        self.assertEqual(c.fm1_value("hub_part_buddy_bars"), 1)
        self.assertEqual(c.fm1_value("hub_part_notes"), 3)   # Track 3's two and Buddy Play's one

        # A: on the Buddy Play page, two bars.
        c.rhythm_start()
        mark, plays = len(c.hub_log), c.fm1_value("hub_part_plays")
        c.pump(2 * BAR_MS)
        a, _ = onsets(c, mark)
        self.assertEqual(len(a), 2, c.hub_log_text(60))      # once a bar
        phase = {p for _, _, p in a}
        self.assertEqual(len(phase), 1, a)
        a_plays = c.fm1_value("hub_part_plays") - plays
        self.assertGreaterEqual(a_plays, 2 + 4)               # Buddy Play twice, Track 3 twice a bar

        # B: another FM-1 page, 08blunt.mod and its tracks still chosen.
        c.fm1_tap("HOME"); c.pump(100)
        self.assertNotEqual(c.fm1_value("cb_page"), BUDDY_PLAY)
        mark, plays = len(c.hub_log), c.fm1_value("hub_part_plays")
        c.pump(2 * BAR_MS)
        b, sent = onsets(c, mark)
        self.assertEqual(b, [], c.hub_log_text(60))          # Buddy Play is quiet off its page
        self.assertGreaterEqual(c.fm1_value("hub_part_plays") - plays, 4)   # Track 3 plays on
        self.assertTrue(balanced(sent)[0], sent)

        # A again: PRESETS brings the page back; the part resumes on the same pulse of the bar.
        c.fm1_turn("PRESET", 1); c.pump(1500)
        self.assertEqual(c.fm1_value("cb_page"), BUDDY_PLAY)
        self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(40))
        mark = len(c.hub_log)
        c.pump(2 * BAR_MS)
        a2, sent = onsets(c, mark)
        self.assertGreaterEqual(len(a2), 1, c.hub_log_text(60))
        self.assertEqual({p for _, _, p in a2}, phase, (a, a2))
        self.assertEqual(len({(ch, n) for ch, n, _ in a2}), len({(ch, n) for ch, n, _ in a}) or 1)

        # Buddy Grid comes back: 08blunt.mod has exited, so Buddy Play's route ends.
        c.rhythm = grid
        mark, plays = len(c.hub_log), c.fm1_value("hub_part_plays")
        c.rhythm_tap(8); c.rhythm_tap(2)        # Sample, then Track 3: Buddy Grid's focus word
        c.pump(2 * BAR_MS)
        self.assertEqual(c.fm1_value("hub_part_buddy_notes"), 1)   # kept, just quiet
        after, sent = onsets(c, mark)
        self.assertEqual(after, [], c.hub_log_text(60))
        ons = [m for m in sent if m[0] >> 4 == 9 and m[2]]
        controls = [m for m in sent if m[0] >> 4 == 11]
        self.assertEqual((ons, controls), ([], []), c.hub_log_text(80))   # no native track touched
        self.assertGreaterEqual(c.fm1_value("hub_part_plays") - plays, 4)   # Track 3 plays on
        c.rhythm_stop(); c.pump(200)
        _, sent = onsets(c, 0)
        ok, held = balanced(sent)
        self.assertTrue(ok, held)
        if end_by_home or end_by_lane:
            # The ended pass remains one Undo, even after returning
            # to Grid and then reopening Buddy Play, and leaves Track 3 intact.
            c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
            for i in lanes:
                c.rhythm_tap(i)
            c.pump(3000)
            self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(40))
            c.fm1_buttons("REC"); c.pump(1200); c.fm1_buttons(); c.pump(400)
            self.assertEqual(c.fm1_value("hub_part_buddy_notes"), 0)
            self.assertEqual(c.fm1_value("hub_part_notes"), 2)
            self.assertFalse(c.card.writes)


if __name__ == "__main__":
    unittest.main()
