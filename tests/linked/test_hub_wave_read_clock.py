"""Ordinary waveform/Kit reads must leave the running Rhythm alone (#885)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, grid_kit_beacons
from rhythm_card import FILE
from test_kit_chain import CARD, title_hash

try:
    import unicorn
except ImportError:
    unicorn = None

PREFIX = [0xf0, *FILE]


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubWaveReadClock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def setUp(self):
        self.c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(self.c.close)
        self.c.pump(1000)
        self.event(0xcf, 5)

    def event(self, *msg):
        self.c.to_bridge("rhythm", list(msg))
        self.c.pump(20)

    def sessions(self, start, command=64):
        return sum(m == PREFIX + [command, 0xf7]
                   for _, way, m in self.c.hub_log[start:] if way == "F->R")

    def tap(self, row, kit=False):
        self.event(0xaf, 116 if kit else 119, row)

    def stop(self):
        # Idle F8 is normal even after an explicit Stop.
        self.event(0xfc)
        self.event(0xf8)
        self.c.pump(1600)

    def test_cold_wave_waits_for_explicit_stop_and_latest_row_wins(self):
        c = self.c
        self.event(0xf8)
        start = len(c.hub_log)
        c.pump(600)  # silence before the first request is not Stop either
        self.tap(1)
        c.pump(1000)  # silence is not evidence of Stop
        self.tap(2)
        c.pump(600)
        self.assertEqual(self.sessions(start), 0, c.hub_log_text(30))
        self.assertNotEqual(c.fm1_value("direct_view"), 1)
        self.stop()
        self.assertEqual(c.fm1_value("direct_view"), 1)
        self.assertEqual(c.fm1_value("direct_title"), title_hash("Snare.wav"))
        self.assertNotIn((5, 7, 0), c.card.reads)
        self.assertFalse(c.card.session)
        self.assertEqual(c.card.writes, [])

    def test_cold_kit_waits_then_names_appear(self):
        c = self.c
        self.event(0xfa)
        start = len(c.hub_log)
        self.tap(1, kit=True)
        c.pump(1200)
        self.assertEqual(self.sessions(start), 0, c.hub_log_text(30))
        self.assertEqual(c.fm1_value("dock_kit_ready"), 0)
        self.stop()
        self.assertEqual(c.fm1_value("dock_kit_ready"), 1)
        self.assertEqual(c.fm1_value("dock_kit_name0"), title_hash("Kick.wav"))
        self.assertEqual(c.card.writes, [])

    def test_warm_wave_is_unchecked_until_stop(self):
        c = self.c
        self.tap(2)
        c.pump(1500)
        self.assertEqual(c.fm1_value("direct_cached"), 0)
        self.assertEqual(c.fm1_value("direct_title"), title_hash("Snare.wav"))
        self.event(0xf8)
        start = len(c.hub_log)
        self.tap(2)
        c.pump(1000)
        self.assertEqual(self.sessions(start), 0, c.hub_log_text(30))
        self.assertEqual(c.fm1_value("direct_cached"), 2)
        c.fm1_tap("SEL")
        c.fm1_turn("K1", 3)
        c.fm1_turn("K2", 3)
        c.pump(50)
        self.assertEqual(c.fm1_value("direct_cached"), 2)
        edits = [m for _, way, m in c.hub_log[start:] if way == "F->R" and
                 len(m) == 3 and m[0] & 0xf0 == 0xb0 and m[1] in (8, 22, 23)]
        self.assertEqual(edits, [], "unchecked peaks must not permit trim or assignment")
        self.stop()
        self.assertEqual(c.fm1_value("direct_cached"), 0)
        self.assertEqual(c.fm1_value("direct_title"), title_hash("Snare.wav"))
        self.assertEqual(c.card.writes, [])

    def test_start_retires_inflight_wave_before_late_footer(self):
        c = self.c
        answer = c.card.answer
        held = []

        def pause(msg):
            replies = answer(msg)
            if msg[:8] == PREFIX + [1] and msg[16:19] == [5, 7, 1]:
                held.extend(m for m in replies if m[:8] == PREFIX + [3])
                c.card.answer = answer
                return [m for m in replies if m[:8] != PREFIX + [3]]
            return replies

        c.card.answer = pause
        self.tap(2)
        c.pump(300)
        self.assertTrue(held, c.hub_log_text(30))
        self.assertTrue(c.card.session)
        start = len(c.hub_log)
        self.event(0xfa)
        c.pump(80)
        self.assertFalse(c.card.session)
        self.assertEqual(self.sessions(start, 65), 1)
        c._hub_in(held[0])
        c.pump(300)
        self.assertNotEqual(c.fm1_value("direct_view"), 1)
        self.assertEqual(self.sessions(start), 0)
        self.stop()
        self.assertEqual(c.fm1_value("direct_title"), title_hash("Snare.wav"))
        self.assertEqual(c.fm1_value("direct_view"), 1)
        self.assertEqual(c.card.writes, [])

    def test_actual_kit_playing_edge_retires_wave_or_kit_reply(self):
        for i,stage in enumerate(("wave","kit")):
            with self.subTest(stage=stage):
                if i:self.setUp()
                c=self.c;answer=c.card.answer;held=[]
                def pause(msg,answer=answer,held=held,stage=stage,c=c):
                    replies=answer(msg)
                    if stage=="wave" and msg[:8]==PREFIX+[1] and msg[16:19]==[5,7,1]:
                        held.extend(m for m in replies if m[:8]==PREFIX+[3])
                        c.card.answer=answer
                        return [m for m in replies if m[:8]!=PREFIX+[3]]
                    if stage=="kit" and msg[:10]==PREFIX+[11,5,7]:
                        held.append(replies[-1])
                        c.card.answer=answer
                        return replies[:-1]
                    return replies
                c.card.answer=pause
                self.tap(2 if stage=="wave" else 1,kit=stage=="kit")
                c.pump(300)
                self.assertTrue(held,c.hub_log_text(30))
                self.assertTrue(c.card.session)
                c.card.answer=answer
                start=len(c.hub_log)
                for msg in grid_kit_beacons()+held:c._hub_in(msg)
                c.pump(100)
                if stage=="wave":
                    self.assertNotEqual(c.fm1_value("direct_view"),1)
                else:
                    self.assertEqual(c.fm1_value("dock_kit_ready"),0)
                self.assertFalse(c.card.session)
                c.pump(1800)
                if stage=="wave":
                    self.assertEqual(c.fm1_value("direct_view"),1)
                    self.assertEqual(c.fm1_value("direct_title"),title_hash("Snare.wav"))
                    self.assertEqual(c.card.reads.count((5,7,1)),2)
                else:
                    self.assertEqual(c.fm1_value("dock_kit_ready"),1)
                    self.assertEqual(c.fm1_value("dock_kit_name0"),title_hash("Kick.wav"))
                    self.assertTrue(any(m[:10]==PREFIX+[11,5,7] for _,way,m in c.hub_log[start:] if way=="F->R"))
                self.assertEqual(c.card.writes,[])
                c.close()

    def test_actual_grid_gesture_does_not_open_sd_during_clock(self):
        c = self.c
        self.event(0xf8)
        start = len(c.hub_log)
        c.rhythm_tap(8)  # Sample
        c.rhythm_tap(0)  # kit
        c.rhythm_pad(8); c.pump(60); c.rhythm_pad(8, 0); c.pump(200)
        self.assertTrue(any(m[:2] == [0xaf, 119] and m[2] == 2
                            for _, way, m in c.hub_log[start:] if way == "R->F"),
                        c.hub_log_text(20))
        self.assertEqual(self.sessions(start), 0)
        self.stop()
        self.assertEqual(c.fm1_value("direct_view"), 1)
        self.assertEqual(c.fm1_value("direct_title"), title_hash("Snare.wav"))

    def test_clock_retires_inflight_kit_list_before_last_name(self):
        c = self.c
        answer = c.card.answer
        held = []

        def pause(msg):
            replies = answer(msg)
            if msg[:10] == PREFIX + [11, 5, 7]:
                held.append(replies[-1])
                c.card.answer = answer
                return replies[:-1]
            return replies

        c.card.answer = pause
        self.tap(1, kit=True)
        c.pump(300)
        self.assertTrue(held, c.hub_log_text(30))
        self.assertTrue(c.card.session)
        start = len(c.hub_log)
        # Feed both messages in one USB drain: the last name must not publish.
        c.to_bridge("rhythm", [0xf8])
        c._hub_in(held[0])
        c.pump(300)
        self.assertFalse(c.card.session)
        self.assertEqual(self.sessions(start, 65), 1)
        self.assertEqual(c.fm1_value("dock_kit_ready"), 0)
        self.stop()
        self.assertEqual(c.fm1_value("dock_kit_ready"), 1)
        self.assertEqual(c.fm1_value("dock_kit_name0"), title_hash("Kick.wav"))

    def test_pack_change_on_stop_does_not_read_old_project(self):
        c = self.c
        self.tap(2); c.pump(1500)
        self.event(0xf8)
        self.tap(2)
        self.assertEqual(c.fm1_value("direct_cached"), 2)
        c.rhythm.pack = 8  # pack changes without an announcement until settings
        start = len(c.hub_log)
        self.stop()
        self.assertEqual(self.sessions(start), 0)
        self.assertNotEqual(c.fm1_value("direct_view"), 1)
        self.assertEqual(c.fm1_value("have_map"), 0)

    def test_reconnect_cancels_deferred_wave_and_forgets_old_stop(self):
        c = self.c
        self.event(0xfc)
        self.event(0xfa)
        self.tap(2)
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.pump(100)
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.pump(400)
        start = len(c.hub_log)
        self.stop()
        self.assertEqual(self.sessions(start), 0)
        self.assertNotEqual(c.fm1_value("direct_view"), 1)

    def test_fm1_play_closes_read_before_sending_start(self):
        c = self.c
        answer = c.card.answer
        held = []

        def pause(msg):
            replies = answer(msg)
            if msg[:8] == PREFIX + [1] and msg[16:19] == [5, 7, 1]:
                held.extend(m for m in replies if m[:8] == PREFIX + [3])
                c.card.answer = answer
                return [m for m in replies if m[:8] != PREFIX + [3]]
            return replies

        c.card.answer = pause
        self.tap(2); c.pump(300)
        self.assertTrue(held)
        self.assertTrue(c.card.session)
        start = len(c.hub_log)
        c.fm1_tap("PLAY"); c.pump(200)
        sent = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
        self.assertIn(PREFIX + [65, 0xf7], sent)
        self.assertIn([0xfa], sent)
        self.assertLess(sent.index(PREFIX + [65, 0xf7]), sent.index([0xfa]))
        c._hub_in(held[0]); c.pump(300)
        self.assertNotEqual(c.fm1_value("direct_view"), 1)
        c.fm1_tap("PLAY"); c.pump(1600)
        self.assertEqual(c.fm1_value("direct_title"), title_hash("Snare.wav"))

    def test_fm1_led_clock_echo_does_not_require_an_extra_rhythm_stop(self):
        c = self.c
        c.fm1_tap("PLAY"); c.pump(200)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
        self.event(0xf8)  # echo from the Rhythm, not an independent clock
        start = len(c.hub_log)
        self.tap(2); c.pump(200)
        self.assertEqual(self.sessions(start), 0)
        c.fm1_tap("PLAY"); c.pump(1600)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
        self.assertEqual(c.fm1_value("direct_view"), 1)
        self.assertEqual(c.fm1_value("direct_title"), title_hash("Snare.wav"))

    def test_kit_playing_bit_overrides_previous_stop(self):
        c = self.c
        self.event(0xfc)
        self.event(0xaf, 112, 8)
        start = len(c.hub_log)
        self.tap(1, kit=True)
        c.pump(600)
        self.assertEqual(self.sessions(start), 0)
        self.event(0xaf, 112, 0)
        self.stop()
        self.assertEqual(c.fm1_value("dock_kit_ready"), 1)

    def test_navigation_and_project_change_cancel_deferred_requests(self):
        c = self.c
        self.event(0xf8)
        self.tap(2)
        c.fm1_tap("HOME")
        c.pump(50)
        start = len(c.hub_log)
        self.stop()
        self.assertEqual(self.sessions(start), 0)
        self.event(0xfa)
        self.tap(2)
        c.fm1_tap("SEQ"); c.pump(50)
        start = len(c.hub_log)
        self.stop()
        self.assertEqual(self.sessions(start), 0)
        self.event(0xfa)
        self.tap(1, kit=True)
        self.event(0xcf, 6)
        start = len(c.hub_log)
        self.stop()
        self.assertEqual(self.sessions(start), 0)
        self.assertEqual(c.fm1_value("dock_kit_ready"), 0)
        self.assertEqual(c.card.writes, [])


if __name__ == "__main__":
    unittest.main()
