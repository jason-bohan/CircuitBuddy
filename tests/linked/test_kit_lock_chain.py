"""Held kit-hit locks through the whole route (#575, contract row BDY-04): with
the 16-sound kit focused, a held Rhythm kit pad in the shipped Buddy Grid module
reaches the real bridge as its held mask (AF 114 / AF 113), which holds that
sound's nearest hit. Rhythm Start (AF 111) then locks that hit only, and the
compiled FM-1 reads "LOCK step n"; LP Filter (AF 86) and Distortion (AF 84)
lock its Cutoff and Drive the same way (#575). Released, the same knobs edit the
sound's base. Knob turns stay on AF 80..87, apart from the layout on AF 56..66 (#573)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, node_ok, hub_gap  # noqa: E402
from test_kit_chain import CARD  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

CB = [0xF0, 0x7D, 0x43, 0x42]
KIT_PADS = [20, 21, 22, 23, 28, 29, 30, 31]   # Buddy Grid's default kit block, pads 1-8
START, DISTORTION, LP_FILTER = 1, 4, 6        # Rhythm macro knobs (zero-based): AF 111, AF 84, AF 86
KICK, SNARE = 48, 49                          # kit hit pitches: 48 + sound
# A saved 16-sound kit on Track 1: Kick (sound 1) on steps 1 and 9, Snare (sound 2) on step 5.
PHRASE = {"version": 1, "bars": 1, "chords": {}, "automation": {},
          "notes": {"0": {"pitch": KICK, "velocity": 96, "gate": 1},
                    "4": {"pitch": SNARE, "velocity": 96, "gate": 1},
                    "8": {"pitch": KICK, "velocity": 96, "gate": 1}}}
KIT = {"sounds": [0, 1] + [None] * 14, "pads": list(range(8)), "shape": 0, "positions": KIT_PADS}
SLOTS = "CircuitBuddy.Slots.7.5"
STORAGE = {"circuitbuddy.rhythm.followProject": json.dumps({"pack": 7, "project": 5}),
           SLOTS: json.dumps([{"type": 1, "phrase": PHRASE, "kit": KIT}])}


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class KitLockChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        self.c = Chain(self.host, STORAGE, card=CARD)
        self.addCleanup(self.c.close)
        self.c.pump(1500)
        self.c.rhythm_tap(8)        # Sample
        self.c.rhythm_tap(0)        # number 1: the drum kit
        self.c.pump(300)

    def turn(self, knob, delta):
        """Turn a Rhythm macro knob; the bridge's Kit readouts (cmd 108, kind 2) that follow."""
        c = self.c
        since = len(c.to_fm1)
        for msg in c.rhythm.knob(knob, delta):
            c.to_bridge("rhythm", msg)
        c.pump(100)
        return [m for m in c.to_fm1[since:] if m[:6] == CB + [108, 2]]

    def hold(self, pad, down=True):
        self.c.rhythm_pad(KIT_PADS[pad], 96 if down else 0)
        self.c.pump(100)

    def saved(self):
        slot = json.loads(self.c.bridge_storage()[SLOTS])[0]
        return slot["phrase"]["notes"], slot["kit"]

    @staticmethod
    def readout(msg):
        """(parameter, value, text) of a Kit readout: 0 Start, 1 Cutoff, 2 Drive."""
        return msg[6], msg[7], bytes(msg[8:-1]).decode()

    @hub_gap(10)
    def test_a_held_kit_pad_locks_start_on_its_nearest_hit_only(self):
        # Held at the top of the bar: Kick's nearest hit is step 1.
        self.hold(0)
        self.assertIn("Step 1 · Sound 1 held", self.c.reports)
        out = self.turn(START, 10)
        self.assertEqual([self.readout(m) for m in out], [(0, 10, "LOCK step 1")])
        notes, kit = self.saved()
        self.assertEqual(notes["0"].get("start"), 10, "the held hit is locked")
        self.assertNotIn("start", notes["8"], "the other kick is untouched")
        self.assertNotIn("start", notes["4"], "the snare is untouched")
        self.assertNotIn("start", kit, "the sound's base Start is untouched")

        # Released: the same knob edits the base Start of the sound, and the lock stays.
        self.hold(0, False)
        out = self.turn(START, 5)
        self.assertTrue(out, "the FM-1 got a Kit readout")
        self.assertEqual(self.readout(out[-1])[:2], (0, 5))
        self.assertNotIn("LOCK", self.readout(out[-1])[2])
        notes, kit = self.saved()
        self.assertEqual(kit["start"][0], 5)
        self.assertEqual(notes["0"]["start"], 10)
        self.assertNotIn("start", notes["8"])
        self.assertEqual(self.c.rhythm.pattern_writes, [], "locks live in the bridge, not the Rhythm pattern")

    @hub_gap(10)
    def test_a_second_held_pad_takes_the_turn_and_releasing_it_returns_to_the_first(self):
        self.hold(0)                # Kick, step 1
        self.hold(1)                # Snare, step 5: the newest held pad is the target
        out = self.turn(START, 20)
        self.assertEqual([self.readout(m) for m in out], [(0, 20, "LOCK step 5")])
        # Releasing the Snare while the Kick stays held targets the Kick, not a base sound.
        self.hold(1, False)
        out = self.turn(START, 7)
        self.assertEqual([self.readout(m) for m in out], [(0, 7, "LOCK step 1")])
        self.hold(0, False)
        notes, kit = self.saved()
        self.assertEqual((notes["4"].get("start"), notes["0"].get("start")), (20, 7))
        self.assertNotIn("start", notes["8"])
        self.assertNotIn("start", kit)

    @hub_gap(10)
    def test_a_held_kit_pad_locks_cutoff_and_drive_on_its_hit_only(self):
        self.hold(1)                # Snare, step 5
        out = self.turn(LP_FILTER, -30)
        self.assertEqual([self.readout(m) for m in out], [(1, 97, "LOCK step 5")])
        out = self.turn(DISTORTION, 40)
        self.assertEqual([self.readout(m) for m in out], [(2, 40, "LOCK step 5")])
        self.hold(1, False)
        notes, kit = self.saved()
        self.assertEqual((notes["4"].get("cutoff"), notes["4"].get("drive")), (97, 40))
        for step in ("0", "8"):
            self.assertFalse({"cutoff", "drive"} & set(notes[step]), f"the kick on step {int(step) + 1} is untouched")
        self.assertFalse({"cutoff", "drive"} & set(kit), "the sounds' bases are untouched")
        self.assertEqual(self.c.rhythm.pattern_writes, [])

    @hub_gap(10)
    def test_with_nothing_held_cutoff_and_drive_edit_the_base_sound(self):
        # The last sound struck is the base target: strike the Snare, then release it.
        self.hold(1)
        self.hold(1, False)
        out = self.turn(LP_FILTER, -20)
        self.assertEqual([self.readout(m)[:2] for m in out], [(1, 107)])
        out = self.turn(DISTORTION, 30)
        self.assertEqual([self.readout(m)[:2] for m in out], [(2, 30)])
        notes, kit = self.saved()
        self.assertEqual((kit["cutoff"][1], kit["drive"][1]), (107, 30))
        self.assertEqual((kit["cutoff"][0], kit["drive"][0]), (127, 0), "the Kick keeps its base")
        for note in notes.values():
            self.assertFalse({"cutoff", "drive"} & set(note), "no hit is locked")


if __name__ == "__main__":
    unittest.main()
