"""Exact documented 0B response shape; malformed or unavailable isn't a tempo."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/emulation_dashboard"))
from hub_clock_status_probe import decode_clock, SDK  # noqa: E402


class ClockStatusProbe(unittest.TestCase):
    def test_full_response(self):
        msg = SDK + [0x0B, 1, 1, 47, 0, 90, 0, 0, 0, 1, 0, 0, 0, 2, 0, 0, 1, 0xF7]
        self.assertEqual(decode_clock(msg), {"clocked": 1, "running": 1, "pulse": 47,
                                            "bpm": 90, "pulses": 128, "starts": 2, "stops": 1})

    def test_no_false_tempo(self):
        for msg in (None, SDK + [0x0B, 0xF7], [0] * 24):
            self.assertIsNone(decode_clock(msg))


if __name__ == "__main__":
    unittest.main()
