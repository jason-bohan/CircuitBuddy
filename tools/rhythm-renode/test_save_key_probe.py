"""Synthetic input log fixtures only. No 7474 image or panel required."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import unittest
from unittest.mock import patch

import save_key_probe as probe


class Guest:
    def __init__(self, buttons):
        self.buttons = buttons
        self.words = [0] * 32
        self.seq = 31  # first pair crosses the ring boundary
        self.presses = []

    def request(self, cmd):
        assert cmd["cmd"] == "panel_press"
        key = tuple(cmd["keys"][0])
        self.presses.append(key)
        for button, value in self.buttons.get(key, []):
            self.words[self.seq % 32] = 2 | button << 8 | value << 16
            self.seq += 1

    def send_usb_midi(self, packets, tick_ms):
        query, = probe.decode_usb_midi_sysex(packets)
        page = query[7]
        assert query == [240, 0, 32, 41, 0, 96, 9, page, 247]
        frame = query[:-1] + [(self.seq >> shift) & 127 for shift in range(28, -1, -7)]
        for word in self.words[16 * page:16 * page + 16]:
            frame.extend((word >> shift) & 15 for shift in range(28, -1, -4))
        return probe.encode_midi_bytes_to_usb_packets(frame + [247])


PLAY = {(0, 6): [(17, 1), (17, 0)]}
FAKE_SAVE = [(25, 1), (25, 0)]


class SaveKeyProbe(unittest.TestCase):
    def test_verify_requires_stock_down_and_up(self):
        from unittest.mock import Mock
        from renode_usb_server import LiveRhythmUsbServer

        def run(code, consumed=False):
            server = LiveRhythmUsbServer.__new__(LiveRhythmUsbServer)
            cpu, guest = Mock(), Mock()
            hooks = {}
            cpu.AddHook.side_effect = lambda pc, fn: hooks.update({pc: fn})
            server.ms = 0

            def request(req):
                if req["cmd"] == "button_trace_7474":
                    return server.button_trace(cpu)
                button = 27 if req["keys"] == [[0, 1]] else code
                for down in (1, 0):
                    server.ms += 230
                    cpu.GetRegisterUnsafe.side_effect = {1: Mock(RawValue=button), 2: Mock(RawValue=down)}.__getitem__
                    for pc, hook in hooks.items():
                        if consumed and button == 25 and pc == 0x0804012A:
                            continue
                        hook(cpu, pc)

            guest.request.side_effect = request
            result = probe.verify(guest, (2, 3))
            self.assertEqual(cpu.AddHook.call_count, 2)
            return result

        self.assertEqual(run(25)["native_save"], "unverified")
        for code, consumed in [(26, False), (25, True)]:
            with self.assertRaisesRegex(ValueError, "logical button 25"):
                run(code, consumed)

    def test_unique_match_across_full_guest_sweep(self):
        guest = Guest({**PLAY, (2, 1): [(26, 1), (26, 0)], (27, 7): FAKE_SAVE})
        result = probe.scan(guest)
        self.assertEqual((result["position"], result["bit"]), (27, 7))
        self.assertEqual(len(set(guest.presses)), 224)
        self.assertEqual(result["native_save"], "unverified")

    def test_control_must_work_before_sweep(self):
        for buttons in ({}, {(0, 6): FAKE_SAVE}):
            guest = Guest(buttons)
            with self.assertRaisesRegex(ValueError, "Play"):
                probe.scan(guest)
            self.assertEqual(guest.presses, [(0, 6)])

    def test_no_missing_duplicate_or_partial_match(self):
        for buttons in ({}, {(1, 2): FAKE_SAVE, (3, 1): FAKE_SAVE},
                        {(1, 2): FAKE_SAVE[:1]}, {(1, 2): FAKE_SAVE[::-1]},
                        {(1, 2): FAKE_SAVE * 17}):
            with self.subTest(buttons=buttons), self.assertRaises(ValueError):
                probe.scan(Guest({**PLAY, **buttons}))

    def test_no_reuse_of_old_edges_or_regressed_history(self):
        old = [0] * 32
        old[:2] = [0x11902, 0x1902]
        self.assertEqual(probe.button_edges((2, old), (2, old)), [])
        for new in ((1, old), (2, [0] * 32), (35, old)):
            with self.assertRaises(ValueError):
                probe.button_edges((2, old), new)

    def test_missing_malformed_or_duplicate_reply(self):
        guest = Guest(PLAY)
        valid = guest.send_usb_midi(probe.encode_midi_bytes_to_usb_packets(probe.LOG + [0, 247]), 100)
        malformed = valid.copy()
        malformed[5] = "047f0000"  # non-nibble log data
        for packets in ([], malformed, valid * 2, valid[:-1]):
            with patch.object(guest, "send_usb_midi", return_value=packets), self.assertRaises(ValueError):
                probe.scan(guest)
        self.assertEqual(guest.presses, [])

    def test_incoherent_pages_and_late_button(self):
        guest = Guest(PLAY)
        with patch.object(probe, "page", side_effect=[(2, []), (3, [])]), self.assertRaisesRegex(ValueError, "Incoherent"):
            probe.scan(guest)
        with patch.object(probe, "snapshot", side_effect=[(0, [0]*32), (1, [0x11902]+[0]*31)]):
            with self.assertRaisesRegex(ValueError, "between trials"):
                probe.scan(guest)
        self.assertEqual(guest.presses, [])

    def test_cli_requires_opt_in_and_pinned_image_with_persistence_off(self):
        with patch.object(probe, "PanelRhythmBridge") as bridge, patch.object(probe, "build_card") as build, \
                patch.object(probe, "file_hash") as digest, redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                probe.main(["--stage", "fake"])
            digest.assert_not_called()
            with self.assertRaises(SystemExit):
                probe.main(["--stage", "fake", "--scan"])
            build.assert_not_called()
            bridge.assert_not_called()
            digest.return_value = probe.APP_HASH
            bridge.return_value.__enter__.return_value = Guest({**PLAY, (7, 7): FAKE_SAVE})
            with redirect_stdout(io.StringIO()) as out:
                probe.main(["--stage", "fake", "--scan"])
            self.assertEqual(json.loads(out.getvalue())["native_save"], "unverified")
            self.assertIs(bridge.call_args.kwargs["sd_image"], build.return_value)
            self.assertIsNone(bridge.call_args.kwargs["sd_output"])
            self.assertTrue(bridge.call_args.kwargs["itcm"])
            self.assertEqual(bridge.call_args.kwargs["startup_timeout"], 360)


if __name__ == "__main__":
    unittest.main()
