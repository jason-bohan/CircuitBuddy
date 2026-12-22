"""#729: prove the transport probe distinguishes an unhandled gesture from a guest transition."""
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/emulation_dashboard"))
from test_go_cr_renode_script import StandinGuest, unicorn  # noqa: E402
from hub_transport_probe import probe  # noqa: E402


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubTransportProbe(unittest.TestCase):
    def toggle(self, guest):
        if guest.playing:
            guest.playing = False
            return guest._packets(guest.rhythm.clock(3) + [[0xFC]]) + guest.tick(460)
        return guest.press_play(guest)

    def test_standin_does_not_pretend_gesture_or_realtime_works(self):
        guest = StandinGuest()
        report = probe(guest, self.toggle, evidence_kind="synthetic stand-in")
        self.assertEqual(report["result"], "measured", report)
        self.assertEqual(report["evidence_kind"], "synthetic stand-in")
        self.assertFalse(report["gesture_toggles"])
        self.assertFalse(report["realtime_toggles"])
        self.assertFalse(report["external_clock_toggles"])
        self.assertFalse(report["internal_stop_alone"])
        self.assertFalse(report["internal_stop_after_clock"])
        self.assertEqual(report["cases"][0]["after"]["running"], 1)
        self.assertEqual(report["cases"][1]["after"]["running"], 0)
        self.assertEqual(report["cases"][2]["after"]["running"], 0)
        self.assertEqual(report["cases"][2]["start"], 0)
        self.assertFalse(guest.playing)
        self.assertEqual(guest.rhythm.pattern_writes, [])

    def test_bad_positive_control_is_inconclusive(self):
        guest = StandinGuest()
        report = probe(guest, lambda g: g.tick(460), evidence_kind="synthetic stand-in")
        self.assertEqual(report["result"], "inconclusive: positive control failed")
        self.assertNotIn("gesture_toggles", report)
        self.assertNotIn("realtime_toggles", report)


if __name__ == "__main__":
    unittest.main()
