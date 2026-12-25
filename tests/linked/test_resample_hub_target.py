"""Direct Resample SAVE target and interruption regressions in a synthetic card.
No assertion here proves physical SD overwrite atomicity.
"""
import io
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from rhythm_card import wav
from test_kit_chain import CARD

try:
    import unicorn
except ImportError:
    unicorn = None

FILES = [0xF0, 0, 32, 41, 1, 99, 3]
SETTINGS = [0xF0, 0, 32, 41, 1, 99, 0x49, 0xF7]


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class ResampleHubTarget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def picker(self, files=None):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        c.card.samples.update(files or {})
        c.pump(1500)
        c.fm1_tap("HOME")
        c.fm1_tap("SEL")
        c.fm1_turn("SELECT", 2)
        c.pump(40)
        c.fm1_tap("SEL")
        c.pump(450)
        self.assertEqual(c.fm1_value("cb_page"), 6)
        self.make_take(c)
        return c

    def make_take(self, c, key=7):
        c.fm1_tap("REC")
        c.fm1_key(key, 100)
        c.pump(300)
        c.fm1_key(key, 0)
        c.fm1_tap("REC")
        c.pump(50)
        self.assertGreater(c.fm1_value("take_frames"), 0)
        c.fm1_tap("SAVE")
        c.pump(700)
        self.assertEqual(c.fm1_value("take_phase"), 2)

    def save(self, c, neighbors):
        start = len(c.hub_log)
        count = len(c.card.written)
        reads = len(c.card.reads)
        new_slot = 3 not in c.card.samples
        c.fm1_tap("SAVE")
        c.pump(5000)
        messages = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
        header = next(m for m in messages if m[:8] == FILES + [1] and m[19] == 1)
        self.assertLess(messages.index(SETTINGS), messages.index(header))
        self.assertEqual(header[16:19], [5, 7, 3])
        all_transfers = [m for m in messages if m[:7] == FILES and m[7] in (1, 2, 3, 7)]
        # A New save must read the native project before opening the actual
        # PCM writer. Replacing an already named take skips that scan.
        native = [m for m in all_transfers if m[7] == 1 and m[16:19] == [3,7,5] and m[19] == 2]
        self.assertEqual(len(native), int(new_slot))
        if new_slot:
            self.assertLess(messages.index(native[0]), messages.index(header))
            project_listing = FILES + [11,3,7,2,247]
            self.assertEqual(messages[:messages.index(header)].count(project_listing), 2)
            self.assertIn(SETTINGS, messages[messages.index(native[0])+1:messages.index(header)])
        transfer = [m for m in all_transfers if m not in native]
        # Every PCM write packet must precede the sole read of the same handle.
        # Rename is still last among writes, but not last on the wire.
        self.assertEqual([m[7] for m in transfer][-3:], [3, 7, 1])
        self.assertEqual(sum(m[7] == 1 for m in transfer), 2)
        self.assertGreater(sum(m[7] == 2 for m in transfer), 1)
        self.assertTrue(all(m[16:19] == [5, 7, 3] for m in transfer if m[7] != 7))
        rename, read = transfer[-2:]
        self.assertEqual(rename[8:11], [5, 7, 3])
        self.assertEqual(read[19], 2)
        listing = FILES + [11, 5, 7, 2, 247]
        self.assertIn(listing, messages[messages.index(rename) + 1:messages.index(read)])
        self.assertEqual(c.card.reads[reads:], ([(3,7,5)] if new_slot else []) + [(5,7,3)])
        self.assertEqual(c.card.written[count:], [(3, "03_CB Take 01.wav", True)])
        self.assertEqual(c.fm1_value("take_phase"), 0)
        self.assertTrue({k: v for k, v in c.card.samples.items() if k != 3} == neighbors)
        name, data = c.card.samples[3]
        self.assertEqual(name, "03_CB Take 01.wav")
        with wave.open(io.BytesIO(data), "rb") as w:
            self.assertEqual((w.getframerate(), w.getsampwidth(), w.getnchannels()), (48000, 2, 1))
            pcm = struct.unpack(f"<{w.getnframes()}h", w.readframes(w.getnframes()))
            self.assertGreater(max(map(abs, pcm)), 1000)
        return data

    def test_changed_pack_refuses_write(self):
        c = self.picker()
        c.rhythm.pack = c.card.pack = 8
        c.fm1_tap("SAVE")
        c.pump(1000)
        self.assertEqual(c.card.writes, [])
        self.assertEqual(c.fm1_value("take_phase"), 0)
        self.assertGreater(c.fm1_value("take_frames"), 0)

    def replacement(self):
        c = self.picker()
        neighbors = dict(c.card.samples)
        old = self.save(c, neighbors)
        c.pump(300)
        self.make_take(c, 11)
        self.assertEqual(c.fm1_value("take_pick"), 1)
        return c, neighbors, old

    def test_verified_local_redo_beyond_first_sixteen_choices(self):
        files = {i+3: (f"{i+3:02}_CB Take {i+1:02}.wav", wav([0]*64)) for i in range(17)}
        c = self.picker(files)
        before = dict(c.card.samples)
        self.assertEqual(c.fm1_value("take_pick"), 0)
        c.fm1_tap("SAVE"); c.pump(5000)
        self.assertEqual(c.card.written, [(20, "20_CB Take 18.wav", True)])
        original = c.card.samples[20]
        self.make_take(c, key=11)
        self.assertNotEqual(c.fm1_value("take_pick"), 0, "native redo keeps its verified slot")
        c.fm1_tap("SAVE"); c.pump(5000)
        self.assertEqual(c.card.written, [(20, "20_CB Take 18.wav", True)]*2)
        self.assertNotEqual(c.card.samples[20], original)
        self.assertTrue(all(c.card.samples[i] == item for i, item in before.items()))

    def test_changed_local_redo_number_before_first_save_is_not_overwritten(self):
        for full in (False, True):
            with self.subTest(full=full):
                c = self.picker()
                self.save(c, dict(c.card.samples))
                # The previous local SAVE verified Take 01. Before the
                # next chooser opens, the same slot holds a different take.
                replacement = ("03_CB Take 07.wav", wav([0]*64))
                c.card.samples[3] = replacement
                if full:
                    for i in range(128):
                        if i not in c.card.samples:
                            c.card.samples[i] = (f"{i:02}_Occupied.wav", wav([0]*16))
                before = dict(c.card.samples)
                writes, written = len(c.card.writes), len(c.card.written)
                self.make_take(c, key=11)
                pick = c.fm1_value("take_pick")
                c.fm1_tap("SAVE"); c.pump(5000)
                if full:
                    self.assertEqual(c.card.samples, before, "full pack default must not overwrite")
                    self.assertEqual(pick, 255)
                    self.assertEqual(len(c.card.writes), writes)
                    self.assertEqual(len(c.card.written), written)
                    self.assertEqual(c.card.samples, before)
                    self.assertEqual(c.fm1_value("take_phase"), 2)
                    # A deliberate replacement remains available.
                    c.fm1_turn("SELECT", 1); c.pump(100)
                    c.fm1_tap("SAVE"); c.pump(5000)
                    self.assertEqual(c.card.written[written:], [(3, "03_CB Take 07.wav", True)])
                else:
                    self.assertEqual(c.card.samples[3], replacement, "changed occupant must survive default SAVE")
                    self.assertEqual(pick, 0)
                    self.assertEqual(c.card.written[written:], [(4, "04_CB Take 08.wav", True)])
                    self.assertTrue(all(c.card.samples[i] == item for i, item in before.items()))

    def test_same_slot_replacement(self):
        c, neighbors, old = self.replacement()
        self.assertNotEqual(self.save(c, neighbors), old)

    def test_crc_and_short_upload_refuse_without_rename(self):
        for bad_crc in (False, True):
            with self.subTest(bad_crc=bad_crc):
                c, neighbors, old = self.replacement()
                answer = c.card.answer
                faults = []

                def corrupt(message, faults=faults, answer=answer, bad_crc=bad_crc):
                    msg = list(message)
                    if not faults and msg[:7] == FILES:
                        if bad_crc and msg[7] == 3:
                            msg[-2] ^= 1
                            faults.append(True)
                        elif not bad_crc and msg[7] == 2:
                            del msg[-9:-1]
                            faults.append(True)
                    return answer(msg)

                c.card.answer = corrupt
                c.fm1_tap("SAVE")
                c.pump(5000)
                c.card.answer = answer
                self.assertTrue(faults)
                self.assertEqual(len(c.card.written), 1)
                self.assertEqual(c.card.samples[3][1], old)
                self.assertEqual(c.fm1_value("take_phase"), 0)
                self.assertGreater(c.fm1_value("take_frames"), 0)
                c.pump(300)
                c.fm1_tap("SAVE")
                c.pump(700)
                self.assertNotEqual(self.save(c, neighbors), old)

    @staticmethod
    def room(c, budget):
        result = c.fm1_cmd(f"usbh room {budget}", lambda t: t.startswith(("ok", "fail")))
        if result[-1] != "ok":
            raise AssertionError(result)

    def stall_header(self, c, budget):
        answer = c.card.answer

        def stall(msg):
            replies = answer(msg)
            if msg[:8] == FILES + [1] and msg[19] == 1:
                c.card.answer = answer
                self.room(c, budget)
            return replies

        c.card.answer = stall

    def test_short_stall_resumes(self):
        c = self.picker()
        self.stall_header(c, 0)
        c.fm1_tap("SAVE")
        c.pump(1800)
        self.assertEqual(c.fm1_value("direct_job"), 14)
        self.room(c, -1)
        c.pump(5000)
        self.assertEqual(c.card.written, [(3, "03_CB Take 01.wav", True)])

    def test_stall_times_out_keeps_take_and_retries(self):
        for budget in (0, 24):
            with self.subTest(budget=budget):
                self.check_stall(budget)

    def check_stall(self, budget):
        c, neighbors, old = self.replacement()
        deliver = c._hub_out
        aborted = []

        def resync(data):
            if c._hub_sysex and data[0] == 0xF0:
                aborted.append(bytes(c._hub_sysex))
                c._hub_sysex = []
            deliver(data)

        c._hub_out = resync
        frames = c.fm1_value("take_frames")
        start = len(c.hub_log)
        self.stall_header(c, budget)
        c.fm1_tap("SAVE")
        c.pump(700)
        self.assertEqual(c.fm1_value("direct_job"), 14)
        self.assertEqual(bool(c._hub_sysex), budget > 0)
        c.pump(2500)
        c._hub_in(FILES + [4] + [0]*8 + [5, 7, 3, 0xF7])
        c.pump(2500)
        self.assertEqual(c.fm1_value("direct_connected"), 1)
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.fm1_value("take_frames"), frames)
        self.assertEqual(len(c.card.written), 1)
        self.assertEqual(c.card.samples[3][1], old)
        self.assertFalse(any(m[:8] == FILES + [7] for _, way, m in c.hub_log[start:] if way == "F->R"))
        self.room(c, -1)
        c.pump(700)
        self.assertFalse(c.card.session)
        self.assertEqual(bool(aborted), budget > 0)
        c.fm1_tap("SAVE")
        c.pump(700)
        self.assertNotEqual(self.save(c, neighbors), old)


if __name__ == "__main__":
    unittest.main()
