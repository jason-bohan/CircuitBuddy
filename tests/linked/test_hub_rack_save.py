"""The hub rack (engines and patches on Tracks 2-8) saves with the project's parts file."""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import CARD

RACK = 88          # 8 entries of 11 bytes (firmware/hub-parts-file.h)
ENTRY = 11


class HubRackSave(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def chain(self, samples=None):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        c.card.samples.update(samples or {})
        c.pump(1500)
        c.to_bridge("rhythm", [0xcf, 5])
        c.pump(100)
        return c

    @staticmethod
    def pick(c, number, steps):
        """Sample, then a number 3-8 tapped: Choose engine steps from WTS; SEL picks."""
        c.rhythm_tap(8)
        c.rhythm_tap(number - 1)
        c.fm1_turn("SELECT", steps)
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(300)

    def rack(self, c):
        return [c.fm1_value(f"hub_rack_{i}") for i in range(RACK)]

    def test_rack_comes_back_with_the_project(self):
        c = self.chain()
        self.pick(c, 3, 2)                       # Track 3: Bass
        self.assertEqual(c.fm1_value("track_kind3"), 4)
        before = self.rack(c)
        c.fm1_turn("K1", 9)                      # a Bass edit
        c.pump(200)
        self.pick(c, 4, 4)                       # Track 4: FM
        self.assertEqual(c.fm1_value("track_kind4"), 6)
        c.fm1_turn("K1", 3)                      # an FM edit
        c.pump(200)
        saved = self.rack(c)
        self.assertEqual(saved[2 * ENTRY], 4)
        self.assertEqual(saved[3 * ENTRY], 6)
        self.assertEqual(saved[ENTRY], 2, "Track 2 plays WTS")
        self.assertNotEqual(saved[2 * ENTRY:3 * ENTRY], before[2 * ENTRY:3 * ENTRY], "the Bass edit is in the rack")
        self.assertNotEqual(saved[3 * ENTRY + 1:3 * ENTRY + 5], [1, 64, 0, 48], "the FM edit is in the rack")
        c.fm1_tap("SAVE")
        c.pump(3000)
        self.assertEqual(c.card.written, [(2, "02_CB Parts 06-0001.wav", True)])

        again = self.chain(c.card.samples)
        self.assertEqual(again.fm1_value("track_kind3"), 0, "nothing loads before a slot is in front")
        again.rhythm_tap(8)
        again.rhythm_tap(2)                      # Track 3 in front: the parts file loads
        again.pump(3000)
        self.assertIn((5, 7, 2), again.card.reads)
        self.assertEqual(again.fm1_value("track_kind3"), 4)
        self.assertEqual(again.fm1_value("track_kind4"), 6)
        self.assertEqual(self.rack(again), saved)

    def test_rhythm_save_button_persists_rack_and_cold_recalls(self):
        c = self.chain()
        self.pick(c, 4, 4)
        c.pump(1500)
        c.fm1_turn("K1", 7); c.pump(100)
        expected = self.rack(c)
        self.assertEqual(expected[3*ENTRY], 6)
        c.rhythm_tap(9); c.pump(250)
        c.rhythm_pad(24); c.pump(60); c.rhythm_pad(24, 0); c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.card.writes, [])
        start = len(c.hub_log)
        c.rhythm_tap(25); c.pump(4000)  # actual shipped module Save / exit
        self.assertEqual([m for _, way, m in c.hub_log[start:]
                          if way == "R->F" and m == [0xaf, 75, 1]], [[0xaf, 75, 1]])
        self.assertFalse(c.rhythm.running)
        self.assertEqual(c.card.written, [(2, "02_CB Parts 06-0001.wav", True)])
        again = self.chain(c.card.samples)
        again.rhythm_tap(8); again.rhythm_tap(3); again.pump(4000)
        self.assertEqual(self.rack(again), expected)
        again.rhythm_tap(9); again.pump(250)
        self.assertEqual(again.fm1_value("hub_part_notes"), 1)
        self.assertEqual(again.card.writes, [])

    def test_rhythm_projects_exit_is_not_a_save(self):
        c = self.chain()
        self.pick(c, 4, 4); c.pump(1500)
        start = len(c.hub_log)
        c.rhythm_tap(26); c.pump(4000)  # Projects returns to native panel
        self.assertFalse(c.rhythm.running)
        self.assertNotIn([0xaf, 75, 1], [m for _, way, m in c.hub_log[start:] if way == "R->F"])
        self.assertEqual(c.card.writes, [])

    def test_rhythm_save_works_with_another_fm1_view_and_duplicate_inflight(self):
        c = self.chain()
        self.pick(c, 4, 4); c.pump(1500)
        c.fm1_turn("K1", 8); c.pump(100)
        expected = self.rack(c)
        c.fm1_tap("EDIT"); c.pump(1800)
        self.assertEqual(c.fm1_value("cb_page"), 2)
        answer = c.card.answer
        held = []

        def delay_directory(msg):
            replies = answer(msg)
            if msg[7:9] == [0x0b, 5] and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay_directory
        c.rhythm_tap(25); c.pump(400)
        self.assertTrue(held, c.hub_log_text())
        c._hub_in([0xaf, 75, 1]); c.pump(100)
        c.card.answer = answer
        for reply in held:
            c._hub_in(reply)
        c.pump(4000)
        self.assertEqual(c.card.written, [(2, "02_CB Parts 06-0001.wav", True)])
        again = self.chain(c.card.samples)
        again.rhythm_tap(8); again.rhythm_tap(3); again.pump(4000)
        self.assertEqual(self.rack(again), expected)

    def test_rhythm_save_during_running_or_unknown_clock_refuses_without_replay(self):
        for evidence in ([0xfa], [0xf8]):
            with self.subTest(evidence=evidence):
                c = self.chain()
                self.pick(c, 4, 4); c.pump(1500)
                c._hub_in(evidence); c.pump(100)
                c.rhythm_tap(25); c.pump(1000)
                self.assertFalse(c.rhythm.running)
                self.assertEqual(c.card.writes, [])
                c._hub_in([0xfc]); c.pump(3000)
                self.assertEqual(c.card.writes, [], "Stop must not replay a refused Save")

    def test_rhythm_save_during_queued_project_or_unresolved_recall_refuses(self):
        for resolve in (False, True):
            with self.subTest(queued=resolve):
                c = self.chain()
                self.pick(c, 4, 4); c.pump(1500)
                if resolve:
                    c._hub_in([0xcf, 70]); c.pump(100)
                else:
                    # A newly applied project has not yet recalled its rack.
                    c._hub_in([0xcf, 6])
                c.rhythm_tap(25); c.pump(2000)
                self.assertEqual(c.card.writes, [])
                c._hub_in([0xcf, 6]); c.pump(3000)
                self.assertEqual(c.card.writes, [])

    def test_rhythm_save_after_project_change_during_listing_does_not_target_b(self):
        c = self.chain()
        self.pick(c, 4, 4); c.pump(1500)
        answer = c.card.answer
        held = []

        def delay_directory(msg):
            replies = answer(msg)
            if msg[7:9] == [0x0b, 5] and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay_directory
        c.rhythm_tap(25); c.pump(400)
        self.assertTrue(held, c.hub_log_text())
        c._hub_in([0xcf, 6]); c.pump(100)
        c.card.answer = answer
        for reply in held:
            c._hub_in(reply)
        c.pump(4000)
        self.assertEqual(c.card.writes, [])

    def test_rhythm_save_refuses_during_assigned_resample_capture(self):
        c = self.chain()
        self.pick(c, 3, 1); c.pump(1500)  # assigned Resample
        self.assertEqual(c.fm1_value("track_kind3"), 3)
        c.fm1_tap("ENV"); c.pump(70)
        c.fm1_key(0, 96); c.pump(150)
        c.rhythm_tap(25); c.pump(600)
        self.assertEqual(c.card.writes, [])
        c.fm1_key(0, 0); c.fm1_tap("ENV"); c.pump(3000)
        self.assertGreater(c.fm1_value("take_frames"), 100)
        self.assertEqual(c.card.writes, [], "finishing capture cannot replay refused SAVE")

    def test_parts_save_captures_rack_at_request_not_later_edit(self):
        c = self.chain()
        self.pick(c, 4, 4); c.pump(1500)
        c.fm1_turn("K1", 2); c.pump(100)
        expected = self.rack(c)
        pages = c.fm1_value("track_pages_used")
        answer = c.card.answer
        held = []

        def delay_directory(msg):
            replies = answer(msg)
            if msg[7:9] == [0x0b, 5] and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay_directory
        c.fm1_tap("SAVE"); c.pump(400)
        self.assertTrue(held, c.hub_log_text())
        self.assertEqual(c.fm1_value("track_pages_used"), pages+2)
        c.fm1_turn("K1", 4); c.pump(100)
        edited = self.rack(c)
        self.assertNotEqual(edited, expected, "the live patch is still editable")
        c.card.answer = answer
        for reply in held:
            c._hub_in(reply)
        c.pump(4000)
        self.assertEqual(len(c.card.written), 1)
        slot, _, verified = c.card.written[0]
        self.assertTrue(verified)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        data = c.card.samples[slot][1]
        size = struct.unpack_from("<I", data, 40)[0]
        self.assertEqual(list(data[44+size-RACK:44+size]), expected)
        self.assertEqual(self.rack(c), edited, "SAVE must not undo the later live edit")
        again = self.chain(c.card.samples)
        again.rhythm_tap(8); again.rhythm_tap(3); again.pump(4000)
        self.assertEqual(self.rack(again), expected)

    def test_parts_save_snapshot_survives_backup_verification_and_fallback(self):
        c = self.chain()
        self.pick(c, 4, 4); c.pump(1500)
        for turn in (2, 3):
            c.fm1_turn("K1", turn); c.pump(100)
            c.fm1_tap("SAVE"); c.pump(4000)
        self.assertEqual(len(c.card.written), 2)
        older = c.card.samples[2]
        c.card.bad_crc.add((5, 7, 3))
        c.fm1_turn("K1", 4); c.pump(100)
        expected = self.rack(c)
        pages = c.fm1_value("track_pages_used")
        answer = c.card.answer
        held = []

        def delay_verify(msg):
            replies = answer(msg)
            if len(msg) >= 20 and msg[7] == 1 and msg[19] == 2 and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay_verify
        c.rhythm_tap(25); c.pump(900)
        self.assertTrue(held, c.hub_log_text())
        self.assertEqual(c.fm1_value("track_pages_used"), pages+2)
        c.fm1_turn("K1", 4); c.pump(100)
        edited = self.rack(c)
        self.assertNotEqual(edited, expected)
        c.card.answer = answer
        for reply in held:
            c._hub_in(reply)
        c.pump(5000)
        self.assertEqual(c.card.written[-1], (3, "03_CB Parts 06-0003.wav", True))
        self.assertEqual(c.card.samples[2], older)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        data = c.card.samples[3][1]
        size = struct.unpack_from("<I", data, 40)[0]
        self.assertEqual(list(data[44+size-RACK:44+size]), expected)
        self.assertEqual(self.rack(c), edited)
        c.card.bad_crc.add((5, 7, 2))
        writes = len(c.card.writes)
        c.fm1_tap("SAVE"); c.pump(4000)
        self.assertEqual(len(c.card.writes), writes)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)

    def test_parts_save_snapshot_survives_partial_stream_and_releases_on_timeout(self):
        for timeout in (False, True):
            with self.subTest(timeout=timeout):
                c = self.chain()
                self.pick(c, 4, 4); c.pump(1500)
                expected = self.rack(c)
                pages = c.fm1_value("track_pages_used")
                answer = c.card.answer
                stalled = []

                def stall_header(msg, c=c, answer=answer, stalled=stalled):
                    replies = answer(msg)
                    if not stalled and len(msg)>=20 and msg[7]==1 and msg[19]==1:
                        stalled.append(True)
                        c.fm1_cmd("usbh room 24", lambda t: t.startswith(("ok", "fail")))
                    return replies

                c.card.answer = stall_header
                c.fm1_tap("SAVE"); c.pump(700)
                self.assertTrue(stalled)
                self.assertTrue(c._hub_sysex, "a partial write packet is outstanding")
                self.assertEqual(c.fm1_value("track_pages_used"), pages+2)
                c.fm1_turn("K1", 5); c.fm1_turn("K2", 7); c.pump(100)
                edited = self.rack(c)
                self.assertNotEqual(edited, expected)
                if timeout:
                    c.pump(4500)
                    self.assertEqual(c.fm1_value("direct_job"), 0)
                    self.assertEqual(c.fm1_value("track_pages_used"), pages)
                    self.assertEqual(c.card.written, [])
                    c._hub_sysex = []
                c.fm1_cmd("usbh room -1", lambda t: t.startswith(("ok", "fail")))
                c.pump(3500)
                if timeout:
                    self.assertEqual(c.card.written, [])
                    c.fm1_tap("SAVE"); c.pump(3500)
                    expected = edited
                self.assertEqual(len(c.card.written), 1)
                slot, _, verified = c.card.written[0]
                self.assertTrue(verified)
                data = c.card.samples[slot][1]
                size=struct.unpack_from("<I", data, 40)[0]
                self.assertEqual(list(data[44+size-RACK:44+size]), expected)
                self.assertEqual(c.fm1_value("track_pages_used"), pages)

    def test_parts_save_snapshot_released_when_save_refused_or_unplugged(self):
        for unplug in (False, True):
            with self.subTest(unplug=unplug):
                c = self.chain()
                self.pick(c, 4, 4); c.pump(1500)
                pages = c.fm1_value("track_pages_used")
                answer = c.card.answer
                held = []

                def delay_directory(msg, answer=answer, held=held):
                    replies = answer(msg)
                    if msg[7:9] == [0x0b, 5] and not held:
                        held.extend(replies)
                        return []
                    return replies

                c.card.answer = delay_directory
                c.fm1_tap("SAVE"); c.pump(400)
                self.assertTrue(held)
                self.assertEqual(c.fm1_value("track_pages_used"), pages+2)
                if unplug:
                    c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
                    c.pump(300)
                else:
                    c._hub_in([0xfa]); c.pump(100)
                    c._hub_in([0xfc]); c.pump(300)
                self.assertEqual(c.fm1_value("track_pages_used"), pages)
                self.assertEqual(c.card.writes, [])

    def test_parts_save_refuses_armed_recording_without_replay(self):
        c = self.chain()
        self.pick(c, 4, 4); c.pump(1500)
        c.fm1_tap("REC"); c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_rec"), 1)
        c.fm1_tap("SAVE"); c.pump(1200)
        self.assertEqual(c.card.writes, [])
        c.fm1_tap("REC"); c.pump(2000)
        self.assertEqual(c.card.writes, [])

    def test_loaded_rack_replaces_engines_picked_before_it(self):
        c = self.chain()
        self.pick(c, 5, 3)                       # Track 5: Chord
        c.fm1_tap("SAVE")
        c.pump(3000)
        self.assertEqual(c.card.written, [(2, "02_CB Parts 06-0001.wav", True)],
                         "an explicit SAVE just after the load quiet window must not be lost")
        again = self.chain(c.card.samples)
        self.pick(again, 6, 5)                   # Track 6: Organ, before the file loads
        again.pump(3000)
        self.assertEqual(again.fm1_value("track_kind5"), 5)
        self.assertEqual(again.fm1_value("track_kind6"), 0, "the project's rack has no Track 6")
        self.assertEqual(again.card.writes, [])

    def queue_save_in_reply_drain(self):
        c = self.chain()
        held = []
        answer = c.card.answer

        def delay_directory(msg):
            replies = answer(msg)
            if (msg[7:9] == [0x0b, 5] and c.fm1_value("hub_parts_listing")
                    and not held):
                # Hold just the real parts-DIR replies until the player has
                # picked the engine. Deliver them to enter the quiet window
                # at a known frame, rather than rely on UI or transport timing.
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay_directory
        self.pick(c, 5, 3)
        self.assertTrue(held, "the actual parts lookup was intercepted")
        self.assertEqual(c.fm1_value("track_kind5"), 5)
        c.card.answer = answer
        for reply in held:
            c.to_bridge("rhythm", reply)
        c.pump(10)
        c.fm1_buttons("SAVE")
        c.pump(10)
        self.assertEqual(c.fm1_value("hub_save_waiting"), 1, "the SAVE waits in the reply-drain window")
        return c

    def test_save_during_reply_drain_then_project_change_never_targets_b(self):
        c = self.queue_save_in_reply_drain()
        c.to_bridge("rhythm", [0xcf, 6])
        c.fm1_buttons()
        c.pump(3000)
        self.assertEqual(c.card.writes, [], "queued A SAVE must not resume in B")

    def test_save_during_reply_drain_then_navigation_finishes_a(self):
        c = self.queue_save_in_reply_drain()
        c.fm1_buttons()
        c.rhythm_tap(8)
        c.rhythm_tap(3)
        c.pump(4000)
        self.assertEqual(c.card.written, [(2, "02_CB Parts 06-0001.wav", True)])


if __name__ == "__main__":
    unittest.main()
