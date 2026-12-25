"""Standalone parts SAVE must keep the project confirmed at the gesture (#717)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, grid_kit_beacons
from hub_walkthrough import CARD
from test_hub_track8_ownership import text_hash

try:
    import unicorn
except ImportError:
    unicorn = None


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class PartsSaveTarget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def rig(self):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        c.pump(1500)
        c.to_bridge("rhythm", [0xCF, 5])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap(2)
        c.fm1_turn("SELECT", 2)
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(600)
        c.rhythm_tap(9)
        for pad in (0, 4):
            c.rhythm_pad(pad)
            c.pump(80)
            c.rhythm_pad(pad, 0)
        c.pump(300)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        self.assertEqual(c.card.writes, [])
        return c

    def test_final_settings_gates_saved_status(self):
        for fault in ("none", "clock", "timeout"):
            with self.subTest(fault=fault):
                c = self.rig()
                answer = c.card.answer
                held = []
                read = []

                def hold(msg, answer=answer, c=c, read=read, held=held):
                    replies = answer(msg)
                    if c.card.written and len(msg) >= 20 and msg[7] == 1 and msg[19] == 2:
                        read.append(True)
                    if read and msg == [240, 0, 32, 41, 1, 99, 73, 247]:
                        held.extend(c.rhythm.receive(msg) if replies is None else replies)
                        return []
                    return replies

                c.card.answer = hold
                c.fm1_tap("SAVE")
                for _ in range(700):
                    c.pump(10)
                    if held:
                        break
                self.assertTrue(held, c.hub_log_text(20))
                self.assertNotEqual(c.fm1_value("cb_band_hash"), text_hash("Parts saved to Rhythm"))
                self.assertEqual(len(c.card.written), 1)
                if fault == "clock":
                    c._hub_in([0xfa]); c._hub_in([0xfc]); c.pump(50)
                elif fault == "timeout":
                    c.pump(4500)
                for reply in held:
                    c._hub_in(reply)
                c.pump(100)
                self.assertEqual(c.fm1_value("direct_job"), 0)
                expected = "Parts saved to Rhythm" if fault == "none" else "Parts SAVE not verified"
                self.assertEqual(c.fm1_value("cb_band_hash"), text_hash(expected))
                self.assertEqual(len(c.card.written), 1)
                self.assertFalse(c.card.session)
                c.close()

    def test_silent_pack_switch_during_saved_readback(self):
        c = self.rig()
        before = dict(c.card.samples)
        answer = c.card.answer
        switched = []

        def switch(msg):
            replies = answer(msg)
            if c.card.written and len(msg) >= 20 and msg[7] == 1 and msg[19] == 2:
                # Old addressed pack stays readable after the actual active pack changes.
                c.rhythm.pack = c.card.pack + 1
                switched.append(True)
            return replies

        c.card.answer = switch
        c.fm1_tap("SAVE")
        for _ in range(700):
            c.pump(10)
            if switched and c.fm1_value("direct_job") == 0:
                break
        self.assertTrue(switched)
        self.assertEqual(len(c.card.written), 1)
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("Parts SAVE not verified"))
        self.assertEqual({k: c.card.samples[k] for k in before}, before)
        self.assertFalse(c.card.session)

    def test_unknown_clock_refuses_save_then_explicit_stop_permits(self):
        c = self.rig()
        start = len(c.hub_log)
        c.to_bridge("rhythm", [0xf8]); c.pump(20)
        c.fm1_tap("SAVE"); c.pump(300)
        self.assertEqual(c.card.writes, [])
        self.assertFalse(any(m[:8] == [240,0,32,41,1,99,3,64] for _, way, m in c.hub_log[start:] if way == "F->R"))
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        c.to_bridge("rhythm", [0xfc]); c.to_bridge("rhythm", [0xf8]); c.pump(100)
        c.fm1_tap("SAVE"); c.pump(2500)
        self.assertEqual(len(c.card.written), 1)

    def test_external_clock_before_preflight_open_ack_sends_no_list(self):
        self.guard_preflight_open(1, ((0xfa, False, False), (0xfb, False, False),
                                      (0xf8, False, False), (0xf8, True, False),
                                      (0xfa, False, True)))

    def test_short_rhythm_pulse_retires_reference_scan_open(self):
        self.guard_preflight_open(2, ((0xfa, False, True),))

    def test_short_rhythm_pulse_retires_unopened_write(self):
        # Initial PCM list, native list/read/relist, final PCM list, write.
        self.guard_preflight_open(6, ((0xfa, False, True),))

    def test_short_rhythm_pulse_preserves_already_started_write(self):
        self.guard_started_write(False)

    def test_actual_kit_playing_edge_preserves_started_parts_write(self):
        self.guard_started_write(True)

    def guard_started_write(self, kit):
        c = self.rig()
        before = dict(c.card.samples)
        prefix = [240, 0, 32, 41, 1, 99, 3]
        answer = c.card.answer
        held = []

        def delay(msg):
            replies = answer(msg)
            if len(msg) >= 20 and msg[:8] == prefix + [1] and msg[19] == 1 and not held:
                held.extend(replies or [])
                return []
            return replies

        c.card.answer = delay
        c.fm1_tap("SAVE")
        for _ in range(50):
            c.pump(80)
            if held:
                break
        self.assertTrue(held, c.hub_log_text(30))
        self.assertTrue(c.card.session)
        c.card.answer = answer
        if kit:
            for msg in grid_kit_beacons():c._hub_in(msg)
        else:
            c._hub_in([0xfa])
            c._hub_in([0xfc])
        for packet in held:
            c._hub_in(packet)
        c.pump(6500)
        self.assertEqual(len(c.card.written), 1)
        self.assertTrue(c.card.written[0][2])
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertFalse(c.card.session)
        self.assertEqual({k: c.card.samples[k] for k in before}, before)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        self.assertRegex(c.card.written[0][1], r"^\d\d_CB Parts 06-0001\.wav$")
        c.close()

    def test_actual_kit_playing_edge_retires_parts_preflight(self):
        self.guard_preflight_open(1, (("kit", False, True),))

    def guard_preflight_open(self, nth, cases):
        prefix = [240, 0, 32, 41, 1, 99, 3]
        for status, stopped, pulse in cases:
            with self.subTest(status=status, stopped=stopped, pulse=pulse):
                c = self.rig()
                before = dict(c.card.samples)
                self.assertEqual(c.fm1_value("hub_part_notes"), 2)
                if stopped or status=="kit":
                    c._hub_in([0xfc]); c.pump(20)
                answer = c.card.answer
                held = []
                opens = 0

                def delay(msg, answer=answer, held=held):
                    nonlocal opens
                    replies = answer(msg)
                    if msg[:8] == prefix + [64]:
                        opens += 1
                        if opens == nth:
                            held.extend(replies or [])
                            return []
                    return replies

                c.card.answer = delay
                c.fm1_tap("SAVE")
                for _ in range(120):
                    c.pump(50)
                    if held:
                        break
                self.assertTrue(held, c.hub_log_text(30))
                self.assertTrue(c.card.session)
                self.assertEqual(c.fm1_value("direct_job"), {1:16, 2:30, 6:18}[nth])
                c.card.answer = answer
                start = len(c.hub_log)
                if status=="kit":
                    for msg in grid_kit_beacons():c._hub_in(msg)
                else:
                    c._hub_in([status])
                    if pulse:
                        c._hub_in([0xfc])  # same USB drain, before the retired OPEN ACK
                for packet in held:
                    c._hub_in(packet)
                c.pump(100)
                sent = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
                if stopped:
                    self.assertTrue(any(m[:8] == prefix + [11] for m in sent))
                    c.pump(6000)
                else:
                    self.assertFalse(any(m[:8] in (prefix + [11], prefix + [1]) for m in sent), sent)
                    self.assertEqual(sent.count(prefix + [65, 247]), 1)
                    self.assertFalse(c.card.session)
                    self.assertEqual(c.fm1_value("direct_job"), 0)
                    self.assertEqual(c.card.writes, [])
                    self.assertEqual(c.card.samples, before)
                    self.assertEqual(c.fm1_value("hub_part_notes"), 2)
                    c.pump(1000)
                    self.assertEqual(c.card.writes, [])
                    if not pulse:
                        c._hub_in([0xfc]); c.pump(50)
                    c._hub_in([0xf8]); c.pump(50)
                    c.fm1_tap("SAVE"); c.pump(4000)
                self.assertEqual(len(c.card.written), 1, c.hub_log_text())
                self.assertRegex(c.card.written[0][1], r"^\d\d_CB Parts 06-0001\.wav$")
                self.assertTrue(c.card.written[0][2])
                self.assertEqual(c.fm1_value("hub_part_notes"), 2)
                self.assertEqual({k: c.card.samples[k] for k in before}, before)
                c.close()

    def test_external_start_before_backup_open_ack_sends_no_read(self):
        self.guard_backup_open(False)

    def test_short_rhythm_pulse_retires_backup_open(self):
        self.guard_backup_open(True)

    def guard_backup_open(self, pulse):
        c = self.rig()
        prefix = [240, 0, 32, 41, 1, 99, 3]
        for _ in range(2):
            c.fm1_tap("SAVE"); c.pump(4000)
        self.assertEqual(len(c.card.written), 2)
        c.rhythm_pad(2); c.pump(80); c.rhythm_pad(2, 0); c.pump(200)
        answer = c.card.answer
        held = []
        opens = 0

        def delay(msg):
            nonlocal opens
            replies = answer(msg)
            if msg[:8] == prefix + [64]:
                opens += 1
                if opens == 2:
                    held.extend(replies or [])
                    return []
            return replies

        c.card.answer = delay
        c.fm1_tap("SAVE")
        for _ in range(25):
            c.pump(80)
            if held:
                break
        self.assertTrue(held, c.hub_log_text(30))
        self.assertEqual(c.fm1_value("direct_job"), 17)
        self.assertTrue(c.card.session)
        before = dict(c.card.samples)
        writes = len(c.card.writes)
        start = len(c.hub_log)
        c.card.answer = answer
        c._hub_in([0xfa])
        if pulse:
            c._hub_in([0xfc])
        for packet in held:
            c._hub_in(packet)
        c.pump(100)
        sent = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
        self.assertFalse(any(m[:8] == prefix + [1] for m in sent), sent)
        self.assertEqual(sent.count(prefix + [65, 247]), 1)
        self.assertFalse(c.card.session)
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.card.writes[writes:], [])
        self.assertEqual(c.card.samples, before)
        self.assertEqual(c.fm1_value("hub_part_notes"), 3)
        c.pump(1000)
        self.assertEqual(c.card.samples, before)
        if not pulse:
            c._hub_in([0xfc]); c.pump(50)
        c._hub_in([0xf8]); c.pump(50)
        c.fm1_tap("SAVE"); c.pump(4000)
        self.assertEqual(len(c.card.written), 3)
        self.assertRegex(c.card.written[-1][1], r"^\d\d_CB Parts 06-0003\.wav$")
        self.assertEqual(c.fm1_value("hub_part_notes"), 3)

    def test_clock_during_prewrite_list_refuses_without_retry(self):
        c = self.rig()
        answer = c.card.answer
        def clock_in_list(msg):
            replies = answer(msg)
            if msg[:8] == [240,0,32,41,1,99,3,11]:
                return [[0xf8], *(replies or [])]
            return replies
        c.card.answer = clock_in_list
        c.fm1_tap("SAVE"); c.pump(2500)
        self.assertEqual(c.card.writes, [])
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        self.assertFalse(c.card.session)

    def test_clock_before_write_header_retires_open_ack(self):
        c = self.rig()
        answer = c.card.answer
        opens = 0
        def before_header(msg):
            nonlocal opens
            replies = answer(msg)
            if msg[:8] == [240, 0, 32, 41, 1, 99, 3, 64]:
                opens += 1
                if opens == 2:
                    return [[0xf8], *(replies or [])]
            return replies
        c.card.answer = before_header
        c.fm1_tap("SAVE"); c.pump(2500)
        self.assertEqual(opens, 2)
        self.assertEqual(c.card.writes, [])
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        self.assertFalse(c.card.session)

    def test_clock_during_backup_verification_preserves_both_files(self):
        c = self.rig()
        for _ in range(2):
            c.fm1_tap("SAVE"); c.pump(3000)
        self.assertEqual(len(c.card.written), 2)
        before = dict(c.card.samples)
        writes = len(c.card.writes)
        c.rhythm_pad(2); c.pump(80); c.rhythm_pad(2, 0); c.pump(200)
        self.assertEqual(c.fm1_value("hub_part_notes"), 3)
        answer = c.card.answer
        seen = False
        def clock_at_backup(msg):
            nonlocal seen
            replies = answer(msg)
            if not seen and len(msg) >= 20 and msg[7] == 1 and msg[19] == 2:
                seen = True
                return [[0xf8], *(replies or [])]
            return replies
        c.card.answer = clock_at_backup
        c.fm1_tap("SAVE"); c.pump(2500)
        self.assertTrue(seen, "actual backup verification was interrupted")
        self.assertEqual(c.card.writes[writes:], [])
        self.assertEqual(c.card.samples, before)
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.fm1_value("hub_part_notes"), 3)
        self.assertFalse(c.card.session)

    def test_local_play_keeps_parts_save_in_flight(self):
        prefix = [240, 0, 32, 41, 1, 99, 3]
        for stage in ("directory", "native references", "write header", "backup verification"):
            with self.subTest(stage=stage):
                c = self.rig()
                if stage == "backup verification":
                    for _ in range(2):
                        c.fm1_tap("SAVE"); c.pump(3000)
                    self.assertEqual(len(c.card.written), 2)
                    c.rhythm_pad(2); c.pump(80); c.rhythm_pad(2, 0); c.pump(200)
                before = len(c.card.written)
                answer = c.card.answer
                held = []

                def delay(msg, stage=stage, answer=answer, held=held):
                    replies = answer(msg)
                    match = ((stage == "directory" and msg[:8] == prefix + [11]) or
                             (len(msg) >= 20 and msg[:8] == prefix + [1] and
                              ((stage == "write header" and msg[19] == 1) or
                               (stage == "native references" and msg[16]==3 and msg[19]==2) or
                               (stage == "backup verification" and msg[16]==5 and msg[19] == 2))))
                    if not held and match and replies:
                        held.extend(replies)
                        return []
                    return replies

                c.card.answer = delay
                c.fm1_tap("SAVE")
                # Wait for the deliberately held protocol milestone, including
                # a potentially lengthy saved-project reference scan.
                for _ in range(120):
                    c.pump(50)
                    if held: break
                self.assertTrue(held, c.hub_log_text(30))
                self.assertTrue(c.card.session)
                job = c.fm1_value("direct_job")
                self.assertEqual(job, {"directory":16, "native references":31,
                                       "write header":18, "backup verification":17}[stage])
                start = len(c.hub_log)
                writes = len(c.card.writes)
                c.fm1_tap("PLAY"); c.pump(100)
                sent = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
                self.assertNotIn([0xfa], sent)
                self.assertNotIn(prefix + [65, 247], sent)
                self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
                self.assertEqual(c.fm1_value("direct_job"), job)
                self.assertTrue(c.card.session)
                self.assertEqual(len(c.card.writes), writes)
                c.card.answer = answer
                for packet in held:
                    c._hub_in(packet)
                c.pump(7000)
                self.assertEqual(len(c.card.written), before + 1, c.hub_log_text(40))
                self.assertTrue(c.card.written[-1][2])
                self.assertEqual(c.fm1_value("hub_part_notes"), 3 if before else 2)
                self.assertFalse(any(m == [0xfa] for _, way, m in c.hub_log[start:] if way == "F->R"))
                c.fm1_tap("PLAY"); c.pump(100)
                self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
                c.fm1_tap("PLAY"); c.pump(100)

    def test_short_rhythm_pulse_retires_queued_parts_save(self):
        c = self.rig()
        c.fm1_tap("SAVE")
        for _ in range(350):
            c.pump(10)
            if c.card.written and c.fm1_value("direct_job") == 0:
                break
        self.assertEqual(len(c.card.written), 1)
        before = dict(c.card.samples)
        writes = len(c.card.writes)
        c.fm1_tap("SAVE")
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.fm1_value("hub_part_file"), 4)
        c._hub_in([0xfa])
        c._hub_in([0xfc])
        c.pump(2500)
        self.assertEqual(c.card.writes[writes:], [])
        self.assertEqual(c.card.samples, before)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        self.assertFalse(c.card.session)
        c._hub_in([0xf8]); c.pump(50)
        c.fm1_tap("SAVE"); c.pump(3500)
        self.assertEqual(len(c.card.written), 2)
        self.assertTrue(c.card.written[-1][2])
        c.close()

    def test_local_play_refuses_save_queued_in_reply_drain_window(self):
        c = self.rig()
        c.fm1_tap("SAVE")
        for _ in range(350):
            c.pump(10)
            if c.card.written and c.fm1_value("direct_job") == 0:
                break
        self.assertEqual(len(c.card.written), 1)
        # A fresh deliberate SAVE during the 250 ms reply-drain window queues
        # its settings request. There is no active direct_job yet.
        c.fm1_tap("SAVE")
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.fm1_value("hub_part_file"), 4)  # HPF_SAVE_SETTINGS
        start = len(c.hub_log)
        c.fm1_tap("PLAY"); c.pump(200)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
        self.assertFalse(any(m == [0xfa] for _, way, m in c.hub_log[start:] if way == "F->R"))
        c.pump(3500)
        self.assertEqual(len(c.card.written), 2)
        self.assertTrue(c.card.written[-1][2])
        self.assertFalse(any(m == [0xfa] for _, way, m in c.hub_log[start:] if way == "F->R"))
        c.fm1_tap("PLAY"); c.pump(100)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
        c.fm1_tap("PLAY"); c.pump(100)

    def test_confirmed_pack_saves_the_current_part(self):
        c = self.rig()
        c.fm1_tap("SAVE")
        c.pump(2500)
        self.assertEqual(len(c.card.written), 1, c.hub_log_text())
        self.assertRegex(c.card.written[0][1], r"^\d\d_CB Parts 06-0001\.wav$")
        self.assertTrue(c.card.written[0][2])
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)

    def test_pack_change_at_save_settings_refuses_all_writes(self):
        c = self.rig()
        # A different pack is already active when SAVE asks for settings.
        # No Program Change: the old in-memory parts must not follow this reply.
        c.rhythm.pack = c.card.pack = 8
        before = dict(c.card.samples)
        c.fm1_tap("SAVE")
        c.pump(2500)
        self.assertEqual(c.card.writes, [], "SAVE must refuse before opening a write header")
        self.assertEqual(c.card.written, [])
        self.assertTrue(c.card.samples == before)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2, "retain unsaved edits")


    def test_pack_change_after_header_never_retargets_block_or_rename(self):
        c = self.rig()
        before = dict(c.card.samples)
        original_answer = c.card.answer
        changed = False

        def interrupt_after_header(msg):
            nonlocal changed
            replies = original_answer(msg)
            if (not changed and len(msg) >= 28 and msg[7] == 1 and msg[19] == 1):
                changed = True
                # The card model accepts the original pack's write. Inject a
                # settings reply for B before the stream, without a project notice.
                c.rhythm.pack = 8
                replies += c.rhythm.receive([240, 0, 32, 41, 1, 99, 73, 247])
            return replies

        c.card.answer = interrupt_after_header
        c.fm1_tap("SAVE")
        c.pump(3000)
        self.assertTrue(changed, "the write-header race was exercised")
        for m in c.card.writes:
            self.assertEqual(m[9] if m[7] == 7 else m[17], 7, "no request targets pack B")
        self.assertFalse(any(m[7] == 7 for m in c.card.writes), "never rename after identity becomes unknown")
        self.assertEqual(c.card.written, [])
        self.assertTrue(c.card.samples == before)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)


if __name__ == "__main__":
    unittest.main()
