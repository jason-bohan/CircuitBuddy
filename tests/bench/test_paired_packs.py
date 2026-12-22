"""Native FM-1 Packs input connected to production JS, using controlled Rhythm MIDI here."""
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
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

    def test_first_tap_waits_until_the_guest_answers(self):
        guest = DirectoryGuest()
        guest.initial_packets = []
        dispatch, silent = guest.send_usb_midi, [3]
        def booting(packets, tick_ms):
            if silent[0]:
                silent[0] -= 1
                return []
            return dispatch(packets, tick_ms)
        guest.send_usb_midi = booting
        pressed = []
        def press(guest, action):
            pressed.append(silent[0])
            return ["0ffc0000"]
        session = pair.PairedPacksSession(guest_factory=lambda **_: guest, transport_driver=press)
        try:
            session.open()
            silent[0] = 3
            self.assertEqual(session.transport("stop")["transport_state"], "Stopped")
            self.assertEqual(pressed, [0])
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


INVENTORY_HEADER = [240, 0, 32, 41, 0, 96, 16]


def _pack_row_bytes(kind, slot=0, flag=0, name=""):
    row = [0] * 96
    row[0] = kind
    row[1] = slot
    row[2] = slot + 1 if kind == 1 else 0
    row[3] = flag
    encoded = name.encode("ascii")[:24]
    row[8:8 + len(encoded)] = list(encoded)
    return row


def _nibbles(row):
    out = []
    for byte in row:
        out.append(byte >> 4)
        out.append(byte & 15)
    return out


class InventoryGuest:
    """Synthetic Rhythm guest speaking the bench Arrhythmia inventory protocol."""
    enum_info = {"vid": "1235", "pid": "0138"}

    def __init__(self, rows, busy_polls=0, interrupt_at=None):
        self.initial_packets = ["0ffc0000"]
        self.rows = list(rows)
        self.busy_polls = busy_polls
        self.interrupt_at = interrupt_at
        self.polls = {}

    def start(self):
        pass

    def close(self):
        pass

    def tick(self, unused):
        return []

    def send_usb_midi(self, packets, tick_ms):
        if packets in (["0ffa0000"], ["0ffc0000"]):
            return packets
        msg, = decode_usb_midi_sysex(packets)
        if msg == [240, 0, 32, 41, 1, 99, 73, 247]:
            messages = [[240, 0, 32, 41, 1, 99, 9, *([0] * 18), 1, 247]]
        elif msg[:7] == INVENTORY_HEADER and msg[7] == 17:
            self.polls.clear()
            p0, p1 = msg[8], msg[9]
            messages = [[*INVENTORY_HEADER, 17, 0, p0, p1, 1, 0, 0, 247]]
        elif msg[:7] == INVENTORY_HEADER and msg[7] == 18:
            p0, p1, idx = msg[8], msg[9], msg[10]
            if self.interrupt_at is not None and idx == self.interrupt_at:
                self.interrupt_at = None
                return ["0ffa0000"]
            seen = self.polls.get(idx, 0)
            if seen < self.busy_polls:
                self.polls[idx] = seen + 1
                messages = [[*INVENTORY_HEADER, 18, 1, p0, p1, 1, 0, idx, idx, *_nibbles([0] * 96), 247]]
            elif idx < len(self.rows):
                messages = [[*INVENTORY_HEADER, 18, 0, p0, p1, 1, 0, idx + 1, idx,
                             *_nibbles(self.rows[idx]), 247]]
            else:
                messages = [[*INVENTORY_HEADER, 18, 3, p0, p1, 2, 0, idx, idx, *_nibbles([0] * 96), 247]]
        else:
            raise AssertionError(f"unexpected outgoing message {msg}")
        return [packet for data in messages for packet in encode_midi_bytes_to_usb_packets(data)]


def _patch_inventory_adapter():
    launch = pair._Lines

    def port(cmd, cwd):
        if cmd[-1] == "tools/emulation_dashboard/paired_packs_bridge.mjs":
            cmd = [*cmd[:-1], "tools/rhythm-renode/pack_inventory_adapter.mjs"]
        return launch(cmd, cwd)

    return patch.object(pair, "_Lines", side_effect=port)


class ServeRequestBudgetTest(unittest.TestCase):
    def test_serve_request_enforces_bounded_exchange_budget(self):
        session = pair.PairedPacksSession()
        session.trace.clear()
        class FakeAdapter:
            def __init__(self):
                self.sent = []
            def send(self, text):
                self.sent.append(text)
            def line(self, deadline):
                return '{"port": "rhythm", "bytes": [240, 247]}'
        class FakeGuest:
            def send_usb_midi(self, packets, tick_ms):
                return []
        session.adapter = FakeAdapter()
        session.guest = FakeGuest()
        req = bytes([*pair.PACKS, 1, 1, 0, 0, 0, 1, 0, 247])
        with patch.object(pair, "MAX_GUEST_EXCHANGES", 5):
            with self.assertRaisesRegex(RuntimeError, "guest exchange limit"):
                session._serve_request(req)

    def test_serve_request_enforces_deadline(self):
        session = pair.PairedPacksSession()
        class FakeAdapter:
            def send(self, text):
                pass
            def line(self, deadline):
                return '{"port": "rhythm", "bytes": [240, 247]}'
        class FakeGuest:
            def send_usb_midi(self, packets, tick_ms):
                return []
        session.adapter = FakeAdapter()
        session.guest = FakeGuest()
        req = bytes([*pair.PACKS, 1, 1, 0, 0, 0, 1, 0, 247])
        with patch.object(pair, "SCAN_DEADLINE_SECONDS", 0):
            with self.assertRaises(TimeoutError):
                session._serve_request(req)


@unittest.skipUnless(DEFAULT_HOST_BIN.is_file() and (shutil.which("node") or shutil.which("node.exe")),
                     "build the native FM-1 and provide Node.js")
class InventoryPacksFlow(unittest.TestCase):
    def test_13_ready_rows_succeed_without_hitting_exchange_limit(self):
        rows = [_pack_row_bytes(1, i, 1, f"{i:02d}_Pack") for i in range(1, 14)]
        guest = InventoryGuest(rows)
        with _patch_inventory_adapter():
            session = pair.PairedPacksSession(guest_factory=lambda **_: guest)
            try:
                state = session.open()
                self.assertEqual(state["status"], "Passed", state["detail"])
                self.assertEqual(state["pack_names"], ["01_Pack", "02_Pack", "03_Pack", "04_Pack"])
                self.assertIn("13 Rhythm directory entries", state["detail"])
            finally:
                session.close()

    def test_7_rows_with_busy_polls_and_engine_default_rows_not_counted(self):
        rows = [
            _pack_row_bytes(2, 0, 1, "EngineA"),
            _pack_row_bytes(3, 0, 1, "DefaultB"),
            *[_pack_row_bytes(1, i, 1, f"{i:02d}_Pack") for i in range(1, 8)],
            _pack_row_bytes(2, 0, 1, "EngineC"),
        ]
        guest = InventoryGuest(rows, busy_polls=2)
        with _patch_inventory_adapter():
            session = pair.PairedPacksSession(guest_factory=lambda **_: guest)
            try:
                state = session.open()
                self.assertEqual(state["status"], "Passed", state["detail"])
                self.assertEqual(state["pack_names"], ["01_Pack", "02_Pack", "03_Pack", "04_Pack"])
                self.assertIn("7 Rhythm directory entries", state["detail"])
            finally:
                session.close()

    def test_flag_9_accepted_for_display_but_ambiguous_or_lossy_rejected(self):
        guest = InventoryGuest([_pack_row_bytes(1, 1, 9, "01_LegacyCfo")])
        with _patch_inventory_adapter():
            session = pair.PairedPacksSession(guest_factory=lambda **_: guest)
            try:
                state = session.open()
                self.assertEqual(state["status"], "Passed", state["detail"])
                self.assertEqual(state["pack_names"], ["01_LegacyCfo"])
            finally:
                session.close()

        for bad_flag in (0, 2, 3, 4, 5, 8, 11, 13):
            with self.subTest(flag=bad_flag):
                bad_guest = InventoryGuest([_pack_row_bytes(1, 1, bad_flag, "01_Ambiguous")])
                with _patch_inventory_adapter():
                    session = pair.PairedPacksSession(guest_factory=lambda **_: bad_guest)
                    try:
                        state = session.open()
                        self.assertEqual(state["status"], "Blocked", state["detail"])
                        self.assertEqual(state["pack_names"], [])
                    finally:
                        session.close()

    def test_interrupted_scan_clears_stale_list_and_recovers_after_fresh_stop(self):
        initial = [_pack_row_bytes(1, 1, 1, "01_OldPack")]
        updated = [_pack_row_bytes(1, 1, 1, "01_FreshPack"), _pack_row_bytes(1, 2, 9, "02_LegacyCfo")]
        guest = InventoryGuest(initial)
        with _patch_inventory_adapter():
            session = pair.PairedPacksSession(guest_factory=lambda **_: guest)
            try:
                first = session.open()
                self.assertEqual(first["status"], "Passed")
                self.assertEqual(first["pack_names"], ["01_OldPack"])

                # Interrupt mid-scan with a guest Play (250): must not show old/partial list.
                guest.rows = updated
                guest.interrupt_at = 1
                interrupted = session.refresh()
                self.assertEqual(interrupted["status"], "Blocked")
                self.assertEqual(interrupted["pack_names"], [])
                self.assertEqual(interrupted["packs"], [])
                self.assertIsNone(interrupted["highlighted_slot"])

                # Genuine Stop requirement is preserved while Playing.
                still_playing = session.refresh()
                self.assertEqual(still_playing["status"], "Blocked")
                self.assertIn("STOP RHYTHM FIRST", still_playing["detail"])
                self.assertEqual(still_playing["pack_names"], [])

                # Fresh Stop allows retry to recover with the complete new list.
                self.assertEqual(session.transport("stop")["transport_state"], "Stopped")
                recovered = session.refresh()
                self.assertEqual(recovered["status"], "Passed", recovered["detail"])
                self.assertEqual(recovered["pack_names"], ["01_FreshPack", "02_LegacyCfo"])
            finally:
                session.close()
