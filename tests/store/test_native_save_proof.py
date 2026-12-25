"""Native SAVE copied-file acceptance checks, not a physical SAVE."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.rhythm_project_format import blank_project, pattern_offset

SCRIPT = ROOT / "tools" / "native_save_proof.py"


class NativeSaveProof(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.dirs = {key: self.root / key / "Sessions"
                     for key in ("before", "cancelled", "saved", "cold")}
        self.source = blank_project()
        self.source[8:12] = (1).to_bytes(4, "little")
        self.target = bytearray(self.source)
        self.at = pattern_offset(0, 0) + 8 * 3 + 2
        self.target[self.at] = 0x20
        self.neighbor = bytearray(self.source)
        self.neighbor[16:20] = b"Keep"
        for name, directory in self.dirs.items():
            directory.mkdir(parents=True)
            (directory / "05_Source.ncs").write_bytes(self.source)
            (directory / "10_Keep.ncs").write_bytes(self.neighbor)
            if name in ("saved", "cold"):
                (directory / "06_Target.ncs").write_bytes(self.target)

    def run_proof(self, expect="on", directories=None):
        args = [sys.executable, str(SCRIPT)]
        for key, folder in (directories or self.dirs).items():
            args += ["--" + key, str(folder)]
        args += ["--source", "6", "--destination", "7", "--track", "1",
                 "--pattern", "1", "--step", "4", "--expect", expect]
        return subprocess.run(args, capture_output=True, text=True, check=False)

    def reject(self, reason):
        result = self.run_proof()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(reason, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_positive_control_and_no_writes(self):
        before = {str(f): f.read_bytes() for d in self.dirs.values() for f in d.iterdir()}
        result = self.run_proof()
        self.assertEqual(result.returncode, 0, result.stderr)
        proof = json.loads(result.stdout)
        self.assertEqual(proof["state"], "native-save-copy-check-passed")
        self.assertEqual(proof["scope"], "copied-native-bytes-only")
        self.assertEqual(proof["physicalGesture"], "unverified")
        self.assertEqual(proof["appliedProject"], "unverified")
        self.assertEqual(proof["step"], {"track": 1, "pattern": 1, "step": 4,
                                         "before": 0, "saved": 32, "cold": 32})
        self.assertEqual(proof["source"]["slot"], 6)
        self.assertEqual(proof["destination"]["slot"], 7)
        self.assertEqual(proof["unchangedSlots"], [6, 11])
        self.assertEqual({str(f): f.read_bytes() for d in self.dirs.values() for f in d.iterdir()}, before)

    def test_cancelled_save_must_not_create_destination(self):
        (self.dirs["cancelled"] / "06_Target.ncs").write_bytes(self.target)
        self.reject("cancelled inventory")

    def test_new_save_must_not_overwrite_source_or_neighbor(self):
        for file in ("05_Source.ncs", "10_Keep.ncs"):
            with self.subTest(file=file):
                path = self.dirs["saved"] / file
                old = path.read_bytes()
                path.write_bytes(self.target)
                self.reject("original native file changed")
                path.write_bytes(old)

    def test_occupied_slot_is_not_new(self):
        (self.dirs["before"] / "06_Previous.ncs").write_bytes(self.source)
        (self.dirs["cancelled"] / "06_Previous.ncs").write_bytes(self.source)
        self.reject("destination already existed")

    def test_wrong_or_stale_edit(self):
        for stage in ("saved", "cold"):
            (self.dirs[stage] / "06_Target.ncs").write_bytes(self.source)
        self.reject("expected step toggle")

    def test_extra_unrelated_hit_is_not_single_step_control(self):
        changed = bytearray(self.target)
        changed[pattern_offset(7, 7) + 31*8 + 2] = 1
        for stage in ("saved", "cold"):
            (self.dirs[stage] / "06_Target.ncs").write_bytes(changed)
        self.reject("non-target step mask changed")

    def test_cold_copy_must_match_saved_file(self):
        changed = bytearray(self.target)
        changed[20] = 5
        (self.dirs["cold"] / "06_Target.ncs").write_bytes(changed)
        self.reject("cold inventory or bytes changed")

    def test_duplicate_and_malformed_slots_refuse(self):
        path = self.dirs["saved"] / "06_Duplicate.ncs"
        path.write_bytes(self.target)
        self.reject("duplicate native slot")
        path.unlink()
        (self.dirs["saved"] / "bad.ncs").write_bytes(self.target)
        self.reject("invalid native filename")

    def test_unsupported_native_image_refuses(self):
        invalid = bytearray(self.target)
        invalid[8] = 2
        (self.dirs["saved"] / "06_Target.ncs").write_bytes(invalid)
        self.reject("unsupported or incomplete RUSE v1")

    def test_independent_snapshots_must_not_alias(self):
        result = self.run_proof(directories={**self.dirs, "cold": self.dirs["saved"]})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("distinct independent copy directories", result.stderr)

    def test_removed_step_is_valid_positive_control(self):
        on = bytearray(self.source)
        on[self.at] = 0x01
        for directory in self.dirs.values():
            (directory / "05_Source.ncs").write_bytes(on)
        for stage in ("saved", "cold"):
            (self.dirs[stage] / "06_Target.ncs").write_bytes(self.source)
        result = self.run_proof(expect="off")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["step"]["saved"], 0)

    def test_aliased_native_files_refuse(self):
        path = self.dirs["cold"] / "06_Target.ncs"
        path.unlink()
        os.link(self.dirs["saved"] / "06_Target.ncs", path)
        self.reject("aliased native file")

    def test_removed_or_unrelated_new_slot_refuses(self):
        path = self.dirs["saved"] / "10_Keep.ncs"
        path.unlink()
        self.reject("saved inventory must add only")
        path.write_bytes(self.neighbor)
        (self.dirs["saved"] / "11_Unrelated.ncs").write_bytes(self.source)
        self.reject("saved inventory must add only")

    def test_cancel_changes_original_without_new_slot(self):
        (self.dirs["cancelled"] / "05_Source.ncs").write_bytes(self.target)
        self.reject("cancelled inventory")

    def test_high_bits_are_not_a_hit(self):
        invalid = bytearray(self.source)
        invalid[self.at] = 0x80
        for stage in ("saved", "cold"):
            (self.dirs[stage] / "06_Target.ncs").write_bytes(invalid)
        self.reject("expected step toggle")


if __name__ == "__main__":
    unittest.main()
