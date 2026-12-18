"""Native FM-1 Packs input connected to production JS, using controlled Rhythm MIDI here."""
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "emulation_dashboard"))
import paired_packs as pair
from live_usb_bridge import DEFAULT_HOST_BIN, decode_usb_midi_sysex, encode_midi_bytes_to_usb_packets


class DirectoryGuest:
    """Synthetic catalogue for the software regression only."""
    initial_packets = ["0ffc0000"]
    enum_info = {"vid": "1235", "pid": "0138"}
    names = [(1, "01_Aster"), (2, "02_Fir"), (5, "05_Oak"), (7, "07_Pine"), (11, "11_Elm")]
    file_header = [240, 0, 32, 41, 1, 99, 3]

    def start(self):
        pass

    def close(self):
        pass

    def tick(self, unused):
        return []

    def send_usb_midi(self, packets, tick_ms):
        msg, = decode_usb_midi_sysex(packets)
        if msg == [240, 0, 32, 41, 1, 99, 73, 247]:
            messages = [[240, 0, 32, 41, 1, 99, 9, *([0] * 18), 5, 247]]
        elif msg == [*self.file_header, 64, 247] or msg == [*self.file_header, 65, 247]:
            messages = [[*self.file_header, 4, 247]]
        elif msg == [*self.file_header, 11, 2, 247]:
            messages = [[*self.file_header, 11, 2, len(self.names), 247]]
            messages += [[*self.file_header, 12, 2, slot, *label.encode(), 247] for slot, label in self.names]
        else:
            raise AssertionError(f"unexpected outgoing message {msg}")
        return [packet for data in messages for packet in encode_midi_bytes_to_usb_packets(data)]


class GuestMidiTest(unittest.TestCase):
    def test_stop_can_interleave_a_split_sysex_frame(self):
        decoder = pair.GuestMidi()
        self.assertEqual(list(decoder.receive(["04f00020", "1ffc0000", "0ffc0000"])), [[252]])
        self.assertEqual(list(decoder.receive(["072901f7"])), [[240, 0, 32, 41, 1, 247]])


@unittest.skipUnless(DEFAULT_HOST_BIN.is_file() and (shutil.which("node") or shutil.which("node.exe")),
                     "build the native FM-1 and provide Node.js")
class NativePacksFlow(unittest.TestCase):
    def test_refresh_names_come_from_directory_and_active_from_settings(self):
        with patch.object(pair, "LiveRhythmBridge", return_value=DirectoryGuest()):
            state = pair.open_packs()
        self.assertEqual(state["status"], "Passed", state["detail"])
        self.assertEqual(state["pack_names"], [name for _, name in DirectoryGuest.names[:4]])
        self.assertEqual((state["active_slot"], state["highlighted_slot"]), (5, 1))
        self.assertIn("5 Rhythm directory entries", state["detail"])
        self.assertTrue(state["png_bytes"].startswith(b"\x89PNG"))

    def test_no_stop_leaves_names_blank_and_sends_no_directory_request(self):
        guest = DirectoryGuest()
        guest.initial_packets = []
        with patch.object(pair, "LiveRhythmBridge", return_value=guest):
            state = pair.open_packs()
        self.assertEqual(state["status"], "Blocked", state["detail"])
        self.assertEqual(state["pack_names"], [])
        self.assertEqual(state["active_slot"], 5)
        self.assertIsNone(state["highlighted_slot"])
        self.assertFalse(any(entry["data"] == "f0 00 20 29 01 63 03 40 f7" for entry in state["trace"]))
