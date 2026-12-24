"""Assigned Resample phrases on the compiled no-bridge hub (#967)."""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import CARD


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

    def rig(self, files=None):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        c.card.samples.update(files or {})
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

    def capture(self, c):
        c.fm1_tap("ENV")
        c.pump(70)
        c.fm1_key(0, 100)
        c.pump(350)
        c.fm1_key(0, 0)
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

    def test_eight_overlapping_gate_lengths_do_not_drop_one_shot_hits(self):
        c = self.rig({2: ("02_CB Parts 06-0001.wav", many_notes_file())})
        self.assertEqual(c.fm1_value("hub_part_notes"), 8)
        self.capture(c)
        c._hub_in([0xfa]); self.ticks(c, 43)
        self.assertEqual(c.fm1_value("hub_part_plays"), 8)
        self.assertEqual(c.fm1_value("take_playing"), 1)
        c._hub_in([0xfc]); c.pump(100)
        self.assertEqual(c.card.writes, [])
