"""Automatic parts recall on a no-bridge hub must not interrupt Rhythm playback (#864)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import CARD
from test_hub_parts_format_compat import part_file

try:
    import unicorn
except ImportError:
    unicorn = None

FILES = [240, 0, 32, 41, 1, 99, 3]


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class PartsRecallClock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def rig(self):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.samples[2] = ("02_CB Parts 06-0001.wav", part_file(1, 1))
        c.pump(1500)
        c.to_bridge("rhythm", [0xcf, 5]); c.pump(100)
        return c

    @staticmethod
    def track(c):
        c.rhythm_tap(8); c.rhythm_tap(2)
        c.fm1_turn("SELECT", 2); c.pump(100); c.fm1_tap("SEL")

    @staticmethod
    def clocks(c, count=18):
        for _ in range(count):
            c.to_bridge("rhythm", [0xf8]); c.pump(40)

    @staticmethod
    def opens(c, start):
        return [m for _, way, m in c.hub_log[start:] if way == "F->R" and m[:8] == FILES + [64]]

    def test_unknown_clock_defers_recall_until_stop_even_with_idle_clock(self):
        c = self.rig(); start = len(c.hub_log)
        self.clocks(c, 1); self.track(c); self.clocks(c)
        self.assertEqual(self.opens(c, start), [])
        self.assertNotIn((5, 7, 2), c.card.reads)
        self.assertEqual(c.fm1_value("hub_part_notes"), 0)
        c.to_bridge("rhythm", [0xfc]); self.clocks(c, 30)
        self.assertIn((5, 7, 2), c.card.reads)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.fm1_value("hub_part_pitch"), 60)
        self.assertEqual(c.card.writes, [])

    def test_user_edit_while_deferred_is_not_overwritten(self):
        c = self.rig()
        self.clocks(c, 1); self.track(c); self.clocks(c)
        self.assertNotIn((5, 7, 2), c.card.reads)
        c.rhythm_tap(9); c.rhythm_pad(4); c.pump(80); c.rhythm_pad(4, 0); c.pump(200)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        pitch = c.fm1_value("hub_part_pitch")
        c.to_bridge("rhythm", [0xfc]); c.pump(2000)
        self.assertNotIn((5, 7, 2), c.card.reads)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.fm1_value("hub_part_pitch"), pitch)
        self.assertEqual(c.card.writes, [])

    def test_project_switch_while_deferred_recalls_only_latest_project(self):
        c = self.rig()
        c.card.samples[3] = ("03_CB Parts 07-0002.wav", part_file(2, 2))
        self.clocks(c, 1); self.track(c); self.clocks(c)
        c.to_bridge("rhythm", [0xcf, 6]); self.clocks(c, 10)
        self.assertEqual(c.card.reads, [])
        c.to_bridge("rhythm", [0xfc]); self.clocks(c, 36)
        self.assertIn((5, 7, 3), c.card.reads)
        self.assertNotIn((5, 7, 2), c.card.reads)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        self.assertEqual(c.card.writes, [])

    def hold_recall_footer(self, c):
        answer = c.card.answer
        footer = []

        def delay(msg):
            replies = answer(msg)
            if len(msg) >= 20 and msg[7] == 1 and msg[19] == 2 and msg[18] == 2:
                footer.extend(r for r in replies or [] if r[:8] == FILES + [3])
                return [r for r in replies or [] if r[:8] != FILES + [3]]
            return replies

        c.card.answer = delay
        self.track(c)
        for _ in range(25):
            c.pump(80)
            if footer:
                break
        self.assertTrue(footer, c.hub_log_text(30))
        self.assertTrue(c.card.session)
        self.assertEqual(c.fm1_value("direct_job"), 17)
        return answer, footer

    def test_local_play_closes_recall_before_start_then_retries_on_local_stop(self):
        c = self.rig()
        answer, footer = self.hold_recall_footer(c)
        start = len(c.hub_log)
        c.fm1_tap("PLAY"); c.pump(100)
        sent = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
        self.assertIn(FILES + [65, 247], sent)
        self.assertIn([0xfa], sent)
        self.assertLess(sent.index(FILES + [65, 247]), sent.index([0xfa]))
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
        self.assertEqual(c.fm1_value("hub_part_notes"), 0)
        for packet in footer:
            c._hub_in(packet)
        c.pump(300)
        self.assertEqual(c.fm1_value("hub_part_notes"), 0)
        self.assertFalse(c.card.session)
        c.card.answer = answer
        c.fm1_tap("PLAY"); c.pump(2000)  # no Rhythm Stop echoed
        self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.fm1_value("hub_part_pitch"), 60)
        self.assertEqual(c.card.reads.count((5, 7, 2)), 2)
        self.assertEqual(c.card.writes, [])

    def test_local_play_cannot_start_through_pending_recall_close(self):
        c = self.rig()
        answer, _footer = self.hold_recall_footer(c)
        c.fm1_cmd("usbh room 0", lambda t: t.startswith(("ok", "fail")))
        start = len(c.hub_log)
        c.fm1_tap("PLAY"); c.pump(100)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.fm1_value("hub_part_notes"), 0)
        self.assertFalse(any(m == [0xfa] for _, way, m in c.hub_log[start:] if way == "F->R"))
        c.card.answer = answer
        c.fm1_cmd("usbh room -1", lambda t: t.startswith(("ok", "fail")))
        c.pump(1500)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertFalse(any(m == [0xfa] for _, way, m in c.hub_log[start:] if way == "F->R"),
                         "a refused Play must not start automatically")
        c.fm1_tap("PLAY"); c.pump(100)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
        c.fm1_tap("PLAY"); c.pump(100)
        self.assertEqual(c.card.writes, [])

    def test_start_mid_read_abandons_partial_part_and_fresh_recall_after_stop(self):
        c = self.rig()
        answer = c.card.answer
        footer = []
        def delay_footer(msg):
            replies = answer(msg)
            if len(msg) >= 20 and msg[7] == 1 and msg[19] == 2 and msg[18] == 2:
                footer.extend(r for r in replies or [] if r[:8] == FILES + [3])
                return [r for r in replies or [] if r[:8] != FILES + [3]]
            return replies
        c.card.answer = delay_footer
        self.track(c)
        for _ in range(25):
            c.pump(80)
            if footer:
                break
        self.assertTrue(footer, c.hub_log_text(20))
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_file"), 3)
        staged = c.fm1_value("hub_part_notes")
        c.rhythm_tap(9); c.rhythm_pad(4); c.pump(80); c.rhythm_pad(4, 0); c.pump(200)
        self.assertEqual(c.fm1_value("hub_part_notes"), staged, "cannot edit unverified records")
        c.to_bridge("rhythm", [0xfa]); self.clocks(c, 8)
        self.assertFalse(c.card.session)
        self.assertEqual(c.fm1_value("hub_part_notes"), 0)
        self.assertEqual(c.fm1_value("hub_part_plays"), 0)
        for packet in footer:
            c._hub_in(packet)
        self.clocks(c, 5)
        self.assertEqual(c.fm1_value("hub_part_notes"), 0)
        c.card.answer = answer
        c.to_bridge("rhythm", [0xfc]); self.clocks(c, 36)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.fm1_value("hub_part_pitch"), 60)
        self.assertEqual(c.card.reads.count((5, 7, 2)), 2)
        self.assertEqual(c.card.writes, [])


if __name__ == "__main__":
    unittest.main()
