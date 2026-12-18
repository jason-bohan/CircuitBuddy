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
    def test_panel_toggle_only_pulses_when_a_transition_is_needed(self):
        guest = DirectoryGuest()
        guest.initial_packets = []
        pressed = []
        def panel(guest, action):
            pressed.append(action)
            return ["0ffa0000" if action == "play" else "0ffc0000"]
        session = pair.PairedPacksSession(guest_factory=lambda **_: guest, transport_driver=panel)
        try:
            self.assertTrue(session.open()["session_open"])
            self.assertEqual(session.transport("play")["transport_state"], "Playing")
            self.assertEqual(session.transport("play")["transport_state"], "Playing")
            self.assertEqual(session.transport("stop")["transport_state"], "Stopped")
            self.assertEqual(session.transport("stop")["transport_state"], "Stopped")
            self.assertEqual(pressed, ["play", "stop"])
            self.assertEqual(session.refresh()["status"], "Passed")
        finally:
            session.close()

    def test_initial_stop_only_retries_on_a_reported_start_or_continue(self):
        cases = [
            ([["0ffc0000"]], "Passed", "Stopped", False),
            ([["0ffa0000"], ["0ffc0000"]], "Passed", "Stopped", True),
            ([["0ffb0000"], []], "Blocked", "Playing", True),
            ([[]], "Blocked", "Unknown", False),
        ]
        for replies, status, transport, corrective in cases:
            with self.subTest(replies=replies):
                guest = DirectoryGuest()
                guest.initial_packets = []
                pending = replies.copy()
                def press(guest, action):
                    self.assertEqual(action, "stop")
                    return pending.pop(0)
                session = pair.PairedPacksSession(guest_factory=lambda **_: guest, transport_driver=press)
                try:
                    session.open()
                    state = session.transport("stop")
                    self.assertEqual((state["status"], state["transport_state"]), (status, transport))
                    self.assertFalse(pending)
                    self.assertEqual("briefly started" in state["detail"], corrective)
                    self.assertEqual(session.refresh()["status"], status)
                finally:
                    session.close()

    def test_only_current_valid_begin_refusal_is_named(self):
        guest = DirectoryGuest()
        refused = bytes.fromhex("f000202901630305000000000000000000000003f7")
        replies = iter([refused, b""])
        dispatch = guest.send_usb_midi
        def receive(packets, tick_ms):
            message, = decode_usb_midi_sysex(packets)
            if message == [*guest.file_header, 64, 247]:
                return encode_midi_bytes_to_usb_packets(next(replies))
            return dispatch(packets, tick_ms)
        guest.send_usb_midi = receive
        session = pair.PairedPacksSession(guest_factory=lambda **_: guest)
        try:
            state = session.open()
            self.assertEqual(state["status"], "Blocked")
            self.assertIn("(03)", state["detail"])
            silent = session.refresh()
            self.assertEqual(silent["status"], "Blocked")
            self.assertNotIn("(03)", silent["detail"])
        finally:
            session.close()

    def test_refresh_uses_transport_from_the_same_guest_and_ignores_host_stop(self):
        guest = DirectoryGuest()
        guest.initial_packets = []
        # This controlled DUT ignores the first Stop and returns one on the second.
        # The production FM-1 and bridge must not accept our outgoing command as proof.
        with patch.object(pair, "LiveRhythmBridge", return_value=guest) as boot:
            session = pair.PairedPacksSession()
            try:
                self.assertEqual(session.open()["status"], "Blocked")
                host_pid = session.fm1.process.pid
                fake_transport = iter([["0ffa0000"], [], ["0ffc0000"], []])
                real_exchange = guest.send_usb_midi
                def receive(packets, tick_ms):
                    if packets in (["0ffa0000"], ["0ffc0000"]):
                        return next(fake_transport)
                    return real_exchange(packets, tick_ms)
                guest.send_usb_midi = receive
                self.assertEqual(session.transport("play")["transport_state"], "Playing")
                unconfirmed = session.transport("stop")
                self.assertEqual((unconfirmed["status"], unconfirmed["transport_state"]), ("Blocked", "Playing"))
                self.assertEqual(session.refresh()["pack_names"], [])
                self.assertEqual(session.transport("stop")["transport_state"], "Stopped")
                refreshed = session.refresh()
                self.assertTrue(refreshed["session_open"])
                self.assertEqual(refreshed["pack_names"][0], guest.names[0][1])
                self.assertEqual(session.transport("play")["status"], "Blocked")
                read = session.refresh()
                self.assertEqual(read["status"], "Blocked")  # the previous guest Stop expired
                opens = [e for e in read["trace"] if e["data"] == "f0 00 20 29 01 63 03 40 f7"]
                self.assertEqual(len(opens), 1)
                self.assertEqual(session.fm1.process.pid, host_pid)
                boot.assert_called_once()
            finally:
                session.close()
            self.assertFalse(session.snapshot()["session_open"])
            with self.assertRaises(RuntimeError):
                session.refresh()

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
