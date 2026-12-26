"""Test Buddy Play knob saves directly on a writable synthetic test hub."""
import io
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import BLUNT, BP_CARD
from rhythm_card import project
from rhythm_project_format import pattern_offset
from rhythm_standin import RhythmStandin
from test_hub_track8_ownership import text_hash

try:
    import unicorn
except ImportError:
    unicorn = None

FILES = [0xF0, 0, 32, 41, 1, 99, 3]
# The first row's Cutoff byte in a knob file the FM-1 writes: version 2
# puts a 12-byte Parts pairing record before the rows (#1014).
CUTOFF_AT = 44 + 8 + 16 + 2   # v3 (what the FM-1 writes): 16-byte record, then the row's hash


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class BuddyPlayKnobHub(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def rig(self, saved=None, edit=True):
        c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        c.card.accept_writes = True
        if saved is not None:
            c.card.samples[2] = saved
        c.to_bridge("rhythm", [0xCF, 5])
        for i in (3, 4, 5):
            c.rhythm_tap(i)
        c.pump(3000)
        self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(100))
        if edit:
            c.fm1_turn("K1", -12)
            c.pump(300)
        return c

    def joined_rig(self, prepare_knobs=True, unsaved_take=False):
        c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        name, raw = c.card.projects[5]
        native = bytearray(raw); native[8:12] = (1).to_bytes(4, "little")
        c.card.projects[5] = (name, bytes(native))
        c.pump(1500)
        c.to_bridge("rhythm", [0xcf, 5]); c.pump(100)
        # Populate the live rack through the real Grid module, then switch
        # Track 8 to Buddy Play in this synthetic pack, without a project load.
        c.rhythm_tap(8); c.rhythm_tap(2); c.fm1_turn("SELECT", 2)
        c.pump(100); c.fm1_tap("SEL"); c.pump(600)
        c.rhythm_tap(9)
        for pad in (0, 4):
            c.rhythm_pad(pad); c.pump(80); c.rhythm_pad(pad, 0)
        c.pump(300)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        if unsaved_take:
            c.rhythm_tap(8); c.rhythm_tap(3); c.fm1_turn("SELECT", 1)
            c.pump(100); c.fm1_tap("SEL"); c.pump(200)
            self.assertEqual(c.fm1_value("track_kind4"), 3)
            c.fm1_tap("ENV"); c.pump(70); c.fm1_key(0, 100); c.pump(350)
            c.fm1_key(0, 0); c.fm1_tap("ENV"); c.pump(100)
            self.assertGreater(c.fm1_value("take_frames"), 100)
        if prepare_knobs:
            c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
            for i in (3, 4, 5):
                c.rhythm_tap(i)
            c.pump(3000)
            self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(35))
            c.fm1_turn("K1", -12); c.pump(300)
            c.join_cutoff = c.fm1_value("bp_focus_value")
        c._hub_in([0xfc]); c.pump(100)
        c.fm1_buttons("HOME"); c.pump(40)
        c.fm1_buttons("HOME", "SEQ"); c.pump(40); c.fm1_buttons()
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_project"), 5, (c.fm1_value("songs_state"), c.fm1_value("songs_error"), c.fm1_value("cb_band_hash"), c.fm1_value("cb_page"), c.hub_log_text(30)))
        c.fm1_tap("SEL"); c.fm1_tap("EDIT"); c.pump(1800)
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.fm1_value("songs_state"), 3)
        self.assertEqual(c.fm1_value("songs_error"), 0)
        return c

    def test_song_detail_save_joins_parts_and_knobs(self):
        c = self.joined_rig()
        original = dict(c.card.samples)
        native = dict(c.card.projects)
        c.fm1_tap("SAVE"); c.pump(100)
        initial = (c.fm1_value("cb_band_hash"), c.fm1_value("songs_state"), c.fm1_value("songs_error"), c.fm1_value("bp_ready"), c.fm1_value("direct_job"))
        for _ in range(1500):
            c.pump(10)
            if len(c.card.written) == 2 and c.fm1_value("direct_job") == 0:
                break
        self.assertEqual(len(c.card.written), 2, (initial, c.fm1_value("cb_band_hash"), c.hub_log_text(40)))
        self.assertIn("CB Parts 06-0001.wav", c.card.written[0][1])
        self.assertIn("CB Knobs 06-0001.wav", c.card.written[1][1])
        self.assertTrue(all(ok for _, _, ok in c.card.written))
        self.assertTrue(all(c.card.samples[k] == value for k, value in original.items()))
        self.assertEqual(c.card.projects, native)
        self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("Buddy parts + knobs saved"))
        self.assertEqual(c.fm1_value("direct_job"), 0)
        for slot, _, _ in c.card.written:
            self.assertIn((5, 7, slot), c.card.reads)
        knob_slot = c.card.written[1][0]
        self.assertEqual(c.card.samples[knob_slot][1][CUTOFF_AT] & 127, c.join_cutoff)
        # Reopen the actual saved Parts bytes on a fresh Grid host.
        restored = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(restored.close)
        restored.card.samples = dict(c.card.samples)
        restored.pump(1500); restored.to_bridge("rhythm", [0xcf, 5]); restored.pump(100)
        restored.rhythm_tap(8); restored.rhythm_tap(2); restored.pump(3000)
        self.assertEqual(restored.fm1_value("hub_part_notes"), 2)
        restored.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        for i in (3, 4, 5):
            restored.rhythm_tap(i)
        restored.pump(3000)
        self.assertEqual(restored.fm1_value("bp_ready"), 2)
        self.assertEqual(restored.fm1_value("bp_focus_value"), c.join_cutoff)
        self.assertFalse(restored.card.writes)

    def test_song_detail_save_stops_after_first_failed_writer(self):
        for damage in (1, 2):
            with self.subTest(damage=damage):
                c = self.joined_rig()
                before = dict(c.card.samples); native = dict(c.card.projects)
                answer = c.card.answer
                corrupted = []

                def corrupt(msg, c=c, answer=answer, damage=damage, corrupted=corrupted):
                    replies = answer(msg)
                    if msg[:8] == FILES + [7] and len(c.card.written) == damage and not corrupted:
                        slot = c.card.written[-1][0]
                        name, raw = c.card.samples[slot]
                        c.card.samples[slot] = name, raw[:-1] + bytes([raw[-1] ^ 1])
                        corrupted.append(True)
                    return replies

                c.card.answer = corrupt
                c.fm1_tap("SAVE")
                for _ in range(1500):
                    c.pump(10)
                    if corrupted and c.fm1_value("direct_job") == 0:
                        c.pump(50)
                        break
                self.assertTrue(corrupted)
                self.assertEqual(len(c.card.written), damage)
                expected = "Buddy SAVE: parts unverified" if damage == 1 else "Parts saved; knobs unverified"
                self.assertEqual(c.fm1_value("cb_band_hash"), text_hash(expected))
                self.assertTrue(all(c.card.samples[k] == v for k, v in before.items()))
                self.assertEqual(c.card.projects, native)
                c.pump(1000)
                self.assertEqual(len(c.card.written), damage, "never retry the failed writer")
                self.assertFalse(c.card.session)
                c.close()

    def test_song_detail_save_clock_or_exit_cancels_pending_knobs(self):
        for fault in ("clock", "exit"):
            with self.subTest(fault=fault):
                c = self.joined_rig()
                answer = c.card.answer
                held = []
                read = []

                def hold(msg, c=c, answer=answer, held=held, read=read):
                    replies = answer(msg)
                    if c.card.written and len(msg) >= 20 and msg[7] == 1 and msg[19] == 2:
                        read.append(True)
                    if read and msg == [240, 0, 32, 41, 1, 99, 73, 247] and not held:
                        held.extend(c.rhythm.receive(msg) if replies is None else replies)
                        return []
                    return replies

                c.card.answer = hold
                c.fm1_tap("SAVE")
                for _ in range(1500):
                    c.pump(10)
                    if held:
                        break
                self.assertTrue(held)
                self.assertEqual(len(c.card.written), 1)
                if fault == "exit":
                    c.fm1_tap("SEQ")
                else:
                    c._hub_in([0xfa]); c._hub_in([0xfc]); c.pump(50)
                for msg in held:
                    c._hub_in(msg)
                c.pump(1500)
                self.assertEqual(len(c.card.written), 1)
                self.assertNotEqual(c.fm1_value("cb_band_hash"), text_hash("Buddy parts + knobs saved"))
                self.assertFalse(c.card.session)
                c.close()

    def test_song_detail_save_refuses_unloaded_knobs_and_silent_pack_switch(self):
        for fault in ("unloaded knobs", "silent pack switch"):
            with self.subTest(fault=fault):
                c = self.joined_rig(prepare_knobs=fault != "unloaded knobs")
                original = dict(c.card.samples)
                c.rhythm.pack = 8 if fault == "silent pack switch" else 7
                c.fm1_tap("SAVE"); c.pump(200)
                self.assertEqual(c.card.writes, [])
                self.assertEqual(c.card.samples, original)
                self.assertNotEqual(c.fm1_value("cb_band_hash"), text_hash("Buddy parts + knobs saved"))
                c.pump(1200)
                self.assertEqual(c.card.writes, [])
                self.assertFalse(c.card.session)
                c.close()

    def test_song_detail_save_refuses_unsaved_assigned_audio(self):
        c = self.joined_rig(unsaved_take=True)
        original = dict(c.card.samples)
        c.fm1_tap("SAVE"); c.pump(200)
        self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("Save assigned takes first"))
        self.assertFalse(c.card.writes)
        self.assertEqual(c.card.samples, original)
        self.assertFalse(c.card.session)

    def verify(self, c, original, readback=True):
        self.assertEqual(c.card.written, [(2, "02_CB Knobs 06-0001.wav", True)])
        self.assertTrue({k: v for k, v in c.card.samples.items() if k != 2} == original)
        _, data = c.card.samples[2]
        self.assertEqual(data[36:40], b"cbks")
        with wave.open(io.BytesIO(data), "rb") as f:
            self.assertEqual((f.getframerate(), f.getsampwidth(), f.getnchannels(), f.getnframes()),
                             (48000, 2, 1, 2400))
            self.assertEqual(f.readframes(2400), bytes(4800))
        self.assertEqual(c.fm1_value("direct_job"), 0)
        if readback:self.assertIn((5,7,2),c.card.reads,"SAVE must independently reread the new file")
        else:
            self.assertNotIn((5,7,2),c.card.reads)
            self.assertNotEqual(c.fm1_value("cb_band_hash"),text_hash("Knobs saved to Rhythm"))
        return data[CUTOFF_AT] & 127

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
                for _ in range(1500):
                    c.pump(10)
                    if held:
                        break
                self.assertTrue(held, c.hub_log_text(20))
                self.assertNotEqual(c.fm1_value("cb_band_hash"), text_hash("Knobs saved to Rhythm"))
                self.assertEqual(len(c.card.written), 1)
                if fault == "clock":
                    c._hub_in([0xfa]); c._hub_in([0xfc]); c.pump(50)
                elif fault == "timeout":
                    c.pump(4500)
                for reply in held:
                    c._hub_in(reply)
                c.pump(100)
                self.assertEqual(c.fm1_value("direct_job"), 0)
                expected = "Knobs saved to Rhythm" if fault == "none" else "Knob SAVE not verified"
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
        for _ in range(1500):
            c.pump(10)
            if switched and c.fm1_value("direct_job") == 0:
                break
        self.assertTrue(switched)
        self.assertEqual(len(c.card.written), 1)
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("Knob SAVE not verified"))
        self.assertEqual({k: c.card.samples[k] for k in before}, before)
        self.assertFalse(c.card.session)

    def test_knobs_save_and_fresh_host_restores(self):
        c = self.rig()
        original = dict(c.card.samples)
        c.fm1_tap("SAVE")
        self.finish_save(c)
        cutoff = self.verify(c, original)
        self.assertEqual(c.fm1_value("cb_band_hash"),text_hash("Knobs saved to Rhythm"))
        self.assertEqual((c.fm1_value("knob_slot0"), c.fm1_value("knob_gen0")), (2, 1))
        self.assertLess(cutoff, 127)
        restored = self.rig(saved=c.card.samples[2], edit=False)
        self.assertIn((5, 7, 2), restored.card.reads)
        cutoffs = [m[2] for _, way, m in restored.hub_log
                   if way == "F->R" and len(m) == 3 and m[0] & 0xF0 == 0xB0 and m[1] == 27]
        self.assertEqual(cutoffs[-1], cutoff)
        self.assertEqual(restored.card.writes, [])

    def test_new_knob_archive_preserves_missing_native_base_and_flip(self):
        c = self.rig()
        neighbor = bytearray(project("Neighbor", [2]+[0]*7))
        cell = pattern_offset(7, 7)+31*8
        neighbor[cell+2] = 1
        neighbor[cell+5] = 3
        c.card.projects[63] = ("Neighbor", bytes(neighbor))
        native = dict(c.card.projects)
        original = dict(c.card.samples)
        c.fm1_tap("SAVE")
        for _ in range(250):
            c.pump(100)
            if c.card.written and c.fm1_value("direct_job")==0:
                break
        self.assertEqual(c.card.written, [(4, "04_CB Knobs 06-0001.wav", True)], (c.fm1_value("direct_job"),c.fm1_value("cb_band_hash"),c.card.reads,c.hub_log_text(30)))
        self.assertEqual({k:c.card.samples[k] for k in original}, original)
        self.assertEqual(c.card.projects, native)
        self.assertIn((3,7,63), c.card.reads)
        self.assertIn((5,7,4), c.card.reads)
        self.assertFalse(c.card.session)
        self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("Knobs saved to Rhythm"))
        self.assertEqual(c.fm1_value("bp_ready"), 2, "same-mask heartbeat resumes after long native read")

    def test_knob_save_does_not_play_without_a_fresh_heartbeat(self):
        c = self.rig()
        frame = c.rhythm.frame
        c.rhythm.frame = lambda: [m for m in frame() if not (m[0]==0xab and m[1] in (124,125,126))]
        start = len(c.hub_log)
        c.fm1_tap("SAVE")
        c.pump(500)
        c.fm1_key(0, 100); c.pump(30); c.fm1_key(0, 0)
        c.pump(7000)
        self.assertEqual(c.card.written, [(2, "02_CB Knobs 06-0001.wav", True)])
        self.assertEqual(c.fm1_value("bp_ready"), 0, "no heartbeat after the transaction retires the route")
        c.fm1_key(0, 100); c.pump(80); c.fm1_key(0, 0); c.pump(80)
        self.assertFalse([m for _,way,m in c.hub_log[start:] if way=="F->R" and m[0]&0xf0==0x90 and m[2]])
        self.assertFalse(c.card.session)

    def test_second_knob_archive_checks_fresh_pcm_occupancy(self):
        c = self.rig()
        c.fm1_tap("SAVE"); self.finish_save(c)
        self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("Knobs saved to Rhythm"))
        c.pump(300)  # wait for verified SAVE reply drain before a new gesture
        old = c.card.samples[2]
        neighbor = bytearray(project("Neighbor", [3]+[0]*7))
        c.card.projects[63] = ("Neighbor", bytes(neighbor))
        c.fm1_turn("K1", -5); c.pump(100)
        answer = c.card.answer
        pcm_lists = []
        def intercept(msg):
            if msg == FILES+[11,5,7,2,247]:
                pcm_lists.append(True)
                if len(pcm_lists)==2:
                    c.card.samples[4] = ("04_New.wav", b"retain")
            return answer(msg)
        c.card.answer = intercept
        c.fm1_tap("SAVE")
        for _ in range(250):
            c.pump(100)
            if len(c.card.written)==2 and c.fm1_value("direct_job")==0:
                break
        self.assertEqual(c.card.written[-1], (5, "05_CB Knobs 06-0002.wav", True), c.hub_log_text(30))
        self.assertGreaterEqual(len(pcm_lists), 2)
        self.assertEqual(c.card.samples[2], old)
        self.assertEqual(c.card.samples[4], ("04_New.wav", b"retain"))
        self.assertNotIn(3,c.card.samples)
        self.assertFalse(c.card.session)

    def test_knob_allocation_refuses_unverified_pack(self):
        for fault in ("version", "unknown-base", "unknown-flip", "missing", "crc", "directory", "pcm-directory", "full", "clock", "pack", "same-slot"):
            with self.subTest(fault=fault):
                c = self.rig()
                neighbor = bytearray(project("Neighbor", [128 if fault=="unknown-base" else 2]+[0]*7))
                cell = pattern_offset(7, 7)+31*8
                neighbor[cell+2] = 1
                neighbor[cell+5] = 128 if fault=="unknown-flip" else 3
                if fault=="version": neighbor[8]=2
                c.card.projects[63] = ("Neighbor", bytes(neighbor))
                if fault=="missing":
                    file = c.card.file
                    c.card.file = lambda kind,pack,slot,file=file: None if (kind,pack,slot)==(3,7,63) else file(kind,pack,slot)
                if fault=="crc": c.card.bad_crc.add((3,7,63))
                if fault=="full":
                    for slot in range(4,128):
                        if slot not in c.card.samples:
                            c.card.samples[slot] = (f"{slot:03}_Occupied.wav", b"retain")
                before = dict(c.card.samples)
                answer = c.card.answer
                lists, pcm_lists, held, applied = [], [], [], []
                pages = c.fm1_value("track_pages_used")
                value = c.fm1_value("bp_focus_value")
                def intercept(msg, c=c, fault=fault, answer=answer, lists=lists, pcm_lists=pcm_lists,
                              held=held, applied=applied, neighbor=neighbor):
                    if msg == FILES+[11,3,7,2,247]:
                        lists.append(True)
                        if fault=="directory" and len(lists)==2:
                            c.card.projects[63] = ("Renamed", bytes(neighbor))
                    replies = answer(msg)
                    if msg == FILES+[11,5,7,2,247]:
                        pcm_lists.append(True)
                        if fault=="pcm-directory" and len(pcm_lists)==2:
                            rows=[row for row in replies if row[7]==12]
                            return [replies[0],rows[0],rows[0],*rows[1:]]
                    if msg[:8]==FILES+[1] and msg[16:20]==[3,7,63,2]:
                        if fault=="clock":
                            held.extend(replies or [])
                            return [[0xfa],[0xfc]]
                        if fault=="pack": c.rhythm.pack=12
                        if fault=="same-slot":
                            applied.append(True)
                            return [*(replies or []), [0xcf,5]]
                    return replies
                c.card.answer = intercept
                c.fm1_tap("SAVE"); c.pump(13000)
                if held:
                    for reply in held: c._hub_in(reply)
                    c.pump(500)
                self.assertEqual(c.card.writes, [], fault)
                self.assertEqual(c.card.samples, before)
                self.assertFalse(c.card.session)
                if fault not in ("pack", "same-slot"):
                    self.assertEqual(c.fm1_value("bp_focus_value"), value)
                    self.assertEqual(c.fm1_value("track_pages_used"), pages, fault)
                if fault=="same-slot": self.assertTrue(applied)
                self.assertEqual(c.fm1_value("direct_job"),0)
                c.close()

    def finish_save(self,c):
        before=len(c.card.written)
        for _ in range(150):
            c.pump(100)
            if len(c.card.written)>before and c.fm1_value("direct_job")==0:break

    def test_knob_save_rename_ack_does_not_prove_persisted_bytes(self):
        for damage in ("content", "missing name", "bad transport CRC"):
            with self.subTest(damage=damage):
                c=self.rig()
                original=dict(c.card.samples)
                answer=c.card.answer
                def corrupt(msg,answer=answer,c=c,damage=damage):
                    replies=answer(msg)
                    if msg[:8]==FILES+[7] and c.card.written:
                        slot=c.card.written[-1][0]
                        name,data=c.card.samples[slot]
                        if damage=="content":
                            bad=bytearray(data);bad[CUTOFF_AT]^=1
                            c.card.samples[slot]=(name,bytes(bad))
                        elif damage=="missing name":
                            c.card.samples[slot]=(f"{slot:02}_Unnamed.wav",data)
                        else:c.card.bad_crc.add((5,7,slot))
                    return replies
                c.card.answer=corrupt
                c.fm1_tap("SAVE");self.finish_save(c)
                self.assertEqual(len(c.card.written),1)
                self.assertFalse(c.card.session)
                self.assertEqual(c.fm1_value("direct_job"),0)
                self.assertEqual(c.fm1_value("cb_band_hash"),text_hash("Knob SAVE not verified"))
                self.assertEqual({k:c.card.samples[k] for k in original},original)
                self.assertEqual(c.fm1_value("bp_ready"),2)
                c.close()

    def test_knob_readback_never_publishes_across_pack_clock_or_timeout(self):
        for interruption in ("pack", "clock", "read timeout"):
            with self.subTest(interruption=interruption):
                c=self.rig()
                before=dict(c.card.samples)
                answer=c.card.answer
                intercepted=[]
                def interrupt(msg,answer=answer,c=c,interruption=interruption,intercepted=intercepted):
                    replies=answer(msg)
                    if msg[:8]==FILES+[7] and c.card.written:
                        if interruption=="pack":
                            c.card.pack=c.rhythm.pack=8
                        if interruption=="clock":
                            return [[0xf8],*replies]
                    if interruption=="read timeout" and c.card.written and msg[:8]==FILES+[1] and msg[19]==2:
                        intercepted.append(True)
                        return []
                    return replies
                c.card.answer=interrupt
                c.fm1_tap("SAVE");self.finish_save(c)
                self.assertEqual(len(c.card.written),1)
                self.assertEqual(c.fm1_value("direct_job"),0)
                self.assertNotEqual(c.fm1_value("cb_band_hash"),text_hash("Knobs saved to Rhythm"))
                if interruption=="read timeout":
                    self.assertTrue(intercepted)
                    self.assertEqual(c.fm1_value("cb_band_hash"),text_hash("Knob SAVE not verified"))
                else:self.assertNotIn((5,7,2),c.card.reads)
                self.assertEqual({k:c.card.samples[k] for k in before},before)
                self.assertFalse(c.card.session)
                c.close()

    def test_knob_save_refuses_silent_active_pack_change_before_lane_write(self):
        for when in ("before save", "after listing"):
            with self.subTest(when=when):
                c=self.rig()
                before=dict(c.card.samples)
                start=len(c.hub_log)
                if when=="before save":
                    c.rhythm.pack=8
                answer=c.card.answer
                def switch(msg,answer=answer,c=c,when=when):
                    replies=answer(msg)
                    if when=="after listing" and msg[:8]==FILES+[11]:
                        c.rhythm.pack=8
                    return replies
                c.card.answer=switch
                # Keep the old addressed pack file service available in the
                # harness. A successful old-pack upload is not authorization
                # to write if the actual active Rhythm has changed packs.
                c.fm1_tap("SAVE");c.pump(7000)
                commands=[m for _,way,m in c.hub_log[start:] if way=="F->R"]
                self.assertIn([240,0,32,41,1,99,73,247],commands)
                self.assertFalse([m for m in commands if m[:8]==FILES+[1] and m[19]==1])
                if when=="before save":
                    self.assertFalse([m for m in commands if m[:8]==FILES+[64]])
                self.assertEqual(c.card.writes,[])
                self.assertEqual(c.card.samples,before)
                self.assertFalse(c.card.session)
                c.close()

    def test_knob_save_freezes_gesture_before_backup_fallback(self):
        c=self.rig()
        for _ in range(2):
            c.fm1_tap("SAVE");c.pump(7000)
        self.assertEqual(len(c.card.written),2)
        newest=c.card.written[-1][0]
        older=c.card.written[0][0]
        before=c.card.samples[older]
        c.fm1_turn("K1",-3);c.pump(100)
        frozen=c.fm1_value("bp_focus_value")
        pages=c.fm1_value("track_pages_used")
        answer=c.card.answer
        damaged=[]
        def bad_newest(msg):
            if msg[:8]==FILES+[1] and msg[18]==newest and msg[19]==2 and not damaged:
                damaged.append(True)
                c.card.bad_crc.add((5,7,newest))
                replies=answer(msg)
                c.card.bad_crc.discard((5,7,newest))
                return replies
            return answer(msg)
        c.card.answer=bad_newest
        c.fm1_tap("SAVE")
        for _ in range(200):
            c.pump(10)
            if damaged and c.fm1_value("direct_job")==0:break
        self.assertTrue(damaged)
        self.assertEqual(c.fm1_value("direct_job"),0)
        self.assertEqual(len(c.card.written),2)
        self.assertGreater(c.fm1_value("track_pages_used"),pages)
        # The failed CRC leaves a short quiet window before fallback.
        c.fm1_turn("K1",-5);c.pump(20)
        edited=c.fm1_value("bp_focus_value")
        self.assertLess(edited,frozen)
        c.card.answer=answer
        c.pump(5500)
        self.assertEqual(len(c.card.written),3)
        self.assertEqual(c.card.samples[older],before)
        self.assertEqual(c.card.samples[newest][1][CUTOFF_AT]&127,frozen)
        self.assertEqual(c.fm1_value("bp_focus_value"),edited)
        self.assertEqual(c.fm1_value("track_pages_used"),pages)
        # A separate SAVE may publish the later edit.
        c.fm1_tap("SAVE");c.pump(7000)
        self.assertEqual(len(c.card.written),4)
        self.assertEqual(c.card.samples[c.card.written[-1][0]][1][CUTOFF_AT]&127,edited)
        self.assertEqual(c.fm1_value("track_pages_used"),pages)

    def test_knob_save_copies_rows_crossing_every_snapshot_page(self):
        # Each listed index crosses a 256-byte lease boundary; the final
        # preset exercises the partly occupied last page as well.
        names=("Electric Current","Blunt","Fluted Tape","Bent Bell","Fallow","Canvas","Frostlight")
        expected=[]
        for i,name in enumerate(names):
            h=2166136261
            for ch in name.lower().encode():
                h=((h^ch)*16777619)&0xffffffff
            row=bytearray((j*11+i*7)&255 for j in range(17))
            row[15]|=128
            row[16]=i%3
            expected.append(struct.pack("<H",(h>>16)^(h&65535))+row)
        payload=b"CBK1"+bytes([1,len(expected)])+struct.pack("<H",1)+b"".join(expected)
        fmt=struct.pack("<HHIIHH",1,1,48000,96000,2,16)
        body=(b"WAVEfmt "+struct.pack("<I",16)+fmt+b"cbks"+struct.pack("<I",len(payload))
              +payload+bytes(len(payload)&1)+b"data"+struct.pack("<I",4800)+bytes(4800))
        data=b"RIFF"+struct.pack("<I",len(body))+body
        c=self.rig(saved=("02_CB Knobs 06-0001.wav",data),edit=False)
        pages=c.fm1_value("track_pages_used")
        c.fm1_tap("SAVE");c.pump(7000)
        self.assertEqual(len(c.card.written),1)
        slot,_,verified=c.card.written[-1]
        self.assertTrue(verified)
        new=c.card.samples[slot][1]
        # Rewritten as version 3: the same rows after a 16-byte record.
        self.assertEqual(new[48], 3)
        self.assertEqual(new[50:52],b"\x02\x00")
        self.assertEqual(new[68:68+len(payload)-8], payload[8:])
        self.assertEqual(c.fm1_value("track_pages_used"),pages)

    def test_knob_snapshot_released_on_unplug_and_settings_timeout(self):
        for interrupt in ("unplug","timeout","clock","project"):
            with self.subTest(interrupt=interrupt):
                c=self.rig()
                pages=c.fm1_value("track_pages_used")
                before=dict(c.card.samples)
                answer=c.card.answer
                held=[]
                def delay(msg,answer=answer,c=c,held=held):
                    if msg==[240,0,32,41,1,99,73,247] and not held:
                        result=answer(msg)
                        held.extend(c.rhythm.receive(msg) if result is None else result)
                        return []
                    return answer(msg)
                c.card.answer=delay
                c.fm1_tap("SAVE");c.pump(100)
                self.assertTrue(held)
                self.assertGreater(c.fm1_value("track_pages_used"),pages)
                c.card.answer=answer
                if interrupt=="unplug":
                    c.fm1_cmd("usbh unplug",lambda t:t.startswith(("ok","fail")))
                elif interrupt=="clock":
                    c._hub_in([0xfa]);c._hub_in([0xfc])
                elif interrupt=="project":
                    c._hub_in([0xcf,6])
                c.pump(4500 if interrupt=="timeout" else 300)
                self.assertEqual(c.fm1_value("track_pages_used"),0 if interrupt=="unplug" else pages)
                if interrupt!="unplug":
                    for packet in held:c._hub_in(packet)
                    c.pump(300)
                self.assertEqual(c.card.writes,[])
                self.assertEqual(c.card.samples,before)
                c.close()

    def test_knob_save_rechecks_pack_after_readable_backup(self):
        c=self.rig()
        for _ in range(2):
            c.fm1_tap("SAVE");c.pump(7000)
        self.assertEqual(len(c.card.written),2)
        before=dict(c.card.samples);reads=len(c.card.reads);writes=len(c.card.writes)
        answer=c.card.answer
        switched=[]
        def switch(msg):
            replies=answer(msg)
            if msg[:8]==FILES+[1] and msg[19]==2 and not switched:
                switched.append(True)
                c.rhythm.pack=8
            return replies
        c.card.answer=switch
        c.fm1_turn("K1",-3);c.pump(100)
        c.fm1_tap("SAVE");c.pump(7000)
        self.assertTrue(switched)
        # The backup read, then the saved project's read for the v3 record;
        # the fresh settings then see the other pack and nothing is written.
        self.assertEqual(len(c.card.reads),reads+2)
        self.assertEqual(len(c.card.writes),writes)
        self.assertEqual(c.card.samples,before)
        self.assertFalse(c.card.session)

    def test_late_knob_save_settings_reply_cannot_reopen_after_cancel(self):
        settings=[240,0,32,41,1,99,73,247]
        for stage in (1,2,3):
            for interruption in ("project", "clock", "timeout"):
                with self.subTest(stage=stage,interruption=interruption):
                    c=self.rig()
                    answer=c.card.answer
                    seen=0
                    held=[]
                    def delay(msg,answer=answer,c=c,stage=stage,held=held):
                        nonlocal seen
                        result=answer(msg)
                        if msg==settings:
                            seen+=1
                            if seen==stage:
                                held.extend(c.rhythm.receive(msg) if result is None else result)
                                return []
                        return result
                    c.card.answer=delay
                    start=len(c.hub_log);before=dict(c.card.samples)
                    c.fm1_tap("SAVE")
                    for _ in range(1000):
                        c.pump(10)
                        if held:break
                    self.assertTrue(held)
                    self.assertEqual(c.fm1_value("direct_job"),10)
                    if interruption=="project":c._hub_in([0xcf,6])
                    elif interruption=="clock":c._hub_in([0xf8])
                    c.pump(4400 if interruption=="timeout" else 60)
                    self.assertEqual(c.fm1_value("direct_job"),0)
                    for reply in held:c._hub_in(reply)
                    if interruption=="clock":c._hub_in([0xfc])
                    c.pump(500)
                    commands=[m for _,way,m in c.hub_log[start:] if way=="F->R"]
                    self.assertFalse([m for m in commands if m[:8]==FILES+[1] and m[19]==1])
                    self.assertEqual(c.card.writes,[])
                    self.assertEqual(c.card.samples,before)
                    self.assertFalse(c.card.session)
                    c.close()

    def test_project_change_after_write_open_before_header_never_writes(self):
        c=self.rig()
        answer=c.card.answer
        opened=0
        held=[]
        def delay_open(msg):
            nonlocal opened
            replies=answer(msg)
            if msg[:8]==FILES+[64]:
                opened+=1
                if opened==7:  # PCM, project list/read/relist, fresh PCM, saved project (v3 CRC), write OPEN
                    held.extend(replies or [])
                    return []
            return replies
        c.card.answer=delay_open
        before=dict(c.card.samples)
        c.fm1_tap("SAVE")
        for _ in range(1000):
            c.pump(10)
            if held:break
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("direct_job"),11)
        start=len(c.hub_log)
        c._hub_in([0xcf,6]);c.pump(20)
        for reply in held:c._hub_in(reply)
        c.pump(1000)
        sent=[m for _,way,m in c.hub_log[start:] if way=="F->R"]
        self.assertFalse([m for m in sent if m[:8]==FILES+[1] and m[19]==1])
        self.assertEqual(c.card.writes,[])
        self.assertEqual(c.card.samples,before)
        self.assertFalse(c.card.session)
        self.assertEqual(c.fm1_value("direct_job"),0)

    def test_external_clock_before_preflight_open_ack_sends_no_list(self):
        self.guard_preflight_open(1, ((0xfa, False, False), (0xfb, False, False),
                                      (0xf8, False, False), (0xf8, True, False),
                                      (0xfa, False, True)))

    def test_short_rhythm_pulse_retires_unopened_write(self):
        self.guard_preflight_open(7, ((0xfa, False, True),))   # the write OPEN, after the saved-project read

    def test_short_rhythm_pulse_preserves_already_started_write(self):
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
        for _ in range(150):
            c.pump(80)
            if held:
                break
        self.assertTrue(held, c.hub_log_text(30))
        self.assertTrue(c.card.session)
        c.card.answer = answer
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
        self.assertEqual(c.fm1_value("bp_ready"), 2)
        self.assertRegex(c.card.written[0][1], r"^\d\d_CB Knobs 06-0001\.wav$")
        c.close()

    def guard_preflight_open(self, nth, cases):
        prefix = FILES
        for status, stopped, pulse in cases:
            with self.subTest(status=status, stopped=stopped, pulse=pulse):
                c = self.rig()
                before = dict(c.card.samples)
                cutoff = [m[2] for _, way, m in c.hub_log
                          if way == "F->R" and len(m) == 3 and m[0] & 0xf0 == 0xb0 and m[1] == 27][-1]
                if stopped:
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
                for _ in range(150):
                    c.pump(80)
                    if held:
                        break
                self.assertTrue(held, c.hub_log_text(30))
                self.assertTrue(c.card.session)
                self.assertEqual(c.fm1_value("direct_job"), 10 if nth == 1 else 11)
                c.card.answer = answer
                start = len(c.hub_log)
                c._hub_in([status])
                if pulse:
                    c._hub_in([0xfc])  # same USB drain, before the retired OPEN ACK
                for packet in held:
                    c._hub_in(packet)
                c.pump(100)
                sent = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
                if stopped:
                    self.assertTrue(any(m[:8] == prefix + [11] for m in sent))
                    c.pump(7000)
                else:
                    self.assertFalse(any(m[:8] in (prefix + [11], prefix + [1]) for m in sent), sent)
                    self.assertEqual(sent.count(prefix + [65, 247]), 1)
                    self.assertFalse(c.card.session)
                    self.assertEqual(c.fm1_value("direct_job"), 0)
                    self.assertEqual(c.card.writes, [])
                    self.assertEqual(c.card.samples, before)
                    self.assertEqual(c.fm1_value("bp_ready"), 2)
                    c.pump(1000)
                    self.assertEqual(c.card.writes, [])
                    if not pulse:
                        c._hub_in([0xfc]); c.pump(50)
                    c._hub_in([0xf8]); c.pump(50)
                    c.fm1_tap("SAVE"); c.pump(7000)
                self.assertEqual(self.verify(c, before), cutoff)
                c.close()

    def test_external_start_before_backup_open_ack_sends_no_read(self):
        self.guard_backup_open(False)

    def test_short_rhythm_pulse_retires_backup_open(self):
        self.guard_backup_open(True)

    def guard_backup_open(self, pulse):
        c = self.rig()
        prefix = [240, 0, 32, 41, 1, 99, 3]
        for _ in range(2):
            c.fm1_tap("SAVE"); c.pump(7000)
        self.assertEqual(len(c.card.written), 2)
        c.fm1_turn("K1", -3); c.pump(100)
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
        for _ in range(150):
            c.pump(80)
            if held:
                break
        self.assertTrue(held, c.hub_log_text(30))
        self.assertEqual(c.fm1_value("direct_job"), 9)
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
        self.assertEqual(c.fm1_value("bp_ready"), 2)
        c.pump(1000)
        self.assertEqual(c.card.samples, before)
        if not pulse:
            c._hub_in([0xfc]); c.pump(50)
        c._hub_in([0xf8]); c.pump(50)
        c.fm1_tap("SAVE"); c.pump(7000)
        self.assertEqual(len(c.card.written), 3)
        self.assertRegex(c.card.written[-1][1], r"^\d\d_CB Knobs 06-0003\.wav$")
        self.assertEqual(c.fm1_value("bp_ready"), 2)

    def test_local_play_after_home_preserves_knob_save(self):
        for stage in ("directory", "write header", "backup verification"):
            with self.subTest(stage=stage):
                c = self.rig()
                if stage == "backup verification":
                    for _ in range(2):
                        c.fm1_tap("SAVE"); c.pump(7000)
                    self.assertEqual(len(c.card.written), 2)
                    c.fm1_turn("K1", -3); c.pump(100)
                before = len(c.card.written)
                neighbors = {k: v for k, v in c.card.samples.items() if "CB Knobs" not in v[0]}
                answer = c.card.answer
                held = []

                def delay(msg, stage=stage, answer=answer, held=held):
                    replies = answer(msg)
                    match = ((stage == "directory" and msg[:8] == FILES + [11]) or
                             (len(msg) >= 20 and msg[:8] == FILES + [1] and
                              ((stage == "write header" and msg[19] == 1) or
                               (stage == "backup verification" and msg[19] == 2))))
                    if not held and match and replies:
                        held.extend(replies)
                        return []
                    return replies

                c.card.answer = delay
                c.fm1_tap("SAVE")
                for _ in range(150):
                    c.pump(80)
                    if held:
                        break
                self.assertTrue(held, c.hub_log_text(30))
                job = c.fm1_value("direct_job")
                self.assertIn(job, (9, 10, 11))
                self.assertTrue(c.card.session)
                c.fm1_tap("HOME"); c.pump(30)
                self.assertEqual(c.fm1_value("cb_page"), 0)
                self.assertEqual(c.fm1_value("direct_job"), job)
                start = len(c.hub_log)
                writes = len(c.card.writes)
                c.fm1_tap("PLAY"); c.pump(100)
                sent = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
                self.assertNotIn([0xfa], sent)
                self.assertNotIn(FILES + [65, 247], sent)
                self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
                self.assertEqual(c.fm1_value("direct_job"), job)
                self.assertTrue(c.card.session)
                self.assertEqual(len(c.card.writes), writes)
                c.card.answer = answer
                for packet in held:
                    c._hub_in(packet)
                c.pump(7000)
                self.assertEqual(len(c.card.written), before + 1, c.hub_log_text(40))
                slot, name, valid = c.card.written[-1]
                self.assertTrue(valid)
                self.assertRegex(name, r"^\d\d_CB Knobs 06-000[13]\.wav$")
                self.assertEqual(c.card.samples[slot][1][36:40], b"cbks")
                self.assertEqual({k: c.card.samples[k] for k in neighbors}, neighbors)
                self.assertEqual(c.fm1_value("direct_job"), 0)
                self.assertFalse(any(m == [0xfa] for _, way, m in c.hub_log[start:] if way == "F->R"))
                c.fm1_tap("PLAY"); c.pump(100)
                self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
                c.fm1_tap("PLAY"); c.pump(100)

    def test_late_project_change_cannot_retarget_name(self):
        c = self.rig()
        original = dict(c.card.samples)
        answer = c.card.answer
        switched = []

        def during_crc(msg):
            replies = answer(msg)
            if msg[:8] == FILES + [3] and not switched:
                switched.append(True)
                return [[0xCF, 6], *replies]
            return replies

        c.card.answer = during_crc
        c.fm1_tap("SAVE")
        c.pump(7000)
        self.assertTrue(switched)
        self.verify(c, original,readback=False)

    @staticmethod
    def room(c, budget):
        result = c.fm1_cmd(f"usbh room {budget}", lambda t: t.startswith(("ok", "fail")))
        if result[-1] != "ok":
            raise AssertionError(result)

    def stall_header(self, c, budget):
        answer = c.card.answer
        stalled = []

        def stall(msg):
            replies = answer(msg)
            if msg[:8] == FILES + [1] and msg[19] == 1:
                c.card.answer = answer
                self.room(c, budget)
                stalled.append(True)
            return replies

        c.card.answer = stall
        return stalled

    def test_short_stall_resumes(self):
        c = self.rig()
        original = dict(c.card.samples)
        stalled=self.stall_header(c, 0)
        c.fm1_tap("SAVE")
        for _ in range(150):
            c.pump(50)
            if stalled:break
        self.assertTrue(stalled)
        self.assertEqual(c.fm1_value("direct_job"), 11)
        self.room(c, -1)
        c.pump(4000)
        self.assertLess(self.verify(c, original), 127)

    def test_stall_times_out_then_saves_same_edits(self):
        for budget in (0, 24):
            with self.subTest(budget=budget):
                self.check_stall(budget)

    def check_stall(self, budget):
        c = self.rig()
        original = dict(c.card.samples)
        pages = c.fm1_value("track_pages_used")
        cutoff = [m[2] for _, way, m in c.hub_log
                  if way == "F->R" and len(m) == 3 and m[0] & 0xF0 == 0xB0 and m[1] == 27][-1]
        deliver = c._hub_out
        aborted = []

        def resync(data):
            if c._hub_sysex and data[0] == 0xF0:
                aborted.append(bytes(c._hub_sysex))
                c._hub_sysex = []
            deliver(data)

        c._hub_out = resync
        stalled=self.stall_header(c, budget)
        start = len(c.hub_log)
        c.fm1_tap("SAVE")
        for _ in range(150):
            c.pump(50)
            if stalled:break
        self.assertTrue(stalled)
        c.pump(100)
        self.assertEqual(c.fm1_value("direct_job"), 11)
        self.assertGreater(c.fm1_value("track_pages_used"), pages)
        self.assertEqual(bool(c._hub_sysex), budget > 0)
        c.pump(2500)
        c._hub_in(FILES + [4] + [0]*8 + [5, 7, 2, 0xF7])
        c.pump(2500)
        self.assertEqual(c.fm1_value("direct_connected"), 1)
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        self.assertEqual(c.card.written, [])
        self.assertFalse(any(m[:8] == FILES + [7] for _, way, m in c.hub_log[start:] if way == "F->R"))
        self.room(c, -1)
        c.pump(700)
        self.assertFalse(c.card.session)
        self.assertEqual(bool(aborted), budget > 0)
        c.fm1_tap("SAVE")
        self.finish_save(c)
        self.assertEqual(self.verify(c, original), cutoff)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)


if __name__ == "__main__":
    unittest.main()
