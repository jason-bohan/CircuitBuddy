"""No-bridge Resample SAVE validates destination and actual persistence (#853/#856)."""
import io
import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, grid_kit_beacons
from hub_walkthrough import CB_RESAMPLE
from rhythm_card import project, wav
from rhythm_project_format import pattern_offset
from test_hub_track8_ownership import text_hash

try:
    import unicorn
except ImportError:
    unicorn = None


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubResampleSaveGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        original = shutil.copytree
        firmware = Path(__file__).resolve().parents[2] / "firmware"
        def probe(src, dst, *args, **kwargs):
            result = original(src, dst, *args, **kwargs)
            if Path(src).resolve() == firmware:
                app = Path(dst) / "app.c"
                source = app.read_text()
                needle = 'else if(!strcmp(what,"take_phase"))*got=rs.phase;'
                assert source.count(needle) == 1
                app.write_text(source.replace(needle, needle + '''
    else if(!strcmp(what,"take_status_hash")){
        uint32_t hash=0;for(const char *p=cb_save_status;*p;p++)hash=hash*31u+(uint8_t)*p;
        *got=(int)(hash&0x7fffffffu);
    }'''))
            return result
        with patch("shutil.copytree", side_effect=probe):
            cls.host = build_serve_host(cls.folder.name, hub=True)

    def take(self, name, settle=600, open_picker=True):
        card = {"name": "Disposable project", "slots": [0] * 8,
                "samples": [{"id": 0, "name": name, "pcm": [1000, -1000] * 128}]}
        c = Chain(self.host, {}, card=card, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        c.pump(500)
        c.fm1_tap("HOME")
        c.fm1_turn("SELECT", 2); c.pump(100); c.fm1_tap("SEL")
        self.assertEqual(c.fm1_value("cb_page"), CB_RESAMPLE)
        c.fm1_tap("REC"); c.fm1_key(7, 100); c.pump(180); c.fm1_key(7, 0); c.fm1_tap("REC")
        frames = c.fm1_value("take_frames")
        self.assertGreater(frames, 100)
        if not open_picker:
            return c, frames
        c.fm1_tap("SAVE")
        if settle:
            c.pump(settle)
        else:
            for _ in range(50):
                if c.fm1_value("take_phase") == 2:
                    break
                c.pump(10)
        self.assertEqual(c.fm1_value("take_phase"), 2, c.hub_log_text(30))
        return c, frames

    def reject(self, c, frames, slot):
        # Simulate a sample added externally between the two deliberate SAVE presses.
        c.card.samples[slot] = (f"{slot:02}_User.wav", wav([12000, -12000] * 128, 48000))
        before = dict(c.card.samples)
        c.fm1_tap("SAVE"); c.pump(2000)
        self.assertEqual(c.fm1_value("take_phase"), 0, c.hub_log_text(40))
        self.assertEqual(c.fm1_value("take_frames"), frames)
        self.assertFalse(c.card.session)
        self.assertEqual(c.card.writes, [], "not even a write header may reach the card")
        self.assertEqual(c.card.samples, before)
        return before

    def test_final_settings_gates_saved_status(self):
        for fault in ("none", "clock", "timeout"):
            with self.subTest(fault=fault):
                c, _frames = self.take("00_Kick.wav")
                answer = c.card.answer
                held = []
                read = []

                def hold(msg, answer=answer, c=c, read=read, held=held):
                    replies = answer(msg)
                    if c.card.written and len(msg) >= 20 and msg[7] == 1 and msg[16] == 5 and msg[19] == 2:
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
                self.assertNotEqual(c.fm1_value("take_status_hash"), text_hash("Saved 01_CB Take 01"))
                self.assertEqual(len(c.card.written), 1)
                if fault == "clock":
                    c._hub_in([0xfa]); c._hub_in([0xfc]); c.pump(50)
                elif fault == "timeout":
                    c.pump(4500)
                for reply in held:
                    c._hub_in(reply)
                c.pump(100)
                self.assertEqual(c.fm1_value("direct_job"), 0)
                expected = "Saved 01_CB Take 01" if fault == "none" else "Slot 01 unverified - keep take"
                self.assertEqual(c.fm1_value("take_status_hash"), text_hash(expected))
                self.assertEqual(len(c.card.written), 1)
                self.assertFalse(c.card.session)
                c.close()

    def test_silent_pack_switch_during_saved_readback(self):
        c, frames = self.take("00_Kick.wav")
        before = dict(c.card.samples)
        answer = c.card.answer
        switched = []

        def switch(msg):
            replies = answer(msg)
            if c.card.written and len(msg) >= 20 and msg[7] == 1 and msg[16] == 5 and msg[19] == 2:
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
        self.assertEqual(c.fm1_value("take_status_hash"), text_hash("Slot 01 unverified - keep take"))
        self.assertEqual({k: c.card.samples[k] for k in before}, before)
        self.assertFalse(c.card.session)
        self.assertEqual(c.fm1_value("take_frames"), frames)

    def test_occupied_new_slot_refuses_then_explicit_retry_uses_next_free_slot(self):
        c, frames = self.take("00_Kick.wav")
        before = self.reject(c, frames, 1)
        c.fm1_tap("SAVE"); c.pump(600)
        self.assertEqual(c.fm1_value("take_phase"), 2)
        c.fm1_tap("SAVE"); c.pump(6000)
        self.assertEqual(c.fm1_value("take_phase"), 0)
        self.assertFalse(c.card.session)
        self.assertEqual(c.card.written, [(2, "02_CB Take 01.wav", True)])
        for slot, original in before.items():
            self.assertEqual(c.card.samples[slot], original)
        with wave.open(io.BytesIO(c.card.samples[2][1]), "rb") as read:
            self.assertEqual(read.getframerate(), 48000)
            self.assertEqual(read.getnframes(), frames * 320 // 147)
            self.assertTrue(any(read.readframes(read.getnframes())))

    def test_new_take_preserves_missing_neighbor_base_and_flip(self):
        c, frames = self.take("00_Kick.wav")
        neighbor = bytearray(project("Neighbor", [1]+[0]*7))
        neighbor[8:12] = (1).to_bytes(4, "little")
        cell = pattern_offset(7,7)+31*8
        neighbor[cell+2] = 1
        neighbor[cell+5] = 2
        c.card.projects[63] = ("Neighbor", bytes(neighbor))
        original = dict(c.card.samples)
        c.fm1_tap("SAVE"); c.pump(6500)
        self.assertEqual(len(c.card.writes), 0, "referenced candidate must not be written")
        self.assertEqual(c.fm1_value("take_phase"), 2, c.hub_log_text(30))
        self.assertEqual(c.fm1_value("take_frames"), frames)
        self.assertFalse(c.card.session)
        self.assertEqual(c.card.samples, original)
        c.fm1_tap("SAVE"); c.pump(6500)
        self.assertEqual(c.card.written, [(3, "03_CB Take 01.wav", True)])
        self.assertEqual(c.card.reads.count((3,7,63)), 2, "confirming the alternative scans current references again")
        self.assertEqual(c.card.projects[63][1], bytes(neighbor))
        self.assertTrue(all(c.card.samples[k] == v for k,v in original.items()))
        self.assertFalse(c.card.session)

    def test_new_take_refuses_incomplete_or_changed_pack_evidence(self):
        for fault in ("unsupported", "unknown-flip", "missing", "bad-crc", "directory", "no-safe-slot", "clock"):
            with self.subTest(fault=fault):
                c, frames = self.take("00_Kick.wav")
                neighbor = bytearray(project("Neighbor", [1]+[0]*7))
                neighbor[8:12] = (2 if fault=="unsupported" else 1).to_bytes(4, "little")
                cell = pattern_offset(7,7)+31*8
                neighbor[cell+2] = 1
                neighbor[cell+5] = 128 if fault=="unknown-flip" else 2
                c.card.projects[63] = ("Neighbor", bytes(neighbor))
                if fault=="missing":
                    file = c.card.file
                    c.card.file = lambda kind,pack,slot,file=file: None if (kind,pack,slot)==(3,7,63) else file(kind,pack,slot)
                if fault=="bad-crc":
                    c.card.bad_crc.add((3,7,63))
                if fault=="no-safe-slot":
                    for slot in range(3,128):
                        c.card.samples[slot] = (f"{slot:03}_Occupied.wav", b"retain")
                answer = c.card.answer
                listings, held = [], []
                def intercept(msg, c=c, fault=fault, answer=answer, listings=listings, held=held):
                    if msg == [240,0,32,41,1,99,3,11,3,7,2,247]:
                        listings.append(True)
                        if fault=="directory" and len(listings)==2:
                            c.card.projects[63] = ("Renamed neighbor", c.card.projects[63][1])
                    replies = answer(msg)
                    if fault=="clock" and msg[:8]==[240,0,32,41,1,99,3,1] and msg[16:20]==[3,7,63,2] and not held:
                        held.extend(replies or [])
                        return [[0xfa],[0xfc]]  # cancel before any late native bytes
                    return replies
                c.card.answer = intercept
                before = dict(c.card.samples)
                c.fm1_tap("SAVE"); c.pump(6500)
                if held:
                    for reply in held: c._hub_in(reply)
                    c.pump(500)
                self.assertEqual(c.fm1_value("take_phase"), 0, fault)
                self.assertEqual(len(c.card.writes), 0, fault)
                self.assertEqual(c.card.samples, before)
                self.assertEqual(c.fm1_value("take_frames"), frames)
                self.assertFalse(c.card.session)
                c.close()

    def test_new_take_rechecks_pack_after_reference_scan(self):
        c, frames = self.take("00_Kick.wav")
        before = dict(c.card.samples)
        answer = c.card.answer
        observed = []
        def switch(msg):
            replies = answer(msg)
            if msg[:8]==[240,0,32,41,1,99,3,1] and msg[16:20]==[3,7,5,2]:
                observed.append(True)
                c.rhythm.pack = 12  # old addressed native file remains readable
            return replies
        c.card.answer = switch
        c.fm1_tap("SAVE"); c.pump(6500)
        self.assertTrue(observed)
        self.assertEqual(c.fm1_value("take_phase"),0)
        self.assertEqual(c.fm1_value("take_frames"),frames)
        self.assertEqual(len(c.card.writes),0)
        self.assertEqual(c.card.samples,before)
        self.assertFalse(c.card.session)

    def test_acknowledged_save_is_verified_by_real_readback(self):
        c, frames = self.take("00_Kick.wav")
        c.fm1_tap("SAVE"); c.pump(6000)
        self.assertEqual(c.fm1_value("take_phase"), 0)
        self.assertEqual(c.fm1_value("take_frames"), frames)
        self.assertIn((5, c.card.pack, 1), c.card.reads, c.hub_log_text(20))
        self.assertEqual(c.fm1_value("take_status_hash"), text_hash("Saved 01_CB Take 01"))

    def test_external_clock_before_preflight_open_ack_sends_no_list(self):
        self.guard_preflight_open(1, ((0xfa, False, False), (0xfb, False, False),
                                      (0xf8, False, False), (0xf8, True, False),
                                      (0xfa, False, True)))

    def test_short_rhythm_pulse_retires_unopened_write(self):
        self.guard_preflight_open(2, ((0xfa, False, True),))

    def test_short_rhythm_pulse_preserves_already_started_write(self):
        self.guard_started_write(False)

    def test_actual_kit_playing_edge_preserves_started_take_write(self):
        self.guard_started_write(True)

    def guard_started_write(self, kit):
        c, frames = self.take("00_Kick.wav")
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
        self.assertEqual(c.fm1_value("take_frames"), frames)
        self.assertEqual(c.fm1_value("take_status_hash"), text_hash("Saved 01_CB Take 01"))
        c.close()

    def test_actual_kit_playing_edge_retires_take_preflight(self):
        self.guard_preflight_open(1, (("kit", False, True),))

    def guard_preflight_open(self, nth, cases):
        prefix = [240, 0, 32, 41, 1, 99, 3]
        for status, stopped, pulse in cases:
            with self.subTest(status=status, stopped=stopped, pulse=pulse):
                c, frames = self.take("00_Kick.wav")
                before = dict(c.card.samples)
                self.assertGreater(frames, 100)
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
                        # The New path now opens project directory/read/relist
                        # and a final PCM list before its write OPEN.
                        if opens == (1 if nth==1 else 6):
                            held.extend(replies or [])
                            return []
                    return replies

                c.card.answer = delay
                c.fm1_tap("SAVE")
                for _ in range(80):
                    c.pump(80)
                    if held:
                        break
                self.assertTrue(held, c.hub_log_text(30))
                self.assertTrue(c.card.session)
                self.assertEqual(c.fm1_value("direct_job"), 13 if nth == 1 else 14)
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
                    self.assertEqual(c.fm1_value("take_frames"), frames)
                    c.pump(1000)
                    self.assertEqual(c.card.writes, [])
                    if not pulse:
                        c._hub_in([0xfc]); c.pump(50)
                    c._hub_in([0xf8]); c.pump(50)
                    c.fm1_tap("SAVE"); c.pump(600)
                    self.assertEqual(c.fm1_value("take_phase"), 2)
                    self.assertEqual(c.card.writes, [])
                    c.fm1_tap("SAVE"); c.pump(6000)
                self.assertEqual(c.card.written, [(1, "01_CB Take 01.wav", True)])
                self.assertEqual(c.fm1_value("take_status_hash"), text_hash("Saved 01_CB Take 01"))
                self.assertEqual(c.fm1_value("take_frames"), frames)
                self.assertEqual({k: c.card.samples[k] for k in before}, before)
                c.close()

    def test_external_start_before_readback_open_ack_keeps_take_unverified(self):
        self.guard_readback_open(False)

    def test_short_rhythm_pulse_retires_take_readback(self):
        self.guard_readback_open(True)

    def guard_readback_open(self, pulse):
        prefix = [240, 0, 32, 41, 1, 99, 3]
        for nth in (3, 4):  # post-rename name listing, then WAV readback
            with self.subTest(nth=nth):
                c, frames = self.take("00_Kick.wav")
                answer = c.card.answer
                held = []
                opens = 0

                def delay(msg, answer=answer, nth=nth, held=held, c=c):
                    nonlocal opens
                    replies = answer(msg)
                    if c.card.written and msg[:8] == prefix + [64]:
                        opens += 1
                        if opens == nth-2:
                            held.extend(replies or [])
                            return []
                    return replies

                c.card.answer = delay
                c.fm1_tap("SAVE")
                for _ in range(75):
                    c.pump(80)
                    if held:
                        break
                self.assertTrue(held, c.hub_log_text(30))
                self.assertEqual(c.fm1_value("take_phase"), 9 if nth == 3 else 10)
                self.assertEqual(c.fm1_value("direct_job"), 13 if nth == 3 else 23)
                self.assertEqual(c.card.written, [(1, "01_CB Take 01.wav", True)])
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
                self.assertFalse(any(m[:8] in (prefix + [1], prefix + [11]) for m in sent), sent)
                self.assertEqual(sent.count(prefix + [65, 247]), 1)
                self.assertFalse(c.card.session)
                self.assertEqual(c.fm1_value("take_phase"), 0)
                self.assertEqual(c.fm1_value("take_frames"), frames)
                self.assertEqual(c.fm1_value("take_status_hash"), text_hash("Slot 01 unverified - keep take"))
                self.assertEqual(c.card.writes[writes:], [])
                self.assertEqual(c.card.samples, before)
                if not pulse:
                    c._hub_in([0xfc])
                c.pump(1000)
                self.assertEqual(c.card.writes[writes:], [])
                self.assertEqual(c.card.samples, before)
                c.close()

    def test_local_play_after_home_preserves_confirmed_take_save(self):
        prefix = [240, 0, 32, 41, 1, 99, 3]
        for stage in ("confirmation directory", "write header", "readback verification"):
            with self.subTest(stage=stage):
                c, frames = self.take("00_Kick.wav")
                before = dict(c.card.samples)
                answer = c.card.answer
                held = []

                def delay(msg, stage=stage, answer=answer, held=held):
                    replies = answer(msg)
                    match = ((stage == "confirmation directory" and msg[:8] == prefix + [11]) or
                             (len(msg) >= 20 and msg[:8] == prefix + [1] and
                              ((stage == "write header" and msg[19] == 1) or
                               (stage == "readback verification" and msg[16] == 5 and msg[19] == 2))))
                    if not held and match and replies:
                        held.extend(replies)
                        return []
                    return replies

                c.card.answer = delay
                c.fm1_tap("SAVE")
                for _ in range(40):
                    c.pump(100)
                    if held:
                        break
                self.assertTrue(held, c.hub_log_text(30))
                job = c.fm1_value("direct_job")
                phase = c.fm1_value("take_phase")
                self.assertTrue(c.card.session)
                self.assertGreaterEqual(phase, 3)
                c.fm1_tap("HOME"); c.pump(30)
                self.assertEqual(c.fm1_value("cb_page"), 0)
                self.assertEqual(c.fm1_value("direct_job"), job)
                start = len(c.hub_log)
                writes = len(c.card.writes)
                c.fm1_tap("PLAY"); c.pump(100)
                sent = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
                self.assertNotIn([0xfa], sent)
                self.assertNotIn(prefix + [65, 247], sent)
                self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
                self.assertEqual(c.fm1_value("direct_job"), job)
                self.assertEqual(c.fm1_value("take_phase"), phase)
                self.assertTrue(c.card.session)
                self.assertEqual(len(c.card.writes), writes)
                c.card.answer = answer
                for packet in held:
                    c._hub_in(packet)
                c.pump(6000)
                self.assertEqual(c.card.written, [(1, "01_CB Take 01.wav", True)])
                self.assertEqual(c.fm1_value("take_phase"), 0)
                self.assertEqual(c.fm1_value("take_frames"), frames)
                self.assertEqual(c.fm1_value("take_status_hash"), text_hash("Saved 01_CB Take 01"))
                self.assertEqual({k: c.card.samples[k] for k in before}, before)
                self.assertFalse(any(m == [0xfa] for _, way, m in c.hub_log[start:] if way == "F->R"))
                c.fm1_tap("PLAY"); c.pump(100)
                self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
                c.fm1_tap("PLAY"); c.pump(100)

    def test_short_rhythm_pulse_retires_queued_take_save(self):
        c, frames = self.take("00_Kick.wav", settle=0)
        before = dict(c.card.samples)
        c.fm1_tap("SAVE")
        self.assertEqual(c.fm1_value("take_phase"), 3)
        self.assertEqual(c.fm1_value("direct_job"), 0)
        c._hub_in([0xfa])
        c._hub_in([0xfc])
        c.pump(2500)
        self.assertEqual(c.card.writes, [])
        self.assertEqual(c.card.samples, before)
        self.assertEqual(c.fm1_value("take_phase"), 0)
        self.assertEqual(c.fm1_value("take_frames"), frames)
        self.assertFalse(c.card.session)
        c._hub_in([0xf8]); c.pump(50)
        c.fm1_tap("SAVE"); c.pump(600)
        self.assertEqual(c.fm1_value("take_phase"), 2)
        c.fm1_tap("SAVE"); c.pump(6000)
        self.assertEqual(c.card.written, [(1, "01_CB Take 01.wav", True)])
        self.assertEqual(c.fm1_value("take_frames"), frames)
        c.close()

    def test_local_play_refuses_confirmed_take_queued_in_reply_drain(self):
        c, frames = self.take("00_Kick.wav", settle=0)
        c.fm1_tap("SAVE")
        self.assertEqual(c.fm1_value("take_phase"), 3)  # confirmed RS_BEGIN
        self.assertEqual(c.fm1_value("direct_job"), 0)  # quiet window, no file job yet
        c.fm1_tap("HOME")
        self.assertEqual(c.fm1_value("cb_page"), 0)
        self.assertEqual(c.fm1_value("direct_job"), 0)
        start = len(c.hub_log)
        c.fm1_buttons("PLAY"); c.pump(10)
        c.fm1_buttons(); c.pump(10)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
        self.assertEqual(c.fm1_value("take_phase"), 3)
        self.assertFalse(any(m == [0xfa] for _, way, m in c.hub_log[start:] if way == "F->R"))
        c.pump(6000)
        self.assertEqual(c.card.written, [(1, "01_CB Take 01.wav", True)])
        self.assertEqual(c.fm1_value("take_status_hash"), text_hash("Saved 01_CB Take 01"))
        self.assertEqual(c.fm1_value("take_frames"), frames)
        self.assertFalse(any(m == [0xfa] for _, way, m in c.hub_log[start:] if way == "F->R"))
        c.fm1_tap("PLAY"); c.pump(100)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
        c.fm1_tap("PLAY"); c.pump(100)

    def test_local_play_retires_first_save_read_before_start(self):
        prefix = [240, 0, 32, 41, 1, 99, 3]
        for room in (-1, 1):
            with self.subTest(room=room):
                c, frames = self.take("00_Kick.wav", open_picker=False)
                before = dict(c.card.samples)
                answer = c.card.answer
                held = []

                def delay(msg, answer=answer, held=held):
                    replies = answer(msg)
                    if msg[:8] == prefix + [11] and not held:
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
                self.assertTrue(c.card.session)
                self.assertEqual(c.fm1_value("take_phase"), 1)
                self.assertEqual(c.fm1_value("direct_job"), 13)
                c.fm1_tap("HOME"); c.pump(20)
                self.assertEqual(c.fm1_value("cb_page"), 0)
                self.assertEqual(c.fm1_value("direct_job"), 13)
                if room == 1:
                    c.fm1_cmd("usbh room 1", lambda t: t.startswith(("ok", "fail")))
                start = len(c.hub_log)
                c.fm1_tap("PLAY"); c.pump(100)
                sent = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
                self.assertEqual(c.fm1_value("direct_job"), 0)
                self.assertEqual(c.fm1_value("take_phase"), 0)
                if room == 1:
                    self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
                    self.assertTrue(c.card.session)
                    self.assertNotIn([0xfa], sent)
                else:
                    self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
                    self.assertFalse(c.card.session)
                    self.assertLess(sent.index(prefix + [65, 247]), sent.index([0xfa]), sent)
                for packet in held:
                    c._hub_in(packet)
                c.pump(300)
                self.assertEqual(c.fm1_value("take_phase"), 0)
                self.assertEqual(c.fm1_value("take_frames"), frames)
                self.assertEqual(c.card.samples, before)
                self.assertEqual(c.card.writes, [])
                c.card.answer = answer
                if room == 1:
                    c.fm1_cmd("usbh room -1", lambda t: t.startswith(("ok", "fail")))
                    c.pump(400)
                    sent = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
                    self.assertIn(prefix + [65, 247], sent)
                    self.assertNotIn([0xfa], sent)
                    self.assertFalse(c.card.session)
                    c.fm1_tap("PLAY"); c.pump(100)
                    self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
                c.fm1_tap("PLAY"); c.pump(400)
                self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
                c.fm1_tap("HOME"); c.fm1_turn("SELECT", 2); c.pump(100); c.fm1_tap("SEL")
                self.assertEqual(c.fm1_value("cb_page"), CB_RESAMPLE)
                c.fm1_tap("SAVE"); c.pump(600)
                self.assertEqual(c.fm1_value("take_phase"), 2)
                self.assertEqual(c.card.writes, [])
                c.fm1_tap("SAVE"); c.pump(6000)
                self.assertEqual(c.card.written, [(1, "01_CB Take 01.wav", True)])
                self.assertEqual(c.fm1_value("take_frames"), frames)
                self.assertEqual(c.fm1_value("take_status_hash"), text_hash("Saved 01_CB Take 01"))
                self.assertEqual({k: c.card.samples[k] for k in before}, before)

    def test_local_play_retires_first_save_settings_before_late_reply(self):
        c, frames = self.take("00_Kick.wav", open_picker=False)
        held = []
        receive = c.rhythm.receive
        query = [240, 0, 32, 41, 1, 99, 73, 247]
        prefix = [240, 0, 32, 41, 1, 99, 3]

        def delay(msg):
            replies = receive(msg)
            if msg == query and not held:
                held.extend(replies)
                return []
            return replies

        c.rhythm.receive = delay
        c.fm1_tap("SAVE"); c.pump(100)
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("direct_job"), 12)
        self.assertEqual(c.fm1_value("take_phase"), 1)
        c.fm1_tap("HOME"); c.pump(20)
        start = len(c.hub_log)
        c.fm1_tap("PLAY"); c.pump(100)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.fm1_value("take_phase"), 0)
        for packet in held:
            c._hub_in(packet)
        c.pump(300)
        sent = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
        self.assertNotIn(prefix + [64, 247], sent)
        self.assertNotIn(prefix + [65, 247], sent)
        self.assertEqual(c.fm1_value("take_phase"), 0)
        self.assertEqual(c.fm1_value("take_frames"), frames)
        self.assertEqual(c.card.writes, [])
        c.fm1_tap("PLAY"); c.pump(100)

    def hold_first_save_reply(self, c, stage):
        held = []
        answer, receive = c.card.answer, c.rhythm.receive
        prefix = [240, 0, 32, 41, 1, 99, 3]
        query = [240, 0, 32, 41, 1, 99, 73, 247]

        def delay_settings(msg):
            replies = receive(msg)
            if stage == "settings" and msg == query and not held:
                held.extend(replies)
                return []
            return replies

        def delay_file(msg):
            replies = answer(msg)
            if not held and ((stage == "open" and msg[:8] == prefix + [64])
                             or (stage == "directory" and msg[:8] == prefix + [11])):
                held.extend(replies or [])
                return []
            return replies

        c.rhythm.receive = delay_settings
        c.card.answer = delay_file
        c.fm1_tap("SAVE")
        for _ in range(25):
            c.pump(80)
            if held:
                break
        self.assertTrue(held, c.hub_log_text(30))
        self.assertEqual(c.fm1_value("take_phase"), 1)
        self.assertEqual(c.fm1_value("direct_job"), 12 if stage == "settings" else 13)
        self.assertEqual(c.card.session, stage != "settings")
        c.rhythm.receive = receive
        c.card.answer = answer
        return held

    def test_rhythm_clock_in_reply_drain_retires_first_save_read(self):
        prefix = [240, 0, 32, 41, 1, 99, 3]
        for stage in ("settings", "open", "directory"):
            for status, pulse in ((0xfa, False), (0xfb, False), (0xf8, False), (0xfa, True)):
                with self.subTest(stage=stage, status=status, pulse=pulse):
                    c, frames = self.take("00_Kick.wav", open_picker=False)
                    before = dict(c.card.samples)
                    held = self.hold_first_save_reply(c, stage)
                    start = len(c.hub_log)
                    c._hub_in([status])
                    if pulse:
                        c._hub_in([0xfc])
                    for packet in held:
                        c._hub_in(packet)
                    c.pump(100)
                    sent = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
                    self.assertNotIn(prefix + [64, 247], sent, sent)
                    self.assertFalse(any(m[:8] == prefix + [11] for m in sent), sent)
                    self.assertEqual(sent.count(prefix + [65, 247]), 0 if stage == "settings" else 1)
                    self.assertEqual(c.fm1_value("take_phase"), 0)
                    self.assertEqual(c.fm1_value("direct_job"), 0)
                    self.assertFalse(c.card.session)
                    self.assertEqual(c.fm1_value("take_frames"), frames)
                    self.assertEqual(c.card.samples, before)
                    self.assertEqual(c.card.writes, [])
                    c.pump(1000)  # silence is not Stop, and no automatic retry
                    self.assertEqual(c.fm1_value("take_phase"), 0)
                    if not pulse:
                        c._hub_in([0xfc]); c.pump(50)
                    c._hub_in([0xf8]); c.pump(50)
                    c.fm1_tap("SAVE"); c.pump(600)
                    self.assertEqual(c.fm1_value("take_phase"), 2)
                    self.assertEqual(c.card.writes, [])
                    c.fm1_tap("SAVE"); c.pump(6000)
                    self.assertEqual(c.fm1_value("take_status_hash"), text_hash("Saved 01_CB Take 01"))
                    self.assertEqual(c.fm1_value("take_frames"), frames)
                    self.assertEqual(c.card.written, [(1, "01_CB Take 01.wav", True)])
                    self.assertEqual({k: c.card.samples[k] for k in before}, before)
                    c.close()

    def test_idle_clock_after_confirmed_stop_allows_first_save_read(self):
        for stage in ("settings", "open", "directory"):
            with self.subTest(stage=stage):
                c, frames = self.take("00_Kick.wav", open_picker=False)
                c._hub_in([0xfc]); c.pump(20)
                held = self.hold_first_save_reply(c, stage)
                c._hub_in([0xf8])
                for packet in held:
                    c._hub_in(packet)
                c.pump(600)
                self.assertEqual(c.fm1_value("take_phase"), 2)
                self.assertFalse(c.card.session)
                self.assertEqual(c.fm1_value("take_frames"), frames)
                self.assertEqual(c.card.writes, [])
                c.close()

    def test_unconfirmed_chooser_does_not_block_home_then_play(self):
        c, frames = self.take("00_Kick.wav")
        c.fm1_tap("HOME")  # a chooser may consume Home as its cancel gesture
        if c.fm1_value("cb_page") != 0:
            c.fm1_tap("HOME")
        self.assertEqual(c.fm1_value("cb_page"), 0)
        self.assertEqual(c.fm1_value("take_phase"), 0)
        c.fm1_tap("PLAY"); c.pump(100)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
        c.fm1_tap("PLAY"); c.pump(100)
        self.assertEqual(c.fm1_value("take_frames"), frames)
        self.assertEqual(c.card.writes, [])

    def test_ack_without_persisted_name_or_with_changed_pcm_cannot_report_saved(self):
        for fault in ("missing", "wrong_name", "wrong_pcm", "wrong_size", "bad_crc"):
            with self.subTest(fault=fault):
                c, frames = self.take("00_Kick.wav")
                original = c.card._write
                def corrupt(cmd, body, original=original, fault=fault, c=c):
                    replies = original(cmd, body)
                    if cmd == 7 and replies:
                        if fault == "missing":
                            del c.card.samples[1]
                        else:
                            name, data = c.card.samples[1]
                            if fault == "wrong_name":
                                name = "01_User.wav"
                            elif fault == "wrong_pcm":
                                data = data[:-1] + bytes([data[-1] ^ 1])
                            elif fault == "wrong_size":
                                data = data[:-2]
                            elif fault == "bad_crc":
                                c.card.bad_crc.add((5, c.card.pack, 1))
                            c.card.samples[1] = (name, data)
                    return replies
                c.card._write = corrupt
                c.fm1_tap("SAVE"); c.pump(6000)
                self.assertEqual(c.fm1_value("take_phase"), 0)
                self.assertEqual(c.fm1_value("take_frames"), frames)
                self.assertEqual(c.fm1_value("take_status_hash"), text_hash("Slot 01 unverified - keep take"), c.hub_log_text(20))
                self.assertEqual(len([m for m in c.card.writes if m[7] == 1]), 1, "never retry writing automatically")
                self.assertFalse(c.card.session)

    def test_verification_timeout_clock_and_unplug_are_unverified_without_rewrite(self):
        for fault in ("timeout", "clock", "unplug"):
            with self.subTest(fault=fault):
                c, frames = self.take("00_Kick.wav")
                answer = c.card.answer
                held = []
                def defer(msg, answer=answer, held=held):
                    replies = answer(msg)
                    if len(msg) >= 20 and msg[7] == 1 and msg[16] == 5 and msg[19] == 2:
                        held.extend(replies or [])
                        return []
                    return replies
                c.card.answer = defer
                c.fm1_tap("SAVE")
                for _ in range(40):
                    c.pump(100)
                    if held:
                        break
                self.assertTrue(held, c.hub_log_text(30))
                self.assertEqual(c.fm1_value("take_phase"), 10)
                if fault == "clock":
                    c.to_bridge("rhythm", [0xf8]); c.pump(100)
                    self.assertFalse(c.card.session)
                elif fault == "unplug":
                    c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail"))); c.pump(150)
                else:
                    c.pump(4500)
                    self.assertFalse(c.card.session)
                # The write happened once, but its result is not verified. Never retry it.
                self.assertEqual(c.fm1_value("take_phase"), 0)
                self.assertEqual(c.fm1_value("take_frames"), frames)
                self.assertEqual(c.fm1_value("take_status_hash"), text_hash("Slot 01 unverified - keep take"))
                self.assertEqual(len([m for m in c.card.writes if m[7] == 1]), 1)

    def test_correct_replacement_with_lost_verify_footer_stays_unverified(self):
        c, frames = self.take("00_CB Take 03.wav")
        old = c.card.samples[0]
        c.fm1_turn("SELECT", 1); c.pump(40)
        self.assertEqual(c.fm1_value("take_pick"), 1)
        answer = c.card.answer
        def lose_footer(msg):
            replies = answer(msg)
            if len(msg) >= 20 and msg[7] == 1 and msg[16] == 5 and msg[19] == 2:
                return [r for r in replies or [] if r[7] != 3]
            return replies
        c.card.answer = lose_footer
        c.fm1_tap("SAVE"); c.pump(6500)
        self.assertEqual(c.card.written, [(0, "00_CB Take 03.wav", True)])
        self.assertNotEqual(c.card.samples[0][1], old[1])
        with wave.open(io.BytesIO(c.card.samples[0][1]), "rb") as read:
            self.assertEqual(read.getnframes(), frames * 320 // 147)
            self.assertEqual(read.getframerate(), 48000)
        self.assertEqual(c.fm1_value("take_status_hash"), text_hash("Slot 00 unverified - keep take"))
        self.assertEqual(c.fm1_value("take_frames"), frames)
        self.assertEqual(c.fm1_value("take_phase"), 0)
        self.assertFalse(c.card.session)
        c.fm1_tap("SAVE"); c.pump(600)
        self.assertEqual(c.fm1_value("take_phase"), 2)
        self.assertEqual(c.fm1_value("take_pick"), 0, "do not remember a slot as verified")
        self.assertEqual(len([m for m in c.card.writes if m[7] == 1]), 1)
        self.assertEqual(list(c.card.samples), [0], "no duplicate file on reopening SAVE")

    def test_cb_take_replaced_by_user_file_is_not_overwritten(self):
        c, frames = self.take("00_CB Take 03.wav")
        c.fm1_turn("SELECT", 1); c.pump(40)
        self.assertEqual(c.fm1_value("take_pick"), 1)
        self.reject(c, frames, 0)


if __name__ == "__main__":
    unittest.main()
