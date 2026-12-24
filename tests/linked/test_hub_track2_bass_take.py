"""Standalone Track 2 Bass take on a disposable paired test hub (#965)."""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import CARD
from rhythm_card import project
from test_hub_parts_format_compat import part_file


def records(data):
    offset = data.index(b"cbpt")
    size, = struct.unpack_from("<I", data, offset+4)
    body = data[offset+8:offset+8+size]
    assert body[:5] == b"CBP1\x02"
    flags = body[5]
    pos = 8
    result = []
    width = 5 if flags & 4 else 4
    for _ in range(14 + int(bool(flags & 16))):
        bars, count = struct.unpack_from("<BH", body, pos)
        pos += 3
        result.append((bars, [tuple(body[pos+width*i:pos+width*(i+1)]) for i in range(count)]))
        pos += width*count
    return flags, result, body[pos:]


def bass_file(generation, pitch=53):
    # WTS and Bass deliberately use different pitches, without an inactive Fill.
    body = bytearray(b"CBP1" + bytes([2, 16]) + struct.pack("<H", generation))
    body += struct.pack("<BH", 1, 1) + bytes([0, 55, 96, 5])
    body += struct.pack("<BH", 1, 0)*13
    body += struct.pack("<BH", 1, 1) + bytes([0, pitch, 96, 12])
    wave = (b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 48000, 96000, 2, 16)
            + b"cbpt" + struct.pack("<I", len(body)) + body + bytes(len(body) & 1)
            + b"data" + struct.pack("<I", 4800) + bytes(4800))
    return b"RIFF" + struct.pack("<I", len(wave)) + wave


def large_bass_file(generation):
    """Three full note pagesets, including Bass after the 14 old records."""
    body = bytearray(b"CBP1" + bytes([2, 16]) + struct.pack("<H", generation))
    for r in range(15):
        if r in (0, 1, 14):
            body += struct.pack("<BH", 16, 384)
            for j in range(384):
                body += bytes([j % 256, 53 + r % 3, 96, 12])
        else:
            body += struct.pack("<BH", 1, 0)
    wave = (b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 48000, 96000, 2, 16)
            + b"cbpt" + struct.pack("<I", len(body)) + body + bytes(len(body) & 1)
            + b"data" + struct.pack("<I", 4800) + bytes(4800))
    return b"RIFF" + struct.pack("<I", len(wave)) + wave


class HubTrack2BassTake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def rig(self, files=None, bad_crc=()):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        c.card.samples.update(files or {})
        c.card.bad_crc.update(bad_crc)
        c.card.projects[6] = ("Bass B", project("Bass B", CARD.get("slots", ()), CARD.get("volumes", ())))
        c.pump(1500)
        c.to_bridge("rhythm", [0xcf, 5])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap(1)
        c.pump(3300)
        return c

    def pick(self,c,bass=True):
        c.rhythm_tap(8)
        c.rhythm_tap(1)
        c.rhythm_press(1)
        c.pump(500)
        c.rhythm_press(1, False)
        c.pump(100)
        self.assertEqual(c.fm1_value("track_two_picker"), 1)
        c.fm1_turn("SELECT", 1 if bass else -1)
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(100)
        self.assertEqual(c.fm1_value("track_two_bass"), int(bass))

    def record(self,c):
        c.fm1_tap("REC")
        c.pump(100)
        c.rhythm_start()
        c.pump(100)
        c.fm1_key(0, 96)
        c.pump(250)
        c.fm1_key(0, 0)
        c.pump(100)
        c.rhythm_pad(24)
        c.pump(140)
        c.rhythm_pad(24, 0)
        c.pump(100)
        c.rhythm_stop()
        c.pump(200)
        self.assertEqual(c.fm1_value("hub_part_bass_notes"), 2)
        self.assertEqual(c.fm1_value("hub_part_pitch"), 53)
        self.assertEqual(c.rhythm.pattern_writes, [], "Bass is never committed as native WTS")
        self.assertEqual(c.card.writes, [], "recording never writes card")

    def test_separate_take_save_recall_and_switch_project(self):
        old = ("02_CB Parts 06-0001.wav", part_file(2, 1))
        c = self.rig({2: old})
        self.assertEqual(c.fm1_value("hub_part_wts_notes"), 1)
        self.pick(c)
        self.record(c)
        self.assertEqual(c.fm1_value("hub_part_wts_notes"), 1)
        c.fm1_tap("SAVE")
        c.pump(4000)
        self.assertEqual(len(c.card.written), 1, c.hub_log_text())
        self.assertEqual(c.card.samples[2], old)
        slot, _, verified = c.card.written[0]
        self.assertTrue(verified)
        flags, parts, tail = records(c.card.samples[slot][1])
        self.assertTrue(flags & 16)
        self.assertEqual(len(parts), 15)
        self.assertEqual(parts[0][1][0][1], 55)
        self.assertEqual([n[1] for n in parts[14][1]], [53, 29])
        self.assertTrue(tail[-88] == 4, "rack selects Bass")
        again = self.rig(c.card.samples)
        self.assertEqual(again.fm1_value("track_two_bass"), 1)
        self.assertEqual(again.fm1_value("hub_part_bass_notes"), 2)
        self.assertEqual(again.fm1_value("hub_part_wts_notes"), 1)
        self.assertEqual(again.fm1_value("hub_part_pitch"), 53)
        self.pick(again, False)
        self.assertEqual(again.fm1_value("hub_part_pitch"), 55)
        # SAVE while WTS is selected still carries the independent Bass take.
        again.fm1_tap("SAVE")
        again.pump(4000)
        saved_slot, _, verified = again.card.written[-1]
        self.assertTrue(verified)
        flags, parts, tail = records(again.card.samples[saved_slot][1])
        self.assertTrue(flags & 16)
        self.assertEqual(parts[14][1][0][1], 53)
        self.assertEqual(tail[-88], 0)
        cold_wts = self.rig(again.card.samples)
        self.assertEqual(cold_wts.fm1_value("track_two_bass"), 0)
        self.assertEqual(cold_wts.fm1_value("hub_part_pitch"), 55)
        self.pick(cold_wts)
        self.assertEqual(cold_wts.fm1_value("hub_part_pitch"), 53)
        self.assertEqual(cold_wts.card.writes, [])
        self.pick(again)
        self.assertEqual(again.fm1_value("hub_part_pitch"), 53)
        written = list(again.card.writes)
        again.to_bridge("rhythm", [0xcf, 6])
        again.pump(180)
        again.rhythm_tap(8)
        again.rhythm_tap(1)
        again.pump(3300)
        self.assertEqual(again.fm1_value("track_two_bass"), 0)
        self.assertEqual(again.fm1_value("hub_part_bass_notes"), 0)
        self.assertEqual(again.fm1_value("hub_part_wts_notes"), 0)
        self.assertEqual(again.card.writes, written)

    def test_track2_bass_arp_shortcuts_select_only_its_saved_patch(self):
        c = self.rig()
        # A second actual Bass already has its own non-default ARP.
        c.rhythm_tap(8); c.rhythm_tap(2); c.pump(200)
        c.fm1_turn("SELECT", 2); c.pump(100)
        c.fm1_tap("SEL"); c.pump(150)
        self.assertEqual(c.fm1_value("track_kind3"), 4)
        c.fm1_tap("ARP"); c.pump(100)
        c.fm1_turn("SELECT", 1); c.pump(100)
        c.fm1_tap("HOME"); c.pump(100)
        self.assertEqual(c.fm1_value("hub_rack_26"), 1)
        self.pick(c)
        c.fm1_tap("ARP"); c.pump(100)
        self.assertEqual(c.fm1_value("cb_arp_open"), 1, "Track 2 Bass ARP is available")
        c.fm1_turn("SELECT", 2); c.pump(100)
        self.assertEqual(c.fm1_value("cb_arp_mode"), 2)
        self.assertEqual(c.fm1_value("hub_rack_4"), 2)
        self.assertEqual(c.fm1_value("hub_rack_26"), 1, "other Bass lane unaffected")
        c.fm1_key(0, 96); c.rhythm_pad(24); c.pump(100)
        self.assertEqual(c.fm1_value("track_two_bass_keys"), 2)
        # Inspect the DSP's real selected voice target, not only mode/UI state.
        c._hub_in([0xfa]); c._hub_in([0xf8]); c.pump(20)
        self.assertEqual(c.fm1_value("track_two_bass_voice"), 53)
        for _ in range(6):
            c._hub_in([0xf8]); c.pump(20)
        self.assertEqual(c.fm1_value("track_two_bass_voice"), 29)
        c.fm1_key(0, 0); c.rhythm_pad(24, 0); c.pump(100)
        c._hub_in([0xfc]); c.pump(100)
        self.assertEqual(c.fm1_value("track_two_bass_keys"), 0)
        self.assertEqual(c.fm1_value("track_two_bass_voice"), 0)
        c.fm1_tap("HOME"); c.pump(100)
        self.assertEqual(c.fm1_value("cb_arp_open"), 0)
        for button, down in ((14, True), (9, True), (9, False), (14, False)):
            c.rhythm_press(button, down); c.pump(30)
        c.pump(300)
        self.assertIn([0xaf, 92, 1], [m for _, way, m in c.hub_log if way == "R->F"])
        self.assertEqual(c.fm1_value("cb_arp_open"), 1)
        self.assertEqual(c.fm1_value("cb_arp_mode"), 2)
        c.fm1_turn("SELECT", 1); c.pump(100)
        self.assertEqual(c.fm1_value("hub_rack_4"), 3)
        c.fm1_tap("HOME"); c.pump(100)
        self.pick(c, False)
        c.fm1_tap("ARP"); c.pump(100)
        self.assertEqual(c.fm1_value("cb_arp_open"), 1)
        self.assertEqual(c.fm1_value("cb_arp_mode"), 0, "WTS keeps its own ARP")
        c.fm1_tap("HOME"); c.pump(100)
        self.pick(c)
        self.assertEqual(c.fm1_value("cb_arp_mode"), 3)
        self.assertEqual(c.card.writes, [])
        c.fm1_tap("SAVE"); c.pump(4000)
        self.assertEqual(len(c.card.written), 1)
        again = self.rig(c.card.samples)
        self.assertEqual(again.fm1_value("track_two_bass"), 1)
        self.assertEqual(again.fm1_value("cb_arp_mode"), 3)
        self.assertEqual(again.fm1_value("track_two_bass_keys"), 0)
        self.assertEqual(again.card.writes, [])

    def test_input_trigger_from_rhythm_keyboard(self):
        c = self.rig()
        self.pick(c)
        c.fm1_buttons("REC", "PLAY")
        c.pump(80)
        c.fm1_buttons()
        c.pump(80)
        self.assertEqual(c.fm1_value("hub_part_rec"), 2)
        start = len(c.to_rhythm)
        c.rhythm_pad(24)
        c.pump(200)
        self.assertIn([0xfa], c.to_rhythm[start:])
        self.assertEqual(c.fm1_value("hub_part_rec"), 3)
        self.assertEqual(c.fm1_value("hub_part_bass_notes"), 1)
        c.rhythm_pad(24, 0)
        c.pump(100)
        c.fm1_tap("PLAY")
        c.pump(200)
        self.assertEqual(c.fm1_value("hub_part_rec"), 4)
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.card.writes, [])

    def test_inactive_phrase_tracks_the_clock_silently(self):
        c = self.rig({2: ("02_CB Parts 06-0001.wav", bass_file(1))})
        self.assertEqual(c.fm1_value("track_two_bass"), 0)
        c._hub_in([0xfa])
        c.pump(30)
        for _ in range(20):
            c._hub_in([0xf8])
            c.pump(20)
        self.assertEqual(c.fm1_value("hub_part_plays"), 1)
        self.pick(c)
        for _ in range(76):
            c._hub_in([0xf8])
            c.pump(20)
        self.assertEqual(c.fm1_value("hub_part_plays"), 1, "no off-beat restart")
        c._hub_in([0xf8])
        c.pump(30)
        self.assertEqual(c.fm1_value("hub_part_plays"), 2, "Bass starts on the shared bar boundary")
        self.assertEqual(c.fm1_value("hub_gate_53"), 2)
        c._hub_in([0xfc])
        c.pump(80)
        self.assertEqual(c.fm1_value("hub_gate_53"), 0)
        self.assertEqual(c.rhythm.pattern_writes, [])

    def test_switching_during_record_closes_gate_without_native_commit(self):
        c = self.rig()
        c.fm1_tap("REC")
        c.pump(100)
        c.rhythm_start()
        c.pump(100)
        c.fm1_key(0, 96)
        c.pump(160)
        self.assertEqual(c.fm1_value("hub_part_wts_notes"), 1)
        self.pick(c)
        self.assertEqual(c.fm1_value("hub_part_rec"), 4)
        self.assertEqual(c.fm1_value("hub_part_wts_notes"), 1)
        c.fm1_key(0, 0)
        c.pump(80)
        self.assertEqual(c.fm1_value("hub_part_bass_notes"), 0)
        c.fm1_tap("REC")
        c.pump(100)
        c.fm1_key(7, 96)
        c.pump(160)
        self.assertEqual(c.fm1_value("hub_part_bass_notes"), 1)
        self.pick(c, False)
        c.fm1_key(7, 0)
        c.pump(80)
        c.rhythm_stop()
        c.pump(200)
        self.assertEqual(c.fm1_value("hub_part_wts_notes"), 1)
        self.assertEqual(c.fm1_value("hub_part_bass_notes"), 1)
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.card.writes, [])

    def test_multiblock_save_keeps_full_bass_record_and_legacy_parts(self):
        file = large_bass_file(1)
        self.assertGreater(len(file), 8192)
        old = ("02_CB Parts 06-0001.wav", file)
        c = self.rig({2: old})
        self.assertEqual(c.fm1_value("hub_part_bass_notes"), 384)
        self.assertEqual(c.fm1_value("hub_part_wts_notes"), 384)
        self.pick(c)
        c.fm1_tap("SAVE")
        c.pump(7000)
        slot, _, verified = c.card.written[-1]
        self.assertTrue(verified)
        self.assertEqual(c.card.samples[2], old)
        data = c.card.samples[slot][1]
        self.assertGreater(len(data), 8192)
        self.assertEqual(records(data)[1], records(file)[1])
        again = self.rig(c.card.samples)
        self.assertEqual(again.fm1_value("hub_part_bass_notes"), 384)
        self.assertEqual(again.fm1_value("hub_part_wts_notes"), 384)
        self.assertEqual(again.fm1_value("hub_part_notes"), 1152)
        self.assertEqual(again.card.writes, [])

    def test_invalid_new_bass_record_falls_back_and_protects_backup(self):
        valid = ("02_CB Parts 06-0001.wav", bass_file(1))
        invalid = ("03_CB Parts 06-0002.wav", bass_file(2, 127))
        c = self.rig({2: valid, 3: invalid})
        self.assertEqual(c.fm1_value("hub_part_bass_notes"), 1)
        self.pick(c)
        self.assertEqual(c.fm1_value("hub_part_pitch"), 53)
        c.fm1_tap("SAVE")
        c.pump(4000)
        self.assertEqual(c.card.samples[2], valid)
        self.assertEqual(c.card.written, [(3, "03_CB Parts 06-0003.wav", True)])
        self.assertEqual(records(c.card.samples[3][1])[1][14][1][0][1], 53)
        bad = self.rig({2: valid, 3: invalid}, [(5, 7, 2)])
        self.assertEqual(bad.fm1_value("hub_part_bass_notes"), 0)
        bad.fm1_tap("SAVE")
        bad.pump(4000)
        self.assertEqual(bad.card.written, [])
        self.assertEqual(bad.card.samples[2], valid)
        self.assertEqual(bad.card.samples[3], invalid)
