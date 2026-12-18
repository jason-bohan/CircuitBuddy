"""Live 1:1 step-through tests against Renode (Circuit Rhythm 7474.bin) + circuitbuddy_host (FM-1)."""
import sys
from pathlib import Path
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
RHYTHM_RENODE_DIR = REPO_ROOT / "tools" / "rhythm-renode"
if str(RHYTHM_RENODE_DIR) not in sys.path:
    sys.path.insert(0, str(RHYTHM_RENODE_DIR))

from live_usb_bridge import (  # noqa: E402
    LiveRhythmBridge,
    decode_usb_midi_sysex,
    encode_midi_bytes_to_usb_packets,
    live_emulators_available,
    run_circuitbuddy_host,
    run_live_exchange,
)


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
