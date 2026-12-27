"""Synthetic USB fixtures for #1231. No guest boot or native SAVE is asserted."""
from contextlib import redirect_stderr
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import native_save_trace as trace
from live_usb_bridge import LiveRhythmBridge
from renode_usb_server import LiveRhythmUsbServer


class Fixture:
    """Use the real trace, packet and pump methods with a scripted USB IN pipe."""
    def __init__(self, rows=()):
        server = self.server = LiveRhythmUsbServer.__new__(LiveRhythmUsbServer)
        server.ms, server.reader, server.in_ep = 0, self, 129
        server.capture = {"usb": [[">", 0, 0, "SETUP", "00"]]}
        server.tick = lambda delay: setattr(server, "ms", server.ms + delay)
        self.rows = list(rows)
        self.presses = []

    def TryRead(self):
        if self.rows and self.rows[0][0] <= self.server.ms:
            return True, bytes.fromhex(self.rows.pop(0)[1])
        return False, None

    def request(self, req):
        if req["cmd"] == "usb_trace":
            return self.server.usb_trace(req.get("since"))
        if req["cmd"] == "tick":
            self.server.pump(req["ms"], req["step_ms"])
        elif req["cmd"] == "panel_press":
            self.presses.append((self.server.ms, req["keys"]))
            self.server.pump(req["hold_ms"], 10)
            self.server.pump(req["after_ms"], 10)
        else:
            raise AssertionError(req)


class NativeSaveTrace(unittest.TestCase):
    def test_default_is_passive_and_waits_past_empty_windows(self):
        # Preserve whole transfers, including a nonzero cable and a trailing
        # fragment that the regular in_packets view cannot represent.
        guest = Fixture([(0, "0aaf4b01"), (2, "0ff80000"),
                         (740, "0aaf4b011ccf0500ff"), (741, "0ccf0500")])
        report = trace.capture(guest, observe_ms=510)
        self.assertEqual(report["native_save"], "unverified")
        self.assertEqual(guest.presses, [])
        self.assertEqual(report["phases"], [
            {"name": "pre-drain", "start_ms": 0, "end_ms": 0, "usb": [["<", 0, 129, "DATA", "0aaf4b01"]]},
            {"name": "baseline", "start_ms": 0, "end_ms": 230, "usb": [["<", 10, 129, "DATA", "0ff80000"]]},
            {"name": "post", "start_ms": 230, "end_ms": 740, "usb": [["<", 740, 129, "DATA", "0aaf4b011ccf0500ff"]]},
        ])
        self.assertEqual(guest.rows, [(741, "0ccf0500")])

    def test_confirmation_is_explicit_and_holds_and_releases_are_separate(self):
        for confirm in (False, True):
            guest = Fixture([(460, "04f00020"), (461, "0429007005f70000")])
            report = trace.capture(guest, verified_save_key=(27, 7), confirm=confirm)
            names = ["pre-drain", "baseline", "arm-hold", "arm-release"]
            if confirm:
                names.extend(["confirm-hold", "confirm-release"])
            self.assertEqual([p["name"] for p in report["phases"]], names + ["post"])
            self.assertEqual(guest.presses, [(230, [[27, 7]]), (690, [[27, 7]])][:1 + confirm])
            self.assertEqual(report["phases"][2]["usb"], [["<", 460, 129, "DATA", "04f00020"]])
            self.assertEqual(report["phases"][3]["usb"], [["<", 470, 129, "DATA", "0429007005f70000"]])
            self.assertEqual(report["native_save"], "unverified")

    def test_no_panel_retry_on_timeout(self):
        guest = Fixture()
        request = guest.request

        def lost_reply(req):
            result = request(req)
            if req["cmd"] == "panel_press":
                raise TimeoutError
            return result

        guest.request = lost_reply
        with self.assertRaises(TimeoutError):
            trace.capture(guest, verified_save_key=(27, 7), confirm=True)
        self.assertEqual(len(guest.presses), 1)

    def test_short_observation_stops_before_arming(self):
        guest = Fixture()
        guest.server.tick = lambda delay: None
        with self.assertRaisesRegex(ValueError, "discontinuous"):
            trace.capture(guest, verified_save_key=(27, 7))
        self.assertEqual(guest.presses, [])

    def test_optional_readback_joins_split_replies_and_rejects_bad_crc(self):
        from rhythm_card import SyntheticCard
        card = SyntheticCard()
        guest = Fixture()
        pending = []

        def send(packets, **kwargs):
            message, = trace.decode_usb_midi_sysex(packets)
            for reply in card.answer(message):
                pending.extend(trace.encode_midi_bytes_to_usb_packets(reply))
            return tick()

        def tick(*args):
            guest.server.tick(20)
            chunk = pending[:137]
            del pending[:137]
            return chunk

        guest.send_usb_midi, guest.tick = send, tick
        for corrupt in (False, True):
            if corrupt:
                card.bad_crc.add((3, 7, 5))
            report = trace.capture(guest, read_project=(7, 5))
            self.assertEqual(report["native_save"], "unverified")
            self.assertEqual(report["phases"][-1]["name"], "readback")
            result = report["readback"]
            if corrupt:
                self.assertEqual(result["status"], "incomplete")
                self.assertNotIn("sha256", result)
            else:
                self.assertEqual(result["sha256"], hashlib.sha256(card.projects[5][1]).hexdigest())
        self.assertFalse(card.writes)
        self.assertEqual(card.reads, [(3, 7, 5)] * 2)
        self.assertFalse(guest.presses)

    def test_saturated_drain_and_bad_cursor_fail_closed(self):
        guest = Fixture([(0, "0ff80000")] * 257)
        with self.assertRaisesRegex(ValueError, "cursor"):
            guest.server.usb_trace(2)
        with self.assertRaisesRegex(ValueError, "saturated"):
            trace.capture(guest, verified_save_key=(27, 7))
        self.assertEqual(guest.presses, [])

    def test_rpc_error_stops_observation_before_any_panel_action(self):
        guest = LiveRhythmBridge()
        guest._sock = Mock()
        guest._sock.recv.return_value = b'{"ok":false,"error":"unknown cmd: usb_trace"}\n'
        with self.assertRaisesRegex(RuntimeError, "unknown cmd: usb_trace"):
            trace.capture(guest, verified_save_key=(27, 7))
        guest._sock.sendall.assert_called_once()

    @patch.object(trace, "PanelRhythmBridge")
    def test_cli_validates_inputs_before_boot_and_preserves_existing_outputs(self, bridge):
        with TemporaryDirectory() as folder:
            out = Path(folder) / "capture.json"
            args = ["--stage", folder, "--out", str(out)]
            for extra in (["--confirm"], ["--verified-save-key", "1", "1"], ["--sd-output", "new.img"],
                          ["--observe-ms", "0"], ["--observe-ms", "60001"],
                          ["--sd-image", "seed.img", "--verified-save-key", "28", "0"],
                          ["--sd-image", "seed.img", "--sd-output", str(out)]):
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    trace.main(args + extra)
            bridge.assert_not_called()
            firmware = Path(folder) / "rhythm.bin"
            firmware.write_bytes(b"synthetic")
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                trace.main(args)
            bridge.assert_not_called()
            (Path(folder) / "nor.bin").write_bytes(b"synthetic NOR")
            with patch.object(trace, "APP_HASH", trace.file_hash(firmware)):
                self.run_cli(folder, args, bridge, firmware, out)

    def run_cli(self, folder, args, bridge, firmware, out):
        seed, saved = Path(folder) / "seed.img", Path(folder) / "new.img"
        seed.write_bytes(bytes(1024 * 1024) + b"tail")
        guest = Fixture()
        bridge.return_value.__enter__.return_value = guest
        def persist_on_exit(*args):
            saved.write_bytes(b"post")

        bridge.return_value.__exit__.side_effect = persist_on_exit
        trace.main(args + ["--sd-image", str(seed), "--sd-output", str(saved)])
        self.assertEqual(bridge.call_args.kwargs["sd_output"], saved)
        self.assertEqual(bridge.call_args.kwargs["startup_timeout"], 360)
        report = json.loads(out.read_text())
        self.assertEqual(report["native_save"], "unverified")
        for key, path in (("rhythm", firmware), ("seed", seed), ("output", saved)):
            self.assertEqual(report[key + "_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertFalse(guest.presses)
        with self.assertRaises(FileExistsError):
            trace.main(args)
        bridge.assert_called_once()

    @patch.object(trace, "PanelRhythmBridge")
    def test_changed_seed_invalidates_capture(self, bridge):
        with TemporaryDirectory() as folder:
            (Path(folder) / "rhythm.bin").write_bytes(b"synthetic")
            (Path(folder) / "nor.bin").write_bytes(b"synthetic NOR")
            seed = Path(folder) / "seed.img"
            seed.write_bytes(b"original")
            bridge.return_value.__enter__.return_value = Fixture()
            def corrupt_on_exit(*args):
                seed.write_bytes(b"changed")

            bridge.return_value.__exit__.side_effect = corrupt_on_exit
            with patch.object(trace, "APP_HASH", hashlib.sha256(b"synthetic").hexdigest()), \
                    self.assertRaisesRegex(RuntimeError, "seed changed"):
                trace.main(["--stage", folder, "--out", str(Path(folder) / "trace.json"),
                            "--sd-image", str(seed)])


if __name__ == "__main__":
    unittest.main()
