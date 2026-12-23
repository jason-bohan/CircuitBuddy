"""Change a slot's engine by long press through the whole route (#550): hold the
slot's number in Buddy Grid's Sample view, turn Start to browse, release to apply
(docs/USER_MANUAL.md). The shipped module sends the hold, the real bridge drives
the FM-1's slot picker, and the compiled FM-1 host shows the result."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, lane_storage, node_ok, hub_covered  # noqa: E402
from rhythm_standin import engine_status  # noqa: E402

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
class EnginePickerHarness(unittest.TestCase):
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

class EnginePickChain(EnginePickerHarness):
    track8_module = "samples"

    @hub_covered('tests/firmware/test_hub_engines.py')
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

    @hub_covered('tests/firmware/test_hub_engines.py')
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

    @hub_covered('tests/firmware/test_hub_engines.py')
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
        c.rhythm_tap(7)
        c.pump(300)
        self.hold(7)
        self.browse(3)
        self.release(7)
        self.assertEqual(self.rack_type(7), BASS)


class Track8ModuleChain(EnginePickerHarness):
    """A pack whose Track 8 runs an Arrhythmia engine (Formant), published in the
    card's engine status: the bridge offers Formant, but only on one slot."""
    track8_module = "formant"

    @hub_covered('tests/linked/test_hub_track8_ownership.py')
    def test_track_8_takes_the_packs_formant_and_a_second_is_refused(self):
        c = self.c
        self.assertIn([3, 1], self.cb(104), "the bridge told the FM-1 the engine is available")
        c.rhythm_tap(7)            # Track 8
        c.pump(300)
        c.to_bridge("fm", [*CB, 66, 7, BASS, 247])
        c.pump(200)
        self.assertTrue(any("Track 8" in m and "Formant" in m for m in c.reports))
        before = len(c.to_fm1)
        self.hold(7)
        self.browse(2)
        self.assertEqual({e for _, e in self.cb(67, before)}, {FORMANT})
        self.release(7)
        self.assertEqual(self.rack_type(7), FORMANT)
        self.assertEqual(c.fm1_value("cb_page"), CB_FORMANT)
        # Other tracks retain their ordinary picker and the one-Formant guard.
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

    @hub_covered('tests/linked/test_hub_track8_ownership.py')
    def test_non_formant_engine_owns_track_8_without_replacing_it(self):
        c = Chain(self.host, lane_storage(), track8_module="rings")
        self.addCleanup(c.close)
        c.pump(400)
        c.rhythm_tap(8)             # Sample
        c.rhythm_tap(7)             # Track 8
        c.pump(300)
        before = len(c.to_fm1)
        reports = len(c.reports)
        for m in c.rhythm.button(7, True):
            c.to_bridge("rhythm", m)
        c.pump(600)
        for m in c.rhythm.knob(1, 4) + c.rhythm.button(7, False):
            c.to_bridge("rhythm", m)
        c.pump(600)
        self.assertFalse([m for m in c.to_fm1[before:] if m[:5] == [*CB, 67]])
        self.assertTrue(any("Track 8" in m and "Rings" in m for m in c.reports[reports:]))
        c.to_bridge("fm", [*CB, 66, 7, BASS, 247])
        c.pump(200)
        racks = [m[5:-1] for m in c.to_fm1 if m[:5] == [*CB, 87]]
        self.assertEqual(racks[-1][21], 0)
        self.assertEqual(c.rhythm.pattern_writes, [])


class Track8DelayedChain(EnginePickerHarness):
    # The stand-in stays silent until the test explicitly releases its reply.
    track8_module = None

    def attempt_from_both_faces(self):
        c = self.c
        c.rhythm_tap(7)
        c.pump(200)
        self.assertEqual(c.fm1_value("cb_page"), CB_SLOT)
        c.fm1_turn("SELECT",3)
        c.pump(80)
        before = len(c.fm1_out)
        c.fm1_tap("SEL")
        self.assertIn([*CB,66,7,BASS,247],c.fm1_out[before:])
        self.assertEqual(self.rack_type(7),0)
        before = len(c.to_fm1)
        self.hold(7)
        self.browse(1)
        self.release(7)
        self.assertEqual(self.cb(67,before),[])
        self.assertEqual(self.rack_type(7),0)

    @hub_covered('tests/linked/test_hub_track8_ownership.py')
    def test_delayed_owner_refuses_both_faces_and_never_applies_the_old_choice(self):
        c = self.c
        self.attempt_from_both_faces()
        self.assertTrue(any("Checking Track 8" in m or "Track 8 engine unverified" in m for m in c.reports))
        c.to_bridge("rhythm",engine_status("samples",6))  # previous pack
        c.pump(100)
        self.attempt_from_both_faces()
        c.to_bridge("rhythm",engine_status("rings",7))
        c.pump(250)
        self.assertEqual(self.rack_type(7),0)  # nothing queued or assigned after verification
        self.assertTrue(any("Track 8" in m and "Rings" in m for m in c.reports))
        self.attempt_from_both_faces()
        self.assertEqual(c.rhythm.pattern_writes,[])

    @hub_covered('tests/linked/test_hub_track8_ownership.py')
    def test_verified_sample_only_reopens_track_8_for_a_fresh_choice(self):
        c = self.c
        self.attempt_from_both_faces()
        c.to_bridge("rhythm",engine_status("samples",7))
        c.pump(250)
        self.assertEqual(self.rack_type(7),0)
        self.assertIn("Track 8: samples only.",c.reports)
        c.fm1_turn("SELECT",3)
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(150)
        self.assertEqual(self.rack_type(7),BASS)
        self.assertEqual(c.rhythm.pattern_writes,[])


if __name__ == "__main__":
    unittest.main()
