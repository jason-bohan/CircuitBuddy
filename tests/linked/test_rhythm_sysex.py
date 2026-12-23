"""Unit tests for tools/rhythm_sysex.py and its consumers."""
import importlib
from pathlib import Path
import subprocess
import sys
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import rhythm_sysex  # noqa: E402


class RhythmSysexTest(unittest.TestCase):
    def test_sysex_id_constant(self):
        self.assertEqual(rhythm_sysex.RHYTHM_FILE_SYSEX_ID, (0x00, 0x20, 0x29, 0x01, 0x63, 0x03))

    def test_u32_nibble_round_trip(self):
        for value in (0, 1, 0x0F, 0x12345678, 0x80000000, 0xDEADBEEF, 0xFFFFFFFF):
            nibbles = rhythm_sysex.encode_u32_nibbles(value)
            self.assertEqual(len(nibbles), 8)
            self.assertTrue(all(0 <= n <= 0x0F for n in nibbles))
            self.assertEqual(rhythm_sysex.decode_u32_nibbles(nibbles), value)
        self.assertEqual(rhythm_sysex.decode_u32_nibbles(rhythm_sysex.encode_u32_nibbles(0x1_0000_0005)), 5)

    def test_pack_unpack_7bit_round_trip(self):
        samples = [
            b"",
            b"\x00",
            b"\x80",
            b"\xFF" * 7,
            b"\x80" * 8,
            bytes(range(1, 16)),
            bytes(range(256)),
        ]
        for raw in samples:
            packed = rhythm_sysex.pack_7bit(raw)
            self.assertTrue(all(0 <= b < 0x80 for b in packed))
            self.assertEqual(rhythm_sysex.unpack_7bit(packed), raw)

    def test_build_file_sysex(self):
        self.assertEqual(
            rhythm_sysex.build_file_sysex(0x04),
            [0xF0, 0x00, 0x20, 0x29, 0x01, 0x63, 0x03, 0x04, 0xF7],
        )
        self.assertEqual(
            rhythm_sysex.build_file_sysex(0x01, [1, 2, 3]),
            [0xF0, 0x00, 0x20, 0x29, 0x01, 0x63, 0x03, 0x01, 1, 2, 3, 0xF7],
        )

    def test_rhythm_card_round_trip(self):
        from tools import rhythm_card

        card = rhythm_card.SyntheticCard(pack=1)
        card.accept_writes = True
        payload = bytes(range(200))
        ident = [5, 1, 3]
        self.assertEqual(
            card.answer(rhythm_sysex.build_file_sysex(0x40)),
            [rhythm_sysex.build_file_sysex(0x04, [0] * 12)],
        )
        self.assertEqual(
            card.answer(rhythm_sysex.build_file_sysex(
                0x01,
                [*rhythm_sysex.encode_u32_nibbles(0), *ident, 1, *rhythm_sysex.encode_u32_nibbles(len(payload))],
            )),
            [rhythm_sysex.build_file_sysex(0x04, [*rhythm_sysex.encode_u32_nibbles(0), *ident])],
        )
        self.assertEqual(
            card.answer(rhythm_sysex.build_file_sysex(
                0x02,
                [*rhythm_sysex.encode_u32_nibbles(1), *ident, *rhythm_sysex.pack_7bit(payload)],
            )),
            [rhythm_sysex.build_file_sysex(0x04, [*rhythm_sysex.encode_u32_nibbles(1), *ident])],
        )
        self.assertEqual(
            card.answer(rhythm_sysex.build_file_sysex(
                0x03,
                [*rhythm_sysex.encode_u32_nibbles(2), *ident, *rhythm_sysex.encode_u32_nibbles(zlib.crc32(payload))],
            )),
            [rhythm_sysex.build_file_sysex(0x04, [*rhythm_sysex.encode_u32_nibbles(2), *ident])],
        )
        self.assertEqual(
            card.answer(rhythm_sysex.build_file_sysex(0x07, [*ident, *b"03_Test.wav"])),
            [rhythm_sysex.build_file_sysex(0x04)],
        )
        self.assertEqual(card.samples[3], ("03_Test.wav", payload))

    def test_direct_and_module_imports(self):
        for mod_name in (
            "tools.rhythm_sysex",
            "tools.rhythm_card",
            "tools.emulation_dashboard.rehearsal",
            "tools.emulation_dashboard.rhythm_file_replace_probe",
        ):
            importlib.import_module(mod_name)

        for script in (
            "tools/rhythm_sysex.py",
            "tools/rhythm_card.py",
            "tools/emulation_dashboard/rehearsal.py",
            "tools/emulation_dashboard/rhythm_file_replace_probe.py",
        ):
            cmd = [sys.executable, str(ROOT / script)]
            if script.endswith("rhythm_file_replace_probe.py"):
                cmd.append("--help")
            proc = subprocess.run(
                cmd,
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(proc.returncode, 0, f"{script} failed: {proc.stderr}")


if __name__ == "__main__":
    unittest.main()
