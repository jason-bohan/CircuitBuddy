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

    def pack_boundary_rig(self):
        c = Chain(self.host, {}, card=CARD, hub=True, track8_module="samples")
        self.addCleanup(c.close)
        c.pump(1500)
        c._hub_in([0xCF, 5])
        c.pump(100)
        self.track(c)
        c.pump(100)
        self.assertEqual(c.fm1_value("track_kind3"), 4)
        c.rhythm_tap(9)
        c.pump(100)
        c.rhythm_pad(24)
        c.pump(60)
        c.rhythm_pad(24, 0)
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(30)
        self.assertEqual(c.fm1_value("hub_part_plays"), 1)
        return c

    def pack_reply(self, c, pack):
        c.rhythm.pack = c.card.pack = pack
        reply, = c.rhythm.receive([0xF0, 0, 0x20, 0x29, 1, 0x63, 0x49, 0xF7])
        c._hub_in(reply)

    def test_pack_boundary_parks_old_bass_part_without_destroying_it(self):
        c = self.pack_boundary_rig()
        self.pack_reply(c, 8)
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(800)
        self.assertEqual(c.fm1_value("hub_part_plays"), 1, "old part must not sound in new pack")
        self.assertEqual(c.fm1_value("hub_part_notes"), 1, "retain unsaved edits while unknown")
        self.assertEqual(c.fm1_value("cb_page"), 12, "leave the stale roll for the picker")
        c.fm1_turn("SELECT", 5)
        c.pump(80)
        c.fm1_tap("SEL")
        c.pump(100)
        self.assertEqual(c.fm1_value("track_kind3"), 4, "do not overwrite held rack before confirmation")
        self.assertEqual(c.fm1_value("cb_page"), 12)
        # Old Note view inputs, recording and a new clock cannot mutate or play the parked part.
        c.rhythm_pad(25)
        c.pump(40)
        c.rhythm_pad(25, 0)
        c.pump(100)
        c._hub_in([0xAF, 109, 1])
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.fm1_value("hub_part_plays"), 1)
        self.assertEqual(c.fm1_value("hub_part_rec"), 4)  # HP_IDLE
        self.assertEqual(c.card.writes, [])
        # Actual applied announcement, even the same slot number, resets the old rack;
        # a fresh assignment and new note play normally in the newly confirmed project.
        c._hub_in([0xFC])
        c.pump(30)
        c._hub_in([0xCF, 5])
        c.pump(1200)
        self.assertEqual(c.fm1_value("hub_part_notes"), 0)
        self.assertEqual(c.fm1_value("track_kind3"), 0)
        self.track(c)
        c.pump(100)
        c.rhythm_tap(9)
        c.pump(100)
        c.rhythm_pad(24)
        c.pump(60)
        c.rhythm_pad(24, 0)
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(30)
        self.assertEqual(c.fm1_value("hub_part_plays"), 1)
        self.assertEqual(c.card.writes, [])

    def test_same_pack_settings_preserve_live_bass_part(self):
        c = self.pack_boundary_rig()
        self.pack_reply(c, 7)
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_plays"), 2)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.fm1_value("cb_page"), 10)

    def test_pack_boundary_parks_active_wts_record_without_committing_old_notes(self):
        c = Chain(self.host, {}, card=CARD, hub=True, track8_module="samples")
        self.addCleanup(c.close)
        c.pump(1500)
        c._hub_in([0xCF, 5])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap(1)
        c.pump(200)
        c.fm1_tap("REC")
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_rec"), 1)
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_rec"), 3)
        c.fm1_key(0, 96)
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.pack_reply(c, 8)
        c._hub_in([0xFC])
        c.pump(800)
        c.fm1_key(0, 0)
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_rec"), 4)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.rhythm.pattern_writes, [], "park must not commit Track 2's old WTS pass")
        self.assertEqual(c.card.writes, [])

    def test_reconnect_without_project_notice_keeps_old_parts_parked(self):
        for pack, parked_before_unplug in ((7, False), (8, False), (8, True)):
            with self.subTest(pack=pack, parked_before_unplug=parked_before_unplug):
                c = self.pack_boundary_rig()
                self.assertEqual(c.fm1_value("track3_bass_keys"), 1, "actual local Bass voice held")
                if parked_before_unplug:
                    self.pack_reply(c, pack)
                    c.pump(800)
                c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
                c.pump(150)
                self.assertEqual(c.fm1_value("direct_connected"), 0)
                self.assertEqual(c.fm1_value("track3_bass_keys"), 0, "release the local Bass voice on unplug")
                c.rhythm.pack = c.card.pack = pack
                c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
                c.pump(400)
                self.assertEqual(c.fm1_value("direct_connected"), 1)
                # No applied project notice on the new link.
                c._hub_in([0xFA])
                c._hub_in([0xF8])
                c.pump(100)
                self.assertEqual(c.fm1_value("hub_part_plays"), 1)
                self.assertEqual(c.fm1_value("hub_part_notes"), 1, "retain unsaved RAM")
                self.assertNotEqual(c.fm1_value("cb_page"), 10)
                self.assertEqual(c.card.writes, [])
                # Even a same-number applied PC after replug resets the old rack.
                c._hub_in([0xFC])
                c.pump(30)
                c._hub_in([0xCF, 5])
                c.pump(1000)
                self.assertEqual(c.fm1_value("hub_part_notes"), 0)
                self.assertEqual(c.fm1_value("track_kind3"), 0)
                self.track(c)
                c.pump(100)
                c.rhythm_tap(9)
                c.pump(100)
                c.rhythm_pad(24)
                c.pump(60)
                c.rhythm_pad(24, 0)
                c.pump(100)
                c._hub_in([0xFA])
                c._hub_in([0xF8])
                c.pump(30)
                self.assertEqual(c.fm1_value("hub_part_notes"), 1)
                self.assertEqual(c.fm1_value("hub_part_plays"), 1)
                self.assertEqual(c.card.writes, [])
                c.close()

    def test_first_hub_session_without_pc_can_still_edit_local_part(self):
        c = Chain(self.host, {}, card=CARD, hub=True, hub_project=False, track8_module="samples")
        self.addCleanup(c.close)
        c.pump(1500)
        self.track(c)
        c.pump(100)
        self.assertEqual(c.fm1_value("track_kind3"), 4)
        c.rhythm_tap(9)
        c.pump(100)
        c.rhythm_pad(24)
        c.pump(60)
        c.rhythm_pad(24, 0)
        c.pump(100)
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(30)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.fm1_value("hub_part_plays"), 1)
        self.assertEqual(c.card.writes, [])

    def test_queued_project_freezes_new_hits_but_releases_sounding_bass_at_gate(self):
        c = self.pack_boundary_rig()
        c.card.samples[2] = ("02_CB Parts 07-0001.wav",
                            part_file(1, 1).replace(bytes([0, 60, 96, 5]), bytes([0, 65, 96, 5])))
        self.assertEqual(c.fm1_value("hub_part_pitch"), 60)
        self.assertEqual(c.fm1_value("track3_bass_keys"), 1)
        reads = list(c.card.reads)
        c._hub_in([0xCF, 70])  # B requested, not applied
        c.pump(100)
        self.assertEqual(c.fm1_value("track3_bass_keys"), 1, "queued request must not cut the old note")
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        # Another requested target supersedes B, not proof either loaded.
        c._hub_in([0xCF, 71])
        for _ in range(96):
            c._hub_in([0xF8])
            c.pump(12)
        self.assertEqual(c.fm1_value("track3_bass_keys"), 0, "natural gate release")
        self.assertEqual(c.fm1_value("hub_part_plays"), 1, "do not replay old A in ambiguous project")
        c.rhythm_pad(25)
        c.pump(40)
        c.rhythm_pad(25, 0)
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1, "old roll edits stay frozen")
        c._hub_in([0xFC])
        c.pump(80)
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_plays"), 1, "Stop/Start is not an applied PC")
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertNotEqual(c.fm1_value("cb_page"), 10)
        self.assertEqual(c.card.reads, reads)
        self.assertEqual(c.card.writes, [])
        # Actual applied B differs from most recently queued C; read B only.
        c._hub_in([0xFC])
        c.pump(30)
        c._hub_in([0xCF, 6])
        c.pump(2000)
        self.assertIn((5, 7, 2), c.card.reads)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.fm1_value("hub_part_pitch"), 65)
        self.track(c)
        c.pump(100)
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(30)
        self.assertEqual(c.fm1_value("hub_part_plays"), 1)
        self.assertEqual(c.fm1_value("hub_part_pitch"), 65)
        self.assertEqual(c.card.writes, [])

    def test_queued_project_keeps_held_local_bass_key_but_refuses_new_key(self):
        c = Chain(self.host, {}, card=CARD, hub=True, track8_module="samples")
        self.addCleanup(c.close)
        c.pump(1500)
        c._hub_in([0xCF, 5])
        c.pump(100)
        self.track(c)
        c.pump(100)
        c.fm1_key(5, 96)
        c.pump(100)
        self.assertEqual(c.fm1_value("track3_bass_keys"), 1)
        c._hub_in([0xCF, 70])
        c.pump(100)
        self.assertEqual(c.fm1_value("track3_bass_keys"), 1)
        c.fm1_key(6, 96)
        c.pump(100)
        self.assertEqual(c.fm1_value("track3_bass_keys"), 1, "suppress new player attack")
        c.fm1_key(5, 0)
        c.fm1_key(6, 0)
        c.pump(100)
        self.assertEqual(c.fm1_value("track3_bass_keys"), 0)
        self.assertEqual(c.card.writes, [])

    def test_queued_project_does_not_commit_wts_when_old_record_pass_stops(self):
        c = Chain(self.host, {}, card=CARD, hub=True, track8_module="samples")
        self.addCleanup(c.close)
        c.pump(1500)
        c._hub_in([0xCF, 5])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap(1)
        c.pump(200)
        c.fm1_tap("REC")
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_rec"), 1)
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(100)
        c.fm1_key(0, 96)
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        c._hub_in([0xCF, 70])
        c.pump(40)
        c._hub_in([0xFC])
        c.pump(1500)
        c.fm1_key(0, 0)
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_rec"), 4)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.rhythm.restarts, 0, "must not start a native WTS commit")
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
