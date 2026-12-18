"""Live 1:1 step-through tests against Renode (Circuit Rhythm 7474.bin) + circuitbuddy_host (FM-1)."""
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

REPO_ROOT = Path(__file__).resolve().parents[1]
RHYTHM_RENODE_DIR = REPO_ROOT / "tools" / "rhythm-renode"
if str(RHYTHM_RENODE_DIR) not in sys.path:
    sys.path.insert(0, str(RHYTHM_RENODE_DIR))

sys.path.insert(0, str(REPO_ROOT / "tools" / "emulation_dashboard"))
import rehearsal

from live_usb_bridge import (  # noqa: E402
    LiveRhythmBridge,
    decode_usb_midi_sysex,
    encode_midi_bytes_to_usb_packets,
    live_emulators_available,
    run_circuitbuddy_host,
    run_live_exchange,
)


class LiveRecoveryTest(unittest.TestCase):
    identity = {"vid": "1235", "pid": "0138"}

    def output(self, connected, **fields):
        return {"enum_info": self.identity, "returncode": 0,
                "probes": {"direct_connected": connected}, **fields}

    def session(self, *results):
        runner = Mock(side_effect=results)
        return rehearsal.RehearsalSession(live_runner=runner, runner_mode="live_emulators")

    def assert_state(self, snapshot, step, status):
        self.assertEqual((snapshot["current_step"]["id"], snapshot["current_step"]["status"]),
                         (step, status))
        self.assertEqual(snapshot["current_step"]["evidence"], "live_emulators")
        self.assertEqual(snapshot["can_advance"], status == "Passed")
        self.assertEqual(set(snapshot["physical_checks"].values()), {"unverified"})

    def test_identity_probe_and_retry_are_required_to_advance(self):
        session = self.session(self.output(0), self.output(1, enum_info=None),
                               self.output(1, enum_info={"vid": "9999", "pid": "1234"}),
                               self.output(0), self.output(1))
        self.assert_state(session.next_step(), "hold_env", "Passed")
        waiting = session.next_step()
        self.assert_state(waiting, "connect_rhythm", "Waiting")
        self.assertIsNone(waiting["rhythm"]["connected"])
        self.assertEqual(session.next_step(), waiting)
        wrong = session.repeat()
        self.assert_state(wrong, "connect_rhythm", "Wrong device")
        self.assertIn("9999:1234", wrong["current_step"]["bridge_note"])
        self.assertFalse(wrong["rhythm"]["connected"])
        self.assert_state(session.repeat(), "connect_rhythm", "Waiting")
        self.assert_state(session.repeat(), "connect_rhythm", "Passed")

    def test_read_requires_received_files_and_editor_publish(self):
        project = "02_Ocean.ncs"
        sample = "00_Wind.wav"
        file_messages = []
        for kind, slot, name in [(3, 2, project), (5, 0, sample)]:
            handle = [kind, 1, slot]
            file_messages.extend([
                [*rehearsal.PREFIX, 12, *handle, *name.encode(), 247],
                [*rehearsal.PREFIX, 3, *([0] * 8), *handle, *([0] * 8), 247],
            ])
        packets = [pkt for msg in file_messages for pkt in encode_midi_bytes_to_usb_packets(msg)]
        probes = {"direct_connected": 1, "direct_job": 0, "cb_page": 8, "direct_slot": 0,
                  "direct_title": rehearsal.title_checksum(sample)}
        confirmed = self.output(1, probes=probes, rounds=[{"rhythm_to_fm1": packets}])
        session = self.session(self.output(0), self.output(1),
                               self.output(1, probes=probes, rounds=[{"fm1_to_rhythm": packets}]),
                               {**confirmed, "probes": {**probes, "direct_title": 0}}, confirmed)
        session.next_step()
        session.next_step()
        for recheck in (session.next_step, session.repeat):
            pending = recheck()
            self.assert_state(pending, "read_disposable_pack", "Waiting")
            for panel in ("lcd", "rhythm"):
                self.assertEqual(pending[panel]["pack_name"], "")
                self.assertEqual(pending[panel]["sample_name"], "")
        done = session.repeat()
        self.assert_state(done, "read_disposable_pack", "Passed")
        for panel in ("lcd", "rhythm"):
            self.assertEqual((done[panel]["pack_name"], done[panel]["sample_name"], done[panel]["slot"]),
                             (project, sample, 0))

    def test_refusal_disconnect_and_exception_clear_previous_artifacts(self):
        refusal = encode_midi_bytes_to_usb_packets(bytes.fromhex("f000202901630305000000000000000000000003f7"))
        refused = self.output(1, png_bytes=b"captured", rounds=[{"rhythm_to_fm1": refusal}])
        session = self.session(self.output(0), self.output(1), refused, self.output(0),
                               RuntimeError("Renode USB bridge socket closed"), TimeoutError("boot"))
        session.next_step()
        session.next_step()
        blocked = session.next_step()
        self.assert_state(blocked, "read_disposable_pack", "Blocked")
        self.assertIn("code 03", blocked["current_step"]["bridge_note"])
        self.assertTrue(blocked["midi_trace"])
        self.assertEqual(session.lcd_bytes(), b"captured")
        for status in ("Disconnected", "Disconnected", "Waiting"):
            observed = session.repeat()
            self.assert_state(observed, "read_disposable_pack", status)
            self.assertIsNone(session.lcd_bytes())
            self.assertEqual(observed["midi_trace"], [])
            self.assertEqual(observed["rhythm"]["sample_name"], "")

    def test_unavailable_fixture_clears_the_previous_live_observation(self):
        runner = Mock(side_effect=[self.output(0), self.output(1, png_bytes=b"captured")])
        session = rehearsal.RehearsalSession(host_bin="absent-circuitbuddy-host",
                                             runner_mode="live_emulators", live_runner=runner)
        session.next_step()
        self.assert_state(session.next_step(), "connect_rhythm", "Passed")
        self.assertEqual(session.lcd_bytes(), b"captured")
        switched = session.set_runner_mode("fixture")
        self.assertEqual(switched["current_step"]["status"], "Unavailable")
        self.assertIsNone(session.lcd_bytes())
        self.assertIsNone(switched["lcd"]["connected"])
        self.assertEqual(switched["midi_trace"], [])

    def test_failed_start_releases_its_guest_and_retry_boots_a_fresh_one(self):
        first, second = Mock(), Mock()
        first.start.side_effect = RuntimeError("guest did not report Circuit Rhythm 1235:0138")
        second.start.return_value = {"enum": self.identity}
        session = rehearsal.RehearsalSession(runner_mode="live_emulators")
        with patch.object(rehearsal, "_live_available", return_value=True), \
             patch("live_usb_bridge.LiveRhythmBridge", side_effect=[first, second]), \
             patch("live_usb_bridge.run_circuitbuddy_host", side_effect=[self.output(0), self.output(1)]) as host:
            self.assert_state(session.next_step(), "hold_env", "Passed")
            self.assert_state(session.next_step(), "connect_rhythm", "Wrong device")
            first.close.assert_called_once()
            self.assertEqual(host.call_count, 1)
            self.assert_state(session.repeat(), "connect_rhythm", "Passed")
            session.reset()
            second.close.assert_called_once()


@unittest.skipUnless(live_emulators_available(), "Renode 7474 stage or circuitbuddy_host unavailable")
class RehearsalLiveEmulatorsTest(unittest.TestCase):
    def test_step_through_hold_env_connect_read_disposable_pack(self):
        with LiveRhythmBridge() as bridge:
            # 0. Verify genuine 7474 USB-MIDI enumeration and version query
            self.assertEqual(bridge.enum_info["vid"], "1235")
            self.assertEqual(bridge.enum_info["pid"], "0138")
            ver_pkts = encode_midi_bytes_to_usb_packets([240, 0, 32, 41, 0, 112, 247])
            ver_reply = bridge.send_usb_midi(ver_pkts, tick_ms=100)
            ver_sysex = decode_usb_midi_sysex(ver_reply)
            self.assertTrue(
                any(
                    m == [240, 0, 32, 41, 0, 112, 0, 0, 0, 0, 0, 1, 1, 0, 0x3A, 0x32, 0x40, 0x02, 247]
                    for m in ver_sysex
                ),
                f"Expected build 7474 version reply, got {ver_sysex}",
            )

            # 1. hold_env -> Looking for Rhythm (direct_connected == 0)
            s_hold_env = ["wait 60", "press ENV", "wait 1300", "release ENV", "expect direct_connected 0"]
            res_hold = run_circuitbuddy_host(s_hold_env)
            self.assertEqual(res_hold["returncode"], 0, res_hold["stdout"])
            self.assertEqual(res_hold["probes"]["direct_connected"], 0)
            self.assertTrue((res_hold["png_bytes"] or b"").startswith(b"\x89PNG\r\n\x1a\n"))

            # 2. connect_rhythm -> Rhythm connected (direct_connected == 1)
            s_connect = ["usbh plug Circuit_Rhythm", "wait 220", "expect direct_connected 1"]
            res_connect = run_circuitbuddy_host(s_hold_env + s_connect)
            self.assertEqual(res_connect["returncode"], 0, res_connect["stdout"])
            self.assertEqual(res_connect["probes"]["direct_connected"], 1)

            # 3. read_disposable_pack -> live 1:1 exchange between circuitbuddy_host and Renode 7474.bin
            s_read_trigger = ["usbh midi AF 77 01", "wait 50"]
            live = run_live_exchange(
                bridge,
                s_hold_env + s_connect + s_read_trigger,
                tick_ms_per_round=150,
            )
            host_res = live["host"]
            self.assertEqual(host_res["returncode"], 0, host_res["stdout"])
            self.assertEqual(host_res["probes"]["direct_connected"], 1)
            self.assertEqual(host_res["probes"]["direct_job"], 0)
            self.assertTrue((host_res["png_bytes"] or b"").startswith(b"\x89PNG\r\n\x1a\n"))

            rounds = live["rounds"]
            self.assertGreaterEqual(len(rounds), 3, rounds)

            # Round 1: FM-1 sends Settings query (cmd 73 = 0x49); 7474.bin replies with Settings (cmd 09)
            r1_fm1 = decode_usb_midi_sysex(rounds[0]["fm1_to_rhythm"])
            r1_cr = decode_usb_midi_sysex(rounds[0]["rhythm_to_fm1"])
            self.assertIn([240, 0, 32, 41, 1, 99, 73, 247], r1_fm1)
            self.assertTrue(any(m[:7] == [240, 0, 32, 41, 1, 99, 9] for m in r1_cr), r1_cr)

            # Round 2: FM-1 sends File session begin (cmd 64 = 0x40); 7474.bin replies with refusal (cmd 05, err 03)
            r2_fm1 = decode_usb_midi_sysex(rounds[1]["fm1_to_rhythm"])
            r2_cr = decode_usb_midi_sysex(rounds[1]["rhythm_to_fm1"])
            self.assertIn([240, 0, 32, 41, 1, 99, 3, 64, 247], r2_fm1)
            self.assertTrue(
                any(m[:8] == [240, 0, 32, 41, 1, 99, 3, 5] and m[-2] == 3 for m in r2_cr),
                r2_cr,
            )

            # Round 3: FM-1 sends File session end (cmd 65 = 0x41); 7474.bin replies with ack (cmd 04)
            r3_fm1 = decode_usb_midi_sysex(rounds[2]["fm1_to_rhythm"])
            r3_cr = decode_usb_midi_sysex(rounds[2]["rhythm_to_fm1"])
            self.assertIn([240, 0, 32, 41, 1, 99, 3, 65, 247], r3_fm1)
            self.assertTrue(any(m[:8] == [240, 0, 32, 41, 1, 99, 3, 4] for m in r3_cr), r3_cr)


if __name__ == "__main__":
    unittest.main()
