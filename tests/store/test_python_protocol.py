"""Shared Python protocol helpers: tools/usb_midi.py and tools/rhythm_project_format.py (#1020 Rank 5)."""
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "rhythm-renode"))

import rhythm_project_format as fmt  # noqa: E402
from usb_midi import CLOCK_AND_TRANSPORT, UsbMidiReader, sysex_to_usb_packets  # noqa: E402


def legacy_frame_packets(wire):
    """The encoder rehearsal.py and dsp_trace_session.py each carried before usb_midi.py."""
    out = []
    for pos in range(0, len(wire), 3):
        tail = bytes(wire[pos:pos + 3])
        cin = 4 if pos + 3 < len(wire) else 4 + len(tail)
        out.append(bytes([cin]).hex() + tail.ljust(3, b"\0").hex())
    return out


def legacy_decode(packets, realtime, channel):
    """The decoder rhythm_project_load.py and paired_packs.py each carried before usb_midi.py."""
    partial = bytearray()
    for packet in packets:
        pkt = bytes.fromhex(packet)
        if len(pkt) != 4 or pkt[0] >> 4:
            continue
        cin = pkt[0] & 15
        if cin == 15 and pkt[1] in realtime:
            yield [pkt[1]]
        elif cin in (4, 5, 6, 7):
            body = pkt[1:4 if cin == 4 else cin - 3]
            if body[0] == 240:
                partial.clear()
            if partial or body[0] == 240:
                partial.extend(body)
                if cin != 4:
                    if partial[-1] == 247:
                        yield list(partial)
                    partial.clear()
        elif channel and cin in (12, 13):
            yield [pkt[1], pkt[2]]
        elif channel and cin in (8, 9, 10, 11, 14):
            yield [pkt[1], pkt[2], pkt[3]]


class UsbMidiTest(unittest.TestCase):
    def test_encoder_matches_the_old_copies_for_every_tail_length(self):
        for length in range(2, 20):
            message = [0xF0, *range(1, length - 1), 0xF7][:length]
            self.assertEqual(sysex_to_usb_packets(message), legacy_frame_packets(message))
        self.assertEqual(sysex_to_usb_packets([0xF0, 1, 0xF7]), ["07f001f7"])
        self.assertEqual(sysex_to_usb_packets([0xF0, 1, 2, 0xF7]), ["04f00102", "05f70000"])

    def test_encoder_matches_the_live_bridge(self):
        from live_usb_bridge import encode_midi_bytes_to_usb_packets
        message = [0xF0, 0x00, 0x20, 0x29, 0x01, 0x63, 0x03, 5, 6, 0xF7]
        self.assertEqual(sysex_to_usb_packets(message), encode_midi_bytes_to_usb_packets(message))

    def stream(self):
        sysex = sysex_to_usb_packets([0xF0, 0x7D, 1, 2, 3, 4, 0xF7])
        return [
            "0ff80000", "0ffa0000", *sysex[:1], "0ff80000", *sysex[1:],
            "09903c64", "0cc00500", "1ff80000", "0bb01040",
            "04010203", "05f70000",                         # continuation with no start: dropped
            "04f00102", "04f07d09", "05f70000",  # restart drops the first
            "04f00102", "05050000",                         # ends without F7: dropped
            "0ffc0000", "abcd",
        ]

    def test_reader_matches_the_old_project_load_decoder(self):
        packets = self.stream()
        self.assertEqual(list(UsbMidiReader(CLOCK_AND_TRANSPORT, True).feed(packets)),
                         list(legacy_decode(packets, CLOCK_AND_TRANSPORT, True)))

    def test_reader_matches_the_old_paired_packs_decoder(self):
        packets = self.stream()
        got = list(UsbMidiReader().feed(packets))
        self.assertEqual(got, list(legacy_decode(packets, {250, 251, 252}, False)))
        self.assertIn([0xF0, 0x7D, 1, 2, 3, 4, 0xF7], got)
        self.assertNotIn([0xF8], got)

    def test_sysex_spans_feed_calls(self):
        reader = UsbMidiReader()
        packets = sysex_to_usb_packets([0xF0, 9, 8, 7, 6, 0xF7])
        self.assertEqual(list(reader.feed(packets[:1])), [])
        self.assertTrue(reader.partial)
        self.assertEqual(list(reader.feed(packets[1:])), [[0xF0, 9, 8, 7, 6, 0xF7]])
        self.assertFalse(reader.partial)


class ProjectFormatTest(unittest.TestCase):
    def test_constants_match_the_old_literals(self):
        self.assertEqual((fmt.PROJECT_SIZE, fmt.PATTERN_START, fmt.PATTERN_TRACK_STRIDE, fmt.PATTERN_STRIDE),
                         (0x29484, 0x2E4, 0x5140, 0xA28))
        self.assertEqual((fmt.SAMPLE_SLOTS_AT, fmt.SAMPLE_PARAMS_AT, fmt.SAMPLE_PARAMS_STRIDE, fmt.PATTERN_LOCKS_AT),
                         (0x28CEC, 0x28D16, 41, 0x128))

    def test_pattern_offset(self):
        self.assertEqual(fmt.pattern_offset(0, 0), 0x2E4)
        self.assertEqual(fmt.pattern_offset(7, 7), 0x2E4 + 7 * 0x5140 + 7 * 0xA28)
        self.assertLess(fmt.pattern_offset(7, 7) + fmt.PATTERN_STRIDE, fmt.SAMPLE_SLOTS_AT + 1)
        for bad in ((8, 0), (0, 8), (-1, 0)):
            with self.assertRaises(ValueError):
                fmt.pattern_offset(*bad)

    def test_project_checks(self):
        blank = fmt.blank_project()
        self.assertTrue(fmt.is_project(blank))
        self.assertFalse(fmt.is_project_v1(blank))
        struct.pack_into("<I", blank, 8, 1)
        self.assertTrue(fmt.is_project_v1(blank))
        self.assertFalse(fmt.is_project(blank[:-1]))
        self.assertFalse(fmt.is_project(b"XXXX" + bytes(blank[4:])))

    def test_afterglow_project_is_v1(self):
        from afterglow_pack import session
        self.assertTrue(fmt.is_project_v1(session(100)))


if __name__ == "__main__":
    unittest.main()
