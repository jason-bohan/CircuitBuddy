"""Check the distinctive synthetic RUSE pattern and positive-velocity note filter."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/emulation_dashboard"))
from hub_transport_project_probe import project_fixture, note_signature, BPM, HITS  # noqa: E402
from rhythm_project_load import extract_ruse_expected_notes  # noqa: E402


class TransportProjectFixture(unittest.TestCase):
    def test_exactly_two_native_steps_and_nondefault_tempo(self):
        data = project_fixture()
        self.assertEqual(data[0x34], BPM)
        self.assertEqual(extract_ruse_expected_notes(data), [[0, pitch] for _, pitch, _ in HITS])
        self.assertEqual([data[0x2E4 + step*8 + 3] for step, _, _ in HITS], [v for _, _, v in HITS])

    def test_note_signature_rejects_clock_echo_and_note_off(self):
        self.assertEqual(note_signature([[0xFA], [0x90, 67, 0], [0x80, 67, 101],
                                         [0x90, 67, 101], [0xAF, 117, 2], [0xF8]]),
                         [(0, 67, 101)])


if __name__ == "__main__":
    unittest.main()
