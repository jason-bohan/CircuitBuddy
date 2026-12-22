"""Read-only recording comparisons using the checked-in native pack writer."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.afterglow_pack import session
from tools.audit_buddy_play_recording import compare, summarize


class BuddyPlayRecordingAudit(unittest.TestCase):
    def setUp(self):
        self.before = session(96)
        self.after = bytearray(self.before)
        self.pattern = 0x2E4 + 4 * 0x5140 + 7 * 0xA28

    def lock(self, lane, value, step=31, micro=5):
        self.after[self.pattern + 0x128 + 192 * lane + 6 * step + micro] = value

    def test_separates_note_cells_cutoff_level_pan_and_static_trim(self):
        pos = self.pattern + 31 * 8
        self.after[pos:pos + 8] = bytes((72, 6, 33, 101, 7, 255, 0, 0))
        for lane, value in ((6, 48), (10, 0), (11, 100)):
            self.lock(lane, value)
        self.after[0x28D16 + 4 * 41 + 26] = 48
        report = compare(self.before, self.after, (5, 6))
        self.assertEqual(report["outside_selected_tracks"], [])
        row = report["tracks"][0]
        self.assertEqual(row["track"], 5)
        self.assertEqual(row["base_controls"], {"Level": [100, 48]})
        pat = row["patterns"][0]
        self.assertEqual(pat["pattern"], 8)
        self.assertEqual(pat["note_steps"][0]["after"]["microsteps"], [1, 6])
        self.assertEqual(pat["note_steps"][0]["after"]["velocity"], 101)
        self.assertEqual([(x["cc"], x["step"], x["microstep"], x["after"]) for x in pat["locks"]],
                         [(27, 32, 6, 48), (29, 32, 6, 0), (30, 32, 6, 100)])

    def test_other_track_changes_and_removed_lock_are_reported(self):
        self.lock(6, 80)
        first = bytes(self.after)
        self.lock(6, 255)
        report = compare(first, self.after, (6, 7))
        self.assertEqual(report["outside_selected_tracks"], [5])
        lock = report["tracks"][0]["patterns"][0]["locks"][0]
        self.assertEqual((lock["before"], lock["after"]), (80, None))

    def test_unchanged_and_preset_change_not_confused_with_automation(self):
        self.assertEqual(compare(self.before, self.before, (5,))["tracks"], [])
        self.after[0x28CEC + 4] = 99
        report = compare(self.before, self.after, (5,))
        self.assertEqual(report["tracks"][0]["sample_slot"], [4, 99])
        self.assertEqual(report["tracks"][0]["patterns"], [])

    def test_refuses_truncated_wrong_version_or_ambiguous_tracks(self):
        for after, tracks in ((self.before[:-1], (5,)), (self.before, (5, 5)),
                              (self.before, (0,)), (self.before, ())):
            with self.assertRaises(ValueError):
                compare(self.before, after, tracks)
        self.after[8] = 2
        with self.assertRaises(ValueError):
            compare(self.before, self.after, (5,))

    def test_unsupported_lock_cell_is_explicit_and_not_a_cc(self):
        self.lock(6, 0x80)
        pattern = compare(self.before, self.after, (5,))["tracks"][0]["patterns"][0]
        self.assertEqual(pattern["locks"], [])
        self.assertEqual(pattern["unrecognized_lock_cells"], 1)

    def test_summary_distinguishes_added_locks_from_removed_and_base_settings(self):
        self.lock(10, 40)
        before = bytes(self.after)
        self.lock(10, 255)
        self.lock(6, 70)
        self.lock(11, 0)
        pos = self.pattern + 3 * 8
        self.after[pos:pos + 8] = bytes((72, 6, 1, 101, 7, 255, 0, 0))
        self.after[0x28D16 + 4 * 41 + 26] = 48
        self.after[0x28CEC + 1] = 88
        summary = summarize(compare(before, self.after, (5, 6)))
        self.assertIn("Track 5: note steps +1 / changed 0 / removed 0", summary)
        self.assertIn("Cutoff locks: +1 / changed 0 / removed 0", summary)
        self.assertIn("Level locks: +0 / changed 0 / removed 1", summary)
        self.assertIn("Pan locks: +1 / changed 0 / removed 0", summary)
        self.assertIn("Base controls (not automation): Level 100 -> 48", summary)
        self.assertIn("Track 6: no tracked changes", summary)
        self.assertIn("Outside selected tracks: 2", summary)
        self.assertNotIn("recorded by", summary)

    def test_identical_take_is_not_evidence_of_a_recording(self):
        same = compare(self.before, self.before, (5, 6))
        self.assertTrue(same["identical_copies"])
        self.assertIn("Copies are byte-identical", summarize(same))

        # The two files can differ without changes to any monitored track cell.
        self.after[0x293f0] ^= 1
        other = compare(self.before, self.after, (5, 6))
        self.assertFalse(other["identical_copies"])
        self.assertNotIn("Copies are byte-identical", summarize(other))

    def test_cli_reports_json_without_changing_either_saved_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second = (Path(folder) / name for name in ("a.ncs", "b.ncs"))
            self.lock(11, 17)
            first.write_bytes(self.before)
            second.write_bytes(self.after)
            run = subprocess.run([sys.executable, "tools/audit_buddy_play_recording.py",
                                  str(first), str(second), "--tracks", "5", "6"],
                                 capture_output=True, text=True, check=True, timeout=10)
            self.assertEqual(json.loads(run.stdout)["tracks"][0]["track"], 5)
            summary = subprocess.run([sys.executable, "tools/audit_buddy_play_recording.py",
                                      str(first), str(second), "--tracks", "5", "6", "--summary"],
                                     capture_output=True, text=True, check=True, timeout=10)
            self.assertIn("Pan locks: +1 / changed 0 / removed 0", summary.stdout)
            self.assertEqual(first.read_bytes(), self.before)
            self.assertEqual(second.read_bytes(), self.after)
