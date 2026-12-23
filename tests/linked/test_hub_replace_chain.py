"""Replace for recorded parts on the test hub (no bridge), firmware/hub-parts.h.

Over the bridge, each synth track records in Overdub or Replace (web/jacquard-take.js): K3 on the
FM-1 roll, or the Rhythm's REC held with 7/8, picks the mode. In Replace, from the pass's first note
every step the playhead passes loses the notes it had, unless the pass played one there, and holding
REC undoes the pass with the cleared notes back. The hub's own parts do the same."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

SAMPLE, NOTE, REC = 8, 9, 16          # Rhythm buttons
KEY, PITCH = 5, 58                    # FM-1 key 5 at the default octave
DRAWN = {2: 61, 6: 62}                # Track 3's bar before the pass: step -> pitch


def pad(base, step, pitch):
    return (base + 3 - pitch) * 8 + step % 8


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubReplaceChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def track3(self):
        """Track 3 Bass with two notes drawn in the Note grid, the FM-1 roll up."""
        c = Chain(self.host, {}, hub=True)
        self.addCleanup(c.close)
        c.pump(1500)
        c.rhythm_tap(SAMPLE); c.rhythm_tap(2); c.pump(200)                    # Rhythm: Sample, Track 3
        c.fm1_turn("SELECT", 2); c.pump(100); c.fm1_tap("SEL"); c.pump(200)   # Bass on the FM-1
        c.rhythm_tap(NOTE); c.pump(300)
        for step, pitch in DRAWN.items():
            c.rhythm_pad(pad(60, step, pitch)); c.pump(60); c.rhythm_pad(pad(60, step, pitch), 0); c.pump(150)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2, c.hub_log_text())
        return c

    def one_pass(self, c):
        """Play, REC (recording at once), one FM-1 key, a whole bar more, then REC to finish."""
        c.rhythm_start(); c.pump(200)
        c.rhythm_press(REC); c.rhythm_press(REC, False); c.pump(300)
        self.assertEqual(c.fm1_value("hub_part_rec"), 3, c.hub_log_text())
        c.fm1_key(KEY, 100); c.pump(120); c.fm1_key(KEY, 0)
        c.pump(2200)                                       # past the bar line: every step played
        c.rhythm_press(REC); c.rhythm_press(REC, False); c.pump(300)
        c.rhythm_stop(); c.pump(300)
        self.assertEqual(c.fm1_value("hub_part_rec"), 4)

    def test_replace_clears_the_bar_and_hold_rec_brings_it_back(self):
        c = self.track3()
        self.assertEqual(c.fm1_value("hub_part_replace"), 0, "Overdub to start, as over the bridge")
        c.fm1_turn("K3", 1); c.pump(200)                   # K3 on the roll: Replace
        self.assertEqual(c.fm1_value("hub_part_replace"), 1, c.hub_log_text())
        self.one_pass(c)
        self.assertEqual((c.fm1_value("hub_part_notes"), c.fm1_value("hub_part_pitch")), (1, PITCH),
                         "only the played note is left")

        c.fm1_buttons("REC"); c.pump(1200); c.fm1_buttons(); c.pump(400)   # hold REC: undo
        self.assertEqual(c.fm1_value("hub_part_notes"), 2, "the drawn notes are back")
        self.assertEqual(c.fm1_value("hub_part_step1"), 0)
        self.assertNotEqual(c.fm1_value("hub_part_pitch"), PITCH)

    def test_overdub_keeps_the_drawn_notes(self):
        c = self.track3()
        c.fm1_turn("K3", 1); c.pump(200)
        c.fm1_turn("K3", -1); c.pump(200)                  # and back to Overdub
        self.assertEqual(c.fm1_value("hub_part_replace"), 0)
        self.one_pass(c)
        self.assertEqual(c.fm1_value("hub_part_notes"), 3)

    def test_rhythm_rec_held_with_8_picks_replace(self):
        c = self.track3()
        c.rhythm_press(REC); c.pump(30)
        c.rhythm_tap(7)                                    # REC held + 8: Replace (Buddy Grid's AF 109 5)
        c.rhythm_press(REC, False); c.pump(300)
        self.assertEqual(c.fm1_value("hub_part_replace"), 1, c.hub_log_text())
        self.assertEqual(c.fm1_value("hub_part_rec"), 4, "choosing the mode doesn't arm")


if __name__ == "__main__":
    unittest.main()
