"""The song simulator's Buddy Grid answers the bridge's SDK upload and restart (#541)
with the linked-route stand-in's service (tools/rhythm_standin.sdk_answer)."""
import importlib.util
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

SDK = [0xF0, 0x00, 0x20, 0x29, 0x00, 0x60]


def nibbles(data):
    return [n for b in data for n in (b >> 4, b & 15)]


@unittest.skipUnless(importlib.util.find_spec("unicorn"), "unicorn is not installed")
class NativeGridSdk(unittest.TestCase):
    def setUp(self):
        import song_simulator as sim
        from native_grid import NativeGrid
        self.grid = NativeGrid(sim.new_backbeat(), 7)

    def sdk(self, *body):
        return self.grid.apply({"kind": "sdk", "data": [*SDK, *body, 0xF7]})

    def read(self, address):
        reply = self.sdk(0x7D, 0, 0, 0, address >> 7, address & 127)["sdk"][0]
        return bytes(reply[12 + 2 * i] << 4 | reply[13 + 2 * i] for i in range(32))

    def write(self, offset, data):
        return self.sdk(0x04, 0, offset >> 7, offset & 127, *nibbles(data))

    def test_status_read_and_a_checked_restart(self):
        status = self.sdk(0x7F)["sdk"][0]
        self.assertEqual((status[7], status[18]), (3, 1))
        self.assertEqual(self.read(0x400), self.grid.image[:32])
        # Restaging the same bytes keeps the CRC: the restart runs the module's init again.
        stopped = self.write(32, self.grid.image[32:64])
        self.assertFalse(stopped["module"])
        self.assertEqual(self.sdk(0x7F)["sdk"][0][7], 0)
        restarted = self.sdk(0x05)
        self.assertEqual((restarted["module"], restarted["restarts"], restarted["sdk"][0][7]), (True, 1, 3))

    def test_a_bad_crc_leaves_the_module_stopped(self):
        changed = bytearray(self.grid.image[32:64])
        changed[13] ^= 1
        self.write(32, changed)
        refused = self.sdk(0x05)
        self.assertEqual((refused["module"], refused["restarts"], refused["sdk"][0][7]), (False, 0, 0))
        # A stopped module takes no panel input and draws no frames.
        frame = refused["frame"]
        later = self.grid.apply({"kind": "panel", "group": 2, "index": 8, "value": 1})
        self.assertEqual((later["frame"], later["midi"]), (frame, []))

    def test_settings_query_and_malformed_sysex(self):
        reply = self.grid.apply({"kind": "sdk", "data": [0xF0, 0, 0x20, 0x29, 1, 0x63, 0x49, 0xF7]})["sdk"][0]
        self.assertEqual((reply[7:15], reply[25]), (list(range(8)), 7))
        for data in ([0x90, 60, 100], [0xF0, 0x80, 0xF7], "F0F7", [0xF0] + [0] * 700 + [0xF7]):
            with self.assertRaises(ValueError):
                self.grid.apply({"kind": "sdk", "data": data})
        # A write past the image is ignored, not applied.
        size = struct.unpack_from("<I", self.grid.image, 4)[0]
        self.write(size - 8, bytes(32))
        self.assertEqual(self.read(0x400 + size - 32)[-8:], self.grid.image[size - 8:size])


if __name__ == "__main__":
    unittest.main()
