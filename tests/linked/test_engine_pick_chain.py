"""Change a slot's engine by long press through the whole route (#550): hold the
slot's number in Buddy Grid's Sample view, turn Start to browse, release to apply
(docs/USER_MANUAL.md). The shipped module sends the hold, the real bridge drives
the FM-1's slot picker, and the compiled FM-1 host shows the result."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, lane_storage, node_ok  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

CB = [0xF0, 0x7D, 0x43, 0x42]
BASS, CHORD, FM, ORGAN = 4, 5, 6, 7
FORMANT = 8
CB_SLOT, CB_BASS, CB_ORGAN, CB_FORMANT = 12, 13, 16, 17


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class EnginePickChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    track8_module = None

    def setUp(self):
        # Track 3 is Bass with one note (tests/linked/chain.py lane_storage).
        self.c = Chain(self.host, lane_storage({10: {"pitch": 64, "velocity": 96, "gate": 18}}),
                       track8_module=self.track8_module)
        self.addCleanup(self.c.close)
        c = self.c
        c.pump(400)
        c.rhythm_tap(8)            # Sample
        c.rhythm_tap(2)            # Track 3
        c.pump(300)
        self.assertIn("Track 3 · Bass", c.reports)
        self.assertEqual(c.fm1_value("cb_page"), CB_BASS)

    def send(self, msgs):
        for m in msgs:
            self.c.to_bridge("rhythm", m)

    def cb(self, cmd, since=0):
        return [m[5:-1] for m in self.c.to_fm1[since:] if m[:4] == CB and m[4] == cmd]

    def hold(self, index):
        self.send(self.c.rhythm.button(index, True))
        self.c.pump(600)          # past the module's ~350 ms hold

    def browse(self, steps):
        for _ in range(abs(steps)):
            self.send(self.c.rhythm.knob(1, 4 if steps > 0 else -4))   # one detent group moves one engine
            self.c.pump(200)

    def release(self, index):
        self.send(self.c.rhythm.button(index, False))
        self.c.pump(600)

    def rack_type(self, slot):
        rack = self.cb(87)[-1]
        return rack[3 * slot]

    def test_hold_browse_release_changes_only_that_slot(self):
        c = self.c
        before = len(c.to_fm1)
        self.hold(2)
        # The FM-1 opens its slot picker on the slot's current engine.
        self.assertEqual(self.cb(67, before), [[2, BASS]])
        self.assertEqual(c.fm1_value("cb_page"), CB_SLOT)
        self.browse(3)
        self.assertEqual(self.cb(67, before), [[2, BASS], [2, CHORD], [2, FM], [2, ORGAN]])
        self.assertEqual(c.fm1_value("cb_page"), CB_SLOT, "browsing alone applies nothing")
        self.release(2)
        # Applied on release: the rack, the FM-1's page and the bridge agree.
        self.assertEqual(c.fm1_value("cb_page"), CB_ORGAN)
        self.assertEqual([self.rack_type(s) for s in range(3)], [1, 2, ORGAN])
        self.assertIn([2, ORGAN], self.cb(65, before))
        # The Rhythm's own pattern is not written.
        self.assertEqual(c.rhythm.pattern_writes, [])

    def test_release_without_browsing_keeps_the_engine(self):
        c = self.c
        before = len(c.to_fm1)
        self.hold(2)
        self.assertEqual(self.cb(67, before), [[2, BASS]])
        self.release(2)
        # The slot is announced again with its own engine; nothing else is offered or assigned.
        self.assertEqual({e for _, e in self.cb(65, before)}, {BASS})
        self.assertFalse([r for r in self.cb(87, before) if r[6] != BASS])
        self.assertEqual(self.rack_type(2), BASS)
        self.assertEqual(c.fm1_value("cb_page"), CB_BASS)

    def test_without_a_track_8_module_browsing_stops_before_formant(self):
        c = self.c
        before = len(c.to_fm1)
        self.hold(2)
        self.browse(6)
        offered = [e for _, e in self.cb(67, before)]
        self.assertEqual(offered[-1], ORGAN)
        self.assertNotIn(8, offered, "Formant needs a published Arrhythmia module on Track 8")
        self.release(2)
        self.assertEqual(self.rack_type(2), ORGAN)


class Track8ModuleChain(EnginePickChain):
    """A pack whose Track 8 runs an Arrhythmia engine (Formant), published in the
    card's engine status: the bridge offers Formant, but only on one slot."""
    track8_module = "formant"

    def test_without_a_track_8_module_browsing_stops_before_formant(self):
        self.skipTest("this pack has one")

    def test_track_8_takes_the_packs_formant_and_a_second_is_refused(self):
        c = self.c
        self.assertIn([3, 1], self.cb(104), "the bridge told the FM-1 the engine is available")
        c.rhythm_tap(7)            # Track 8
        c.pump(300)
        before = len(c.to_fm1)
        self.hold(7)
        self.browse(7)
        self.assertEqual([e for _, e in self.cb(67, before)][-1], FORMANT)
        self.release(7)
        self.assertEqual(self.rack_type(7), FORMANT)
        self.assertEqual(c.fm1_value("cb_page"), CB_FORMANT)
        # Formant on Track 3 as well: offered while browsing, refused on release.
        c.rhythm_tap(2)
        c.pump(300)
        before = len(c.to_fm1)
        self.hold(2)
        self.browse(6)
        self.assertEqual([e for _, e in self.cb(67, before)][-1], FORMANT)
        self.release(2)
        self.assertIn("Formant needs the active pack engine and one free assignment.", c.reports)
        self.assertEqual((self.rack_type(2), self.rack_type(7)), (BASS, FORMANT))
        self.assertEqual(c.rhythm.pattern_writes, [])


if __name__ == "__main__":
    unittest.main()
