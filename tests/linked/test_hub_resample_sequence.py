"""Assigned Resample phrases on the compiled no-bridge hub (#967)."""
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import CARD
from rhythm_card import FILE, wav
from test_hub_track8_ownership import text_hash


def many_notes_file():
    # A one-shot trigger every step; the long stored gates must not exhaust
    # the six synth voice slots. All notes use one pitch, strictly a gate test.
    body = bytearray(b"CBP1" + bytes([2, 8]) + struct.pack("<H", 1))
    for r in range(14):
        if r == 1:
            body += struct.pack("<BH", 1, 8)
            body += b"".join(bytes([s, 53, 96, 255]) for s in range(8))
        else:
            body += struct.pack("<BH", 1, 0)
    rack = bytearray(88)
    rack[11] = 2  # primary WTS
    rack[22] = 3  # assigned Resample
    body += rack
    wave = (b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 48000, 96000, 2, 16)
            + b"cbpt" + struct.pack("<I", len(body)) + body + bytes(len(body) & 1)
            + b"data" + struct.pack("<I", 4800) + bytes(4800))
    return b"RIFF" + struct.pack("<I", len(wave)) + wave


class HubResampleSequence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def rig(self, files=None, hold_slot=None, held=None):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        c.card.samples.update(files or {})
        if hold_slot is not None:
            answer = c.card.answer
            prefix = [0xf0, *FILE]
            def delay(msg):
                replies = answer(msg)
                if msg[:8] == prefix + [1] and msg[18] == hold_slot:
                    held.extend(r for r in replies or [] if r[:8] == prefix + [3])
                    return [r for r in replies or [] if r[:8] != prefix + [3]]
                return replies
            c.card.answer = delay
        c.pump(1500)
        c.to_bridge("rhythm", [0xcf, 5])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap(2)
        c.pump(3000)
        if c.fm1_value("track_kind3") != 3:
            c.fm1_turn("SELECT", 1)
            c.pump(100)
            c.fm1_tap("SEL")
            c.pump(150)
        self.assertEqual(c.fm1_value("track_kind3"), 3)
        self.assertEqual(c.fm1_value("cb_page"), 6)
        self.assertEqual(c.fm1_value("take_slot"), 0)
        return c

    def capture(self, c, key=0, duration=350):
        c.fm1_tap("ENV")
        c.pump(70)
        c.fm1_key(key, 100)
        c.pump(duration)
        c.fm1_key(key, 0)
        c.fm1_tap("ENV")
        c.pump(100)
        self.assertGreater(c.fm1_value("take_frames"), 100)
        self.assertGreater(c.fm1_value("take_pcm_peak"), 100)
        return c.fm1_value("take_frames"), c.fm1_value("take_pcm_hash")

    @staticmethod
    def ticks(c, n):
        for _ in range(n):
            c._hub_in([0xf8])
            c.pump(20)

    def test_capture_record_replay_save_and_recall_assigned_sequence(self):
        c = self.rig()
        take = self.capture(c)
        c.fm1_tap("REC")
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_rec"), 1)
        c.fm1_tap("ENV")  # sampling while armed must not replace the take
        c.pump(100)
        self.assertEqual((c.fm1_value("take_frames"), c.fm1_value("take_pcm_hash")), take)
        c._hub_in([0xfa])
        c.pump(50)
        c.fm1_key(0, 96)
        c.pump(50)
        self.ticks(c, 12)
        c.fm1_key(0, 0)
        c.pump(50)
        c.rhythm_pad(24)
        self.ticks(c, 6)
        c.rhythm_pad(24, 0)
        c.pump(50)
        c._hub_in([0xfc])
        c.pump(4000)  # low-pitched one-shot tail ends naturally
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        self.assertEqual(c.fm1_value("hub_part_gate"), 12)
        self.assertEqual(c.fm1_value("take_playing"), 0)
        self.assertEqual((c.fm1_value("take_frames"), c.fm1_value("take_pcm_hash")), take)
        self.assertEqual(c.card.writes, [])
        before = c.fm1_value("hub_part_plays")
        c._hub_in([0xfa]); self.ticks(c, 1)
        self.assertEqual(c.fm1_value("hub_part_plays"), before+1)
        self.assertEqual(c.fm1_value("take_playing"), 1, "actual local PCM player is running")
        self.assertGreater(c.fm1_value("take_position"), 0)
        c._hub_in([0xfc]); c.pump(1000)
        c.rhythm_tap(9)
        c.pump(120)
        self.assertEqual(c.fm1_value("cb_page"), 10)
        self.assertEqual(c.fm1_value("take_slot"), 0)
        c.fm1_key(5, 96)
        c.pump(50)
        self.assertEqual(c.fm1_value("take_playing"), 1, "roll plays the take, not WTS")
        c.fm1_key(5, 0)
        c.pump(1000)
        c.fm1_tap("SAVE")  # roll saves notes, not sample audio
        c.pump(3500)
        self.assertEqual(len(c.card.written), 1, c.hub_log_text())
        self.assertIn("CB Parts", c.card.written[0][1])
        self.assertTrue(c.card.written[0][2])
        c.rhythm_tap(8)
        c.pump(100)
        self.assertEqual(c.fm1_value("cb_page"), 6)
        self.assertEqual((c.fm1_value("take_frames"), c.fm1_value("take_pcm_hash")), take)
        # Audio-page SAVE is the distinct explicit WAV operation.
        c.fm1_tap("SAVE")
        c.pump(700)
        self.assertEqual(c.fm1_value("take_phase"), 2)
        c.fm1_tap("SAVE")
        c.pump(5000)
        self.assertEqual(len(c.card.written), 2)
        wav_slot, name, verified = c.card.written[1]
        self.assertIn("CB Take", name)
        self.assertTrue(verified)
        again = self.rig(c.card.samples)
        self.assertEqual(again.fm1_value("hub_part_notes"), 2)
        self.assertEqual(again.fm1_value("track_kind3"), 3)
        self.assertEqual(again.fm1_value("take_frames"), 0, "no guessed sample on a fresh rig")
        # The owner chooses the actual saved WAV from the pack and copies its full region.
        again.fm1_tap("EDIT"); again.pump(600)
        self.assertEqual(again.fm1_value("cb_page"), 2)
        again.fm1_tap("SEL"); again.pump(600)
        self.assertEqual(again.fm1_value("cb_page"), 3)
        index = sorted(again.card.samples).index(wav_slot)
        again.fm1_turn("SELECT", index); again.pump(500)
        again.fm1_tap("SEL"); again.pump(1000)
        self.assertEqual(again.fm1_value("cb_page"), 7)
        again.fm1_tap("SEL"); again.pump(1600)
        self.assertEqual(again.fm1_value("cb_page"), 6)
        self.assertGreater(again.fm1_value("take_pcm_peak"), 100)
        self.assertLessEqual(abs(again.fm1_value("take_frames")-take[0]), 2)
        again._hub_in([0xfa]); self.ticks(again, 1)
        self.assertEqual(again.fm1_value("take_playing"), 1)
        again._hub_in([0xfc]); again.pump(600)
        again.rhythm_tap(9)
        again.pump(100)
        self.assertEqual(again.fm1_value("cb_page"), 10)
        self.assertEqual(again.card.writes, [])

    def save_bound_take(self, duration=350):
        c = self.rig()
        frames, _ = self.capture(c, duration=duration)
        c.fm1_tap("REC"); c.pump(100)
        c._hub_in([0xfa]); c.pump(50)
        c.fm1_key(5, 96); c.pump(50)
        self.ticks(c, 8)
        c.fm1_key(5, 0); c.pump(50)
        c._hub_in([0xfc]); c.pump(1000)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        c.fm1_tap("SAVE"); c.pump(700)
        self.assertEqual(c.fm1_value("take_phase"), 2)
        c.fm1_tap("SAVE"); c.pump(5000)
        self.assertEqual(len(c.card.written), 1)
        slot, name, verified = c.card.written[0]
        self.assertIn("CB Take", name)
        self.assertTrue(verified)
        c.rhythm_tap(9); c.pump(150)
        c.fm1_tap("SAVE"); c.pump(3500)
        self.assertEqual(len(c.card.written), 2)
        self.assertIn("CB Parts", c.card.written[1][1])
        self.assertTrue(c.card.written[1][2])
        return c, slot, frames

    def test_parts_save_checks_take_larger_than_parts_file_limit(self):
        c, slot, _ = self.save_bound_take(duration=1000)
        self.assertGreater(len(c.card.samples[slot][1]), 65535)
        start = len(c.hub_log)
        c.fm1_tap("SAVE"); c.pump(6500)
        self.assertTrue(any(m[:8] == [0xf0, *FILE, 1] and m[18] == slot
                            for _, way, m in c.hub_log[start:] if way == "F->R"))
        self.assertEqual(len(c.card.written), 3)
        self.assertTrue(c.card.written[-1][2])

    def test_parts_save_checks_other_assigned_lane_even_when_not_open(self):
        source, slot, _ = self.save_bound_take()
        parts_slot, _, _ = source.card.written[-1]
        files = dict(source.card.samples)
        _, data = files[slot]
        other_slot = next(i for i in range(128) if i not in files)
        other = data[:-1] + bytes([data[-1] ^ 1])
        other_name = f"{other_slot:02}_CB Take 99.wav"
        files[other_slot] = (other_name, other)
        parts_name, parts = files[parts_slot]
        payload_end = 44 + struct.unpack_from("<I", parts, 40)[0]
        refs = payload_end - 48
        rack = refs - 88
        parts = bytearray(parts)
        self.assertTrue(parts[49] & 32)
        parts[rack + 33] = 3  # Track 4 assigned Resample
        parts[refs+8:refs+16] = bytes([other_slot+1]) + len(other).to_bytes(3, "little") + struct.pack("<I", zlib.crc32(other))
        files[parts_slot] = (parts_name, bytes(parts))
        c = self.rig(files); c.pump(5000)
        self.assertEqual(c.fm1_value("track_kind4"), 3)
        self.assertGreater(c.fm1_value("take_frames"), 0)
        c.card.samples[other_slot] = (other_name, data)
        c.rhythm_tap(9); c.pump(150)
        before = dict(c.card.samples)
        c.fm1_tap("SAVE"); c.pump(6500)
        self.assertEqual(c.card.writes, [])
        self.assertEqual(c.card.samples, before)
        c.card.samples[other_slot] = (other_name, other)
        c.fm1_tap("SAVE"); c.pump(6500)
        self.assertEqual(len(c.card.written), 1)
        self.assertTrue(c.card.written[-1][2])

    def test_parts_save_refuses_changed_or_missing_bound_take(self):
        for changed in (True, False):
            with self.subTest(changed=changed):
                c, slot, frames = self.save_bound_take()
                name, data = c.card.samples[slot]
                if changed:
                    c.card.samples[slot] = (name, data[:44] + bytes(len(data)-44))
                else:
                    del c.card.samples[slot]
                before = dict(c.card.samples)
                writes = len(c.card.writes)
                pcm = c.fm1_value("take_pcm_hash")
                c.fm1_tap("SAVE"); c.pump(6000)
                self.assertEqual(c.card.writes[writes:], [])
                self.assertEqual(c.card.samples, before)
                self.assertEqual(c.fm1_value("hub_part_notes"), 1)
                self.assertEqual(c.fm1_value("take_frames"), frames)
                self.assertEqual(c.fm1_value("take_pcm_hash"), pcm)
                self.assertEqual(c.fm1_value("direct_job"), 0)
                self.assertFalse(c.card.session)
                # A corrected file is not an implicit retry.
                c.card.samples[slot] = (name, data)
                c.pump(1000)
                self.assertEqual(len(c.card.writes), writes)
                c.fm1_tap("SAVE"); c.pump(6000)
                self.assertEqual(len(c.card.written), 3)
                self.assertTrue(c.card.written[-1][2])
                c.close()

    def test_parts_save_take_read_interruption_cannot_write_after_late_footer(self):
        prefix = [0xf0, *FILE]
        for interrupt in ("clock", "project", "timeout", "pack"):
            with self.subTest(interrupt=interrupt):
                c, slot, _ = self.save_bound_take()
                before = dict(c.card.samples)
                writes = len(c.card.writes)
                held = []
                answer = c.card.answer

                def delay(msg, answer=answer, slot=slot, held=held):
                    replies = answer(msg)
                    if msg[:8] == prefix + [1] and msg[18] == slot and not held:
                        held.extend(r for r in replies or [] if r[:8] == prefix + [3])
                        return [r for r in replies or [] if r[:8] != prefix + [3]]
                    return replies

                c.card.answer = delay
                c.fm1_tap("SAVE")
                for _ in range(80):
                    c.pump(80)
                    if held:
                        break
                self.assertTrue(held, c.hub_log_text(20))
                c.card.answer = answer
                if interrupt == "clock":
                    c._hub_in([0xfa]); c._hub_in([0xfc])
                elif interrupt == "project":
                    c._hub_in([0xcf, 6])
                elif interrupt == "timeout":
                    c.pump(4500)
                else:
                    # The old addressed pack remains accessible. Only a
                    # fresh settings request can discover the silent change.
                    c.rhythm.pack = 8
                for packet in held:
                    c._hub_in(packet)
                c.pump(5500)
                self.assertEqual(c.card.writes[writes:], [])
                self.assertEqual(c.card.samples, before)
                self.assertEqual(c.fm1_value("direct_job"), 0)
                self.assertFalse(c.card.session)
                c.close()

    def test_saved_take_recalls_without_manual_file_browser(self):
        c, _, frames = self.save_bound_take()
        again = self.rig(c.card.samples)
        again.pump(5000)
        self.assertEqual(again.fm1_value("cb_page"), 6)
        self.assertGreater(again.fm1_value("take_pcm_peak"), 100)
        self.assertLessEqual(abs(again.fm1_value("take_frames")-frames), 2)
        self.assertEqual(again.fm1_value("take_playing"), 0)
        self.assertEqual(again.fm1_value("hub_part_notes"), 1)
        again._hub_in([0xfa]); self.ticks(again, 1)
        self.assertEqual(again.fm1_value("take_playing"), 1)
        again._hub_in([0xfc]); again.pump(100)
        self.assertEqual(again.card.writes, [])

    def test_new_project_save_defaults_to_new_wav_preserving_both_a_generations(self):
        c, a_slot, a_frames = self.save_bound_take()
        a_wav = c.card.samples[a_slot]
        # Two saved generations both refer to the original take.
        c.fm1_tap("SAVE"); c.pump(3500)
        originals = dict(c.card.samples)
        generations = [i for i, (name, _) in originals.items() if "CB Parts" in name]
        self.assertEqual(len(generations), 2)
        written = len(c.card.written)
        c.to_bridge("rhythm", [0xcf, 6]); c.pump(4500)
        self.assertEqual(c.fm1_value("track_kind3"), 0)
        c.rhythm_tap(8); c.rhythm_tap(2); c.pump(700)
        c.fm1_turn("SELECT", 1); c.pump(100); c.fm1_tap("SEL"); c.pump(150)
        self.assertEqual(c.fm1_value("track_kind3"), 3)
        b_frames, _ = self.capture(c, key=5, duration=190)
        self.assertNotEqual(a_frames, b_frames)

        # No SEL turn, and no Parts SAVE for B. A is still the only saved song.
        c.fm1_tap("SAVE"); c.pump(700)
        self.assertEqual(c.fm1_value("take_phase"), 2)
        c.fm1_tap("SAVE"); c.pump(5000)
        self.assertEqual(len(c.card.written), written+1)
        b_slot, b_name, verified = c.card.written[-1]
        self.assertTrue(verified)
        self.assertIn("CB Take", b_name)
        self.assertNotEqual(b_slot, a_slot, "ordinary SAVE must not overwrite A's bound WAV")
        self.assertEqual(c.card.samples[a_slot], a_wav)
        self.assertNotEqual(c.card.samples[b_slot][1], a_wav[1])
        self.assertTrue(all(c.card.samples[i] == item for i, item in originals.items()))

        # Both generations remain independently playable if the other is lost.
        for keep in generations:
            files = {i: item for i, item in c.card.samples.items() if i not in generations or i == keep}
            again = self.rig(files); again.pump(5000)
            self.assertEqual(again.fm1_value("hub_part_notes"), 1)
            self.assertLessEqual(abs(again.fm1_value("take_frames")-a_frames), 2)
            self.assertGreater(again.fm1_value("take_pcm_peak"), 100)
            again._hub_in([0xfa]); self.ticks(again, 1)
            self.assertEqual(again.fm1_value("take_playing"), 1)
            again._hub_in([0xfc]); again.pump(100)
            self.assertEqual(again.card.writes, [])

    def test_assigned_full_pack_requires_explicit_replacement_choice(self):
        c, a_slot, _ = self.save_bound_take()
        c.rhythm_tap(8); c.pump(100)
        self.capture(c, key=5, duration=190)
        # Fill only the stand-in card, using existing bytes as tiny placeholders.
        for i in range(128):
            if i not in c.card.samples:
                c.card.samples[i] = (f"{i:02}_Occupied.wav", c.card.samples[a_slot][1][:44])
        before = dict(c.card.samples)
        count = len(c.card.written)
        c.fm1_tap("SAVE"); c.pump(1000)
        self.assertEqual(c.fm1_value("take_phase"), 2)
        c.fm1_tap("SAVE"); c.pump(5000)
        self.assertEqual(len(c.card.written), count, "no default destructive choice on a full pack")
        self.assertEqual(c.card.samples, before)
        self.assertEqual(c.fm1_value("take_phase"), 2)
        # Explicitly turn SELECT to the existing own take, then SAVE replaces it.
        c.fm1_turn("SELECT", 1); c.pump(100)
        c.fm1_tap("SAVE"); c.pump(5000)
        self.assertEqual(len(c.card.written), count+1)
        self.assertEqual(c.card.written[-1][0], a_slot)
        self.assertTrue(c.card.written[-1][2])
        self.assertNotEqual(c.card.samples[a_slot][1], before[a_slot][1])
        self.assertTrue(all(c.card.samples[i] == item for i, item in before.items() if i != a_slot))

    def test_local_redo_never_inherits_an_assigned_take_default(self):
        c, a_slot, _ = self.save_bound_take()
        original = c.card.samples[a_slot]
        c.rhythm_tap(8); c.rhythm_tap(1); c.pump(200)
        c.fm1_tap("HOME"); c.fm1_tap("SEL")
        c.fm1_turn("SELECT", 2); c.pump(100); c.fm1_tap("SEL"); c.pump(150)
        self.assertEqual(c.fm1_value("cb_page"), 6)
        self.assertEqual(c.fm1_value("take_slot"), 6)

        def local_capture(key):
            c.fm1_tap("REC"); c.fm1_key(key, 100); c.pump(180)
            c.fm1_key(key, 0); c.fm1_tap("REC"); c.pump(150)
            self.assertGreater(c.fm1_value("take_frames"), 100)
            c.fm1_tap("SAVE"); c.pump(700)
            self.assertEqual(c.fm1_value("take_phase"), 2)

        local_capture(3)
        self.assertEqual(c.fm1_value("take_pick"), 0)
        c.fm1_tap("SAVE"); c.pump(5000)
        local_slot, _, verified = c.card.written[-1]
        self.assertTrue(verified)
        self.assertNotEqual(local_slot, a_slot)
        self.assertEqual(c.card.samples[a_slot], original)
        local_before = c.card.samples[local_slot]

        # A new local capture retains the established native-pad redo shortcut.
        local_capture(7)
        self.assertNotEqual(c.fm1_value("take_pick"), 0)
        c.fm1_tap("SAVE"); c.pump(5000)
        self.assertEqual(c.card.written[-1][0], local_slot)
        self.assertNotEqual(c.card.samples[local_slot], local_before)
        self.assertEqual(c.card.samples[a_slot], original)

        # An open local overwrite chooser must not transfer to an assigned lane.
        local_capture(9)
        before = dict(c.card.samples)
        count = len(c.card.written)
        c.rhythm_tap(8); c.rhythm_tap(2); c.pump(200)
        self.assertEqual(c.fm1_value("take_slot"), 0)
        c.fm1_tap("SAVE"); c.pump(1500)
        self.assertEqual(c.card.samples, before)
        self.assertEqual(len(c.card.written), count)

    def test_new_take_number_considers_entire_pack_and_wrap(self):
        for numbers, expected in ((list(range(1, 18)), 18),
                                  (list(range(84, 100)) + [1, 2, 5], 3)):
            with self.subTest(numbers=numbers):
                empty = len(numbers)+2
                files = {i+2: (f"{i+2:02}_CB Take {num:02}.wav", wav([0]*64))
                         for i, num in enumerate(numbers)}
                c = self.rig(files)
                self.capture(c)
                before = dict(c.card.samples)
                c.fm1_tap("SAVE"); c.pump(1000)
                self.assertEqual(c.fm1_value("take_phase"), 2)
                self.assertEqual(c.fm1_value("take_pick"), 0)
                c.fm1_tap("SAVE"); c.pump(5000)
                self.assertEqual(c.card.written, [(empty, f"{empty:02}_CB Take {expected:02}.wav", True)],
                                 c.hub_log_text())
                self.assertTrue(all(c.card.samples[i] == item for i, item in before.items()))

    def test_late_number_collision_refuses_then_reopen_allocates_next(self):
        files = {i+2: (f"{i+2:02}_CB Take {i+1:02}.wav", wav([0]*64)) for i in range(17)}
        c = self.rig(files)
        self.capture(c)
        c.fm1_tap("SAVE"); c.pump(1000)
        self.assertEqual(c.fm1_value("take_pick"), 0)
        c.card.samples[99] = ("99_CB Take 18.wav", wav([0]*64))
        before = dict(c.card.samples)
        c.fm1_tap("SAVE"); c.pump(1800)
        self.assertEqual(c.card.writes, [])
        self.assertEqual(c.card.samples, before)
        self.assertEqual(c.fm1_value("take_phase"), 0)
        c.fm1_tap("SAVE"); c.pump(1000)
        c.fm1_tap("SAVE"); c.pump(5000)
        self.assertEqual(c.card.written, [(19, "19_CB Take 19.wav", True)])
        self.assertTrue(all(c.card.samples[i] == item for i, item in before.items()))

    def test_all_take_numbers_used_requires_explicit_choice_despite_free_slot(self):
        files = {num+1: (f"{num+1:02}_CB Take {num:02}.wav", wav([0]*64))
                 for num in range(1, 100)}
        c = self.rig(files)
        self.capture(c)
        before = dict(c.card.samples)
        self.assertLess(len(before), 128)
        c.fm1_tap("SAVE"); c.pump(1000)
        self.assertEqual(c.fm1_value("take_phase"), 2)
        self.assertEqual(c.fm1_value("take_pick"), 255, "no unique name can be allocated")
        c.fm1_tap("SAVE"); c.pump(1000)
        self.assertEqual(c.card.writes, [])
        self.assertEqual(c.card.samples, before)
        c.fm1_turn("SELECT", 1); c.pump(100)
        c.fm1_tap("SAVE"); c.pump(5000)
        self.assertEqual(c.card.written, [(2, "02_CB Take 01.wav", True)])
        self.assertTrue(all(c.card.samples[i] == item for i, item in before.items() if i != 2))

    def test_repeat_bound_take_save_verifies_without_duplicate(self):
        c, slot, _ = self.save_bound_take()
        c.rhythm_tap(8); c.pump(100)
        for cold in (False, True):
            with self.subTest(cold=cold):
                current = self.rig(c.card.samples) if cold else c
                current.pump(5000)
                # Full pack is still able to reverify an existing take.
                if cold:
                    for i in range(128):
                        if i not in current.card.samples:
                            current.card.samples[i] = (f"{i:02}_Occupied.wav", wav([0]*64))
                original = dict(current.card.samples)
                writes, reads = len(current.card.writes), len(current.card.reads)
                before = (current.fm1_value("take_frames"), current.fm1_value("take_pcm_hash"))
                current.fm1_tap("SAVE"); current.pump(1000)
                self.assertEqual(current.fm1_value("take_phase"), 2)
                current.fm1_tap("SAVE")
                for _ in range(500):
                    current.pump(10)
                    if current.fm1_value("take_phase") == 0:
                        break
                self.assertEqual(len(current.card.writes), writes, "repeat SAVE is read-only")
                self.assertEqual(current.card.reads[reads:], [(5, 7, slot)])
                self.assertEqual(current.card.samples, original)
                self.assertEqual(current.fm1_value("cb_band_hash"), text_hash("Saved take verified"))
                self.assertEqual((current.fm1_value("take_frames"), current.fm1_value("take_pcm_hash")), before)
                current._hub_in([0xfa]); self.ticks(current, 1)
                self.assertEqual(current.fm1_value("take_playing"), 1)
                current._hub_in([0xfc]); current.pump(1000)

        # New slot remains available on an intentional turn of SELECT.
        c.fm1_tap("SAVE"); c.pump(700)
        c.fm1_turn("SELECT", 1); c.pump(100)
        count = len(c.card.written)
        before = dict(c.card.samples)
        c.fm1_tap("SAVE"); c.pump(5000)
        self.assertEqual(len(c.card.written), count+1)
        self.assertNotEqual(c.card.written[-1][0], slot)
        self.assertTrue(all(c.card.samples[i] == item for i, item in before.items()))

    def test_repeat_bound_save_refuses_bad_reference_without_writing(self):
        c, slot, _ = self.save_bound_take()
        name, audio = c.card.samples[slot]
        for damage in ("missing", "changed", "short", "transport crc"):
            with self.subTest(damage=damage):
                current = self.rig(c.card.samples); current.pump(5000)
                before = (current.fm1_value("take_frames"), current.fm1_value("take_pcm_hash"))
                if damage == "missing":
                    del current.card.samples[slot]
                elif damage == "changed":
                    current.card.samples[slot] = name, audio[:-1] + bytes([audio[-1] ^ 1])
                elif damage == "short":
                    current.card.samples[slot] = name, audio[:-2]
                else:
                    current.card.bad_crc.add((5, 7, slot))
                orig = dict(current.card.samples)
                current.fm1_tap("SAVE"); current.pump(700)
                self.assertEqual(current.fm1_value("take_phase"), 2)
                current.fm1_tap("SAVE"); current.pump(5000)
                self.assertEqual(len(current.card.writes), 0)
                self.assertEqual(current.card.samples, orig)
                self.assertNotEqual(current.fm1_value("cb_band_hash"), text_hash("Saved take verified"))
                self.assertEqual((current.fm1_value("take_frames"), current.fm1_value("take_pcm_hash")), before)

    def test_readonly_reverify_cancels_on_project_clock_timeout_or_disconnect(self):
        source, slot, _ = self.save_bound_take()
        for interrupt in ("project", "clock", "timeout", "unplug"):
            with self.subTest(interrupt=interrupt):
                c = self.rig(source.card.samples); c.pump(5000)
                before = dict(c.card.samples)
                c.fm1_tap("SAVE"); c.pump(700)
                self.assertEqual(c.fm1_value("take_phase"), 2)
                answer = c.card.answer
                hit = False

                def interrupt_read(msg, answer=answer, interrupt=interrupt):
                    nonlocal hit
                    if (not hit and len(msg) == 21 and msg[:8] == [0xf0, *FILE, 1]
                            and msg[18] == slot and msg[19] == 2):
                        hit = True
                        if interrupt == "project":
                            return [[0xcf, 6], *answer(msg)]
                        if interrupt == "clock":
                            return [[0xf8], *answer(msg)]
                        return []
                    return answer(msg)

                c.card.answer = interrupt_read
                c.fm1_tap("SAVE")
                for _ in range(500):
                    c.pump(10)
                    if hit:
                        break
                self.assertTrue(hit)
                if interrupt == "unplug":
                    c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
                    c.pump(100)
                else:
                    c.pump(4400 if interrupt == "timeout" else 300)
                self.assertEqual(c.fm1_value("take_phase"), 0)
                self.assertNotEqual(c.fm1_value("cb_band_hash"), text_hash("Saved take verified"))
                self.assertEqual(c.card.samples, before)
                self.assertEqual(c.card.writes, [])
                if interrupt == "clock":
                    c._hub_in([0xfc]); c.pump(900)
                    self.assertEqual(c.card.writes, [])

    def test_changed_and_missing_saved_take_do_not_guess(self):
        c, slot, _ = self.save_bound_take()
        name, data = c.card.samples[slot]
        for changed in (True, False):
            with self.subTest(changed=changed):
                files = dict(c.card.samples)
                if changed:
                    # same name, same length, valid transport checksum, different PCM
                    files[slot] = (name, data[:44] + bytes(len(data)-44))
                else:
                    del files[slot]
                again = self.rig(files); again.pump(5000)
                self.assertEqual(again.fm1_value("hub_part_notes"), 1)
                self.assertEqual(again.fm1_value("take_frames"), 0)
                again._hub_in([0xfa]); self.ticks(again, 1)
                self.assertEqual(again.fm1_value("take_playing"), 0)
                again._hub_in([0xfc]); again.pump(100)
                self.assertEqual(again.card.writes, [])

    def test_start_cancels_recall_footer_stop_retries(self):
        c, slot, _ = self.save_bound_take()
        held = []
        again = self.rig(c.card.samples, hold_slot=slot, held=held)
        self.assertTrue(held)
        self.assertEqual(again.fm1_value("take_frames"), 0)
        again._hub_in([0xfa])
        for packet in held:
            again._hub_in(packet)
        again.pump(350)
        self.assertEqual(again.fm1_value("take_frames"), 0)
        self.assertFalse(again.card.session)
        self.assertEqual(again.fm1_value("direct_job"), 0)
        n = len(again.card.reads)
        again.pump(900)
        self.assertEqual(len(again.card.reads), n)
        del again.card.answer  # restore ordinary SyntheticCard method
        again._hub_in([0xfc]); again.pump(5000)
        self.assertGreater(again.fm1_value("take_pcm_peak"), 100)
        self.assertEqual(again.fm1_value("take_playing"), 0)
        self.assertEqual(again.card.writes, [])

    def test_malformed_binding_generation_falls_back_to_readable_parts(self):
        c, _, _ = self.save_bound_take()
        _, name, _ = c.card.written[-1]
        valid_slot, (_, valid) = next((i, f) for i, f in c.card.samples.items() if f[0] == name)
        body_size = struct.unpack_from("<I", valid, 40)[0]
        self.assertTrue(valid[49] & 32)
        bad = bytearray(valid)
        struct.pack_into("<H", bad, 50, 2)
        bad[44 + body_size - 48] = 129  # invalid WAV slot+1
        files = dict(c.card.samples)
        empty = next(i for i in range(128) if i not in files)
        files[empty] = (f"{empty:02}_CB Parts 06-0002.wav", bytes(bad))
        again = self.rig(files); again.pump(5000)
        self.assertGreater(again.fm1_value("take_pcm_peak"), 100)
        self.assertEqual(again.fm1_value("hub_part_notes"), 1)
        self.assertEqual(again.card.samples[valid_slot][1], valid)
        self.assertEqual(again.card.writes, [])

    def test_warm_project_switch_does_not_reuse_audio_from_other_project(self):
        c, _, _ = self.save_bound_take()
        c.to_bridge("rhythm", [0xcf, 6]); c.pump(4500)
        self.assertEqual(c.fm1_value("track_kind3"), 0)
        self.assertEqual(c.fm1_value("hub_part_notes"), 0)
        c.to_bridge("rhythm", [0xcf, 5]); c.pump(6000)
        c.rhythm_tap(8); c.rhythm_tap(2); c.pump(3500)
        self.assertEqual(c.fm1_value("track_kind3"), 3)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertGreater(c.fm1_value("take_pcm_peak"), 100)
        self.assertEqual(c.fm1_value("take_playing"), 0)
        self.assertEqual(len(c.card.written), 2)

    def test_user_capture_wins_over_delayed_recall(self):
        c, slot, _ = self.save_bound_take()
        held = []
        again = self.rig(c.card.samples, hold_slot=slot, held=held)
        self.assertTrue(held)
        self.assertEqual(again.fm1_value("take_frames"), 0)
        new = self.capture(again)
        for packet in held:
            again._hub_in(packet)
        again.pump(1000)
        self.assertEqual((again.fm1_value("take_frames"), again.fm1_value("take_pcm_hash")), new)
        self.assertFalse(again.card.session)
        self.assertEqual(again.card.writes, [])

    def test_new_unsaved_capture_does_not_keep_old_binding(self):
        c, _, _ = self.save_bound_take()
        c.rhythm_tap(8); c.pump(150)
        self.capture(c)
        c.rhythm_tap(9); c.pump(150)
        c.fm1_tap("SAVE"); c.pump(5000)
        self.assertEqual(len(c.card.written), 3)
        self.assertIn("CB Parts", c.card.written[-1][1])
        again = self.rig(c.card.samples); again.pump(4500)
        self.assertEqual(again.fm1_value("take_frames"), 0)
        self.assertEqual(again.fm1_value("hub_part_notes"), 1)
        self.assertEqual(again.card.writes, [])

    def test_eight_overlapping_gate_lengths_do_not_drop_one_shot_hits(self):
        c = self.rig({2: ("02_CB Parts 06-0001.wav", many_notes_file())})
        self.assertEqual(c.fm1_value("hub_part_notes"), 8)
        self.capture(c)
        c._hub_in([0xfa]); self.ticks(c, 43)
        self.assertEqual(c.fm1_value("hub_part_plays"), 8)
        self.assertEqual(c.fm1_value("take_playing"), 1)
        c._hub_in([0xfc]); c.pump(100)
        self.assertEqual(c.card.writes, [])
