"""Transport tests with generic USB descriptors and non-vendor MIDI data."""
import unittest

from usb_host_probe import CableZeroSysex, midi_endpoints


def config(*parts):
    size = 9 + sum(len(part) for part in parts)
    return [9, 2, size & 255, size >> 8, 2, 1, 0, 128, 50] + sum(parts, [])


def interface(number, cls, subclass, alt=0):
    return [9, 4, number, alt, 2, cls, subclass, 0, 0]


def bulk(address):
    return [7, 5, address, 2, 64, 0, 0]


class HostTests(unittest.TestCase):
    def test_enumerate_guest_midi_pair_among_mass_storage(self):
        raw = config(interface(0, 8, 6), bulk(1), bulk(129),
                     interface(1, 1, 3), bulk(0x84), bulk(5),
                     interface(1, 1, 3, 1), bulk(3), bulk(131))
        self.assertEqual(midi_endpoints(raw), (1, 5, 0x84))

    def test_bad_descriptor_and_ambiguous_pairs_rejected(self):
        one = interface(1, 1, 3) + bulk(3) + bulk(0x83)
        for raw in (config(one)[:-1], config(one, [0, 5]),
                    config(one, bulk(0x82)), config(one, one),
                    config(interface(0, 8, 6), bulk(3), bulk(0x83))):
            with self.assertRaises(ValueError):
                midi_endpoints(raw)

    def test_split_sysex_with_clock_and_other_cable(self):
        decoder = CableZeroSysex()
        self.assertEqual(decoder.feed([4, 240, 0x7D, 3, 0x14, 240, 1, 2]), [])
        self.assertEqual(decoder.feed([15, 248, 0, 0, 7, 5, 6, 247]),
                         [[240, 0x7D, 3, 5, 6, 247]])

    def test_malformed_sysex_fails(self):
        for wire in ([4, 240], [4, 1, 2, 3], [6, 240, 1, 0], [7, 240, 255, 247]):
            with self.assertRaises(ValueError):
                CableZeroSysex().feed(wire)


if __name__ == "__main__":
    unittest.main()
