"""Executable Connection Rehearsal fixture tests (LCD + MIDI trace side by side)."""
import importlib.util
from pathlib import Path
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
REHEARSAL_MOD = REPO_ROOT / "tools/emulation_dashboard/rehearsal.py"
spec = importlib.util.spec_from_file_location("rehearsal", REHEARSAL_MOD)
rehearsal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rehearsal)


@unittest.skipUnless(rehearsal.DEFAULT_HOST_BIN.is_file(), "build the CircuitBuddy host simulator first")
class RehearsalFixtureTest(unittest.TestCase):
    def test_step_through_hold_env_connect_read_unplug_reconnect(self):
        session = rehearsal.RehearsalSession()
        initial = session.snapshot()
        self.assertEqual(initial["mode"], "direct_usb")
        self.assertEqual(initial["current_index"], -1)
        self.assertEqual(initial["evidence"], "fixture")
        self.assertEqual(initial["physical_checks"], {
            "cable": "unverified",
            "dock_power": "unverified",
            "audio": "unverified",
        })

        # 1. Hold ENV -> Looking for Rhythm
        s0 = session.next_step()
        self.assertEqual(s0["current_step"]["id"], "hold_env")
        self.assertEqual(s0["current_step"]["status"], "Passed")
        self.assertEqual(s0["current_step"]["evidence"], "fixture")
        self.assertFalse(s0["lcd"]["connected"])
        self.assertEqual(s0["lcd"]["status_text"], "Looking for Rhythm")
        self.assertTrue((session.lcd_bytes() or b"").startswith(b"\x89PNG\r\n\x1a\n"))

        # 2. Connect -> Rhythm connected + inquiry MIDI trace
        s1 = session.next_step()
        self.assertEqual(s1["current_step"]["id"], "connect_rhythm")
        self.assertEqual(s1["current_step"]["status"], "Passed")
        self.assertTrue(s1["lcd"]["connected"])
        self.assertTrue(s1["rhythm"]["connected"])
        self.assertEqual(s1["lcd"]["status_text"], "Rhythm connected")
        self.assertEqual(s1["midi_trace"], [])

        # 3. Read a named disposable pack + 4. Tap drum row
        s2 = session.next_step()
        self.assertEqual(s2["current_step"]["id"], "read_disposable_pack")
        self.assertEqual(s2["current_step"]["status"], "Passed")
        self.assertEqual(s2["lcd"]["pack_name"], "04_Backbeat.ncs")
        self.assertEqual(s2["lcd"]["slot"], 37)
        self.assertTrue(any("F0 00 20 29 01 63 49 F7" == m["hex"] for m in s2["midi_trace"]))

        s3 = session.next_step()
        self.assertEqual(s3["current_step"]["id"], "tap_drum_row")
        self.assertEqual(s3["current_step"]["status"], "Passed")
        self.assertEqual(s3["lcd"]["page"], 8)
        self.assertEqual(s3["lcd"]["slot"], 37)
        self.assertEqual(s3["lcd"]["peak"], 127)
        self.assertEqual(s3["lcd"]["sample_name"], "37_Backbeat Kick.wav")
        self.assertEqual(s3["rhythm"]["sample_name"], "37_Backbeat Kick.wav")
        self.assertTrue(any("File read open" in m["summary"] for m in s3["midi_trace"]))

        # Phase 3 steps require PC bridge in direct_usb / powered_dock (never substituted)
        s4 = session.next_step()
        self.assertEqual(s4["current_step"]["id"], "track2_follow")
        self.assertEqual(s4["current_step"]["status"], "Requires PC bridge")
        self.assertTrue(s4["current_step"]["requires_pc_bridge"])

        s4_dock = session.set_mode("powered_dock")
        self.assertEqual(s4_dock["current_step"]["status"], "Requires PC bridge")
        self.assertIn("analog out", s4_dock["audio_note"])

        s4_bridge = session.set_mode("pc_bridge")
        self.assertEqual(s4_bridge["current_step"]["status"], "Bench required")

        session.set_mode("direct_usb")
        session.next_step()  # wts_both_faces
        session.next_step()  # back_to_kit_overlap

        # 5. Unplug during read -> no stuck job or stale pack/sample name
        s7 = session.next_step()
        self.assertEqual(s7["current_step"]["id"], "unplug_during_read")
        self.assertEqual(s7["current_step"]["status"], "Passed")
        self.assertFalse(s7["lcd"]["connected"])
        self.assertEqual(s7["lcd"]["job"], 0)
        self.assertEqual(s7["lcd"]["slot"], 37)
        self.assertEqual(s7["lcd"]["sample_name"], "37_Backbeat Kick.wav")

        # 6. Reconnect & repeat read -> new pack & sample
        s8 = session.next_step()
        self.assertEqual(s8["current_step"]["id"], "reconnect_repeat_read")
        self.assertEqual(s8["current_step"]["status"], "Passed")
        self.assertTrue(s8["lcd"]["connected"])
        self.assertEqual(s8["lcd"]["pack_name"], "09_Second.ncs")
        self.assertEqual(s8["lcd"]["sample_name"], "52_New.wav")
        self.assertEqual(s8["lcd"]["slot"], 52)
        self.assertEqual(s8["lcd"]["peak"], 16383)
        self.assertEqual(s8["physical_checks"]["cable"], "unverified")
        self.assertEqual(s8["physical_checks"]["audio"], "unverified")

        # Repeat & Reset
        rev_before = s8["lcd"]["revision"]
        s8_repeat = session.repeat()
        self.assertEqual(s8_repeat["current_step"]["id"], "reconnect_repeat_read")
        self.assertEqual(s8_repeat["lcd"]["revision"], rev_before + 1)

        reset_state = session.reset()
        self.assertEqual(reset_state["current_index"], -1)
        self.assertEqual(reset_state["midi_trace"], [])
        self.assertIsNone(session.lcd_bytes())

    def test_invalid_mode_raises(self):
        session = rehearsal.RehearsalSession()
        with self.assertRaises(ValueError):
            session.set_mode("bluetooth_magic")
