"""Read the fixture as FAT volumes, independently of its construction routine."""
import hashlib
import struct
import unittest

from synthetic_flash import make_image


class SyntheticFlashTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = make_image()

    def test_whole_nor_layout_and_determinism(self):
        self.assertEqual(len(self.image), 32 * 1024 * 1024)
        self.assertEqual(self.image[:0x94000], b"\xff" * 0x94000)
        self.assertEqual(self.image[0x40000:0x40003], b"\xff" * 3)
        self.assertEqual(0x94000 + 0x40000, 0xd4000)
        self.assertEqual(hashlib.sha256(self.image).hexdigest(),
                         "e708366c81067fd364a8fa299b9662fe65da5eefa5b4be604e4564126240481c")

    def test_erased_baseline(self):
        erased = make_image("erased")
        self.assertEqual(len(erased), 32 * 1024 * 1024)
        self.assertEqual(erased.count(255), len(erased))

    def test_both_filesystems_and_marker_contents(self):
        for start, stop, bits, shortname, payload in (
            (0x94000, 0xd4000, 12, b"WELCOME TXT", b"CircuitBuddy synthetic welcome volume.\r\n"),
            (0xd4000, 0x2000000, 16, b"CONTENT TXT", b"CircuitBuddy synthetic content volume.\r\n"),
        ):
            with self.subTest(bits=bits):
                volume = memoryview(self.image)[start:stop]
                self.assertEqual(volume[510:512], b"\x55\xaa")
                bps, spc, reserved, fats, roots, sectors = struct.unpack_from("<HBHBHH", volume, 11)
                spf = struct.unpack_from("<H", volume, 22)[0]
                self.assertEqual(bps, 4096)
                self.assertEqual(sectors * bps, len(volume))
                root = (reserved + fats * spf) * bps
                data = root + roots * 32
                clusters = (len(volume) - data) // (spc * bps)
                self.assertEqual(12 if clusters < 4085 else 16, bits)
                self.assertEqual(volume[43:54], b"RHYTHM     ")
                self.assertEqual(volume[root:root+11], b"RHYTHM     ")
                entry = volume[root+32:root+64]
                self.assertEqual(entry[:11], shortname)
                cluster, length = struct.unpack_from("<HI", entry, 26)
                fat = volume[reserved*bps:(reserved+spf)*bps]
                self.assertEqual(volume[(reserved+spf)*bps:root], fat)
                if bits == 12:
                    index = cluster * 3 // 2
                    link = int.from_bytes(fat[index:index+2], "little") >> (4 if cluster % 2 else 0)
                    self.assertGreaterEqual(link & 0xfff, 0xff8)
                else:
                    self.assertGreaterEqual(struct.unpack_from("<H", fat, cluster*2)[0], 0xfff8)
                offset = data + (cluster - 2) * spc * bps
                self.assertEqual(volume[offset:offset+length], payload)


if __name__ == "__main__":
    unittest.main()
