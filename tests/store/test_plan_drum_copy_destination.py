# SPDX-License-Identifier: MPL-2.0
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[2] / "tools" / "plan_drum_copy_destination.py"


class CopyDestinationTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.pack = self.root / "03_Synthetic copy"
        self.sessions = self.pack / "Sessions"
        self.samples = self.pack / "PCM"
        self.sessions.mkdir(parents=True)
        self.samples.mkdir()
        self.drafts = self.root / "draft-keys.json"
        self.drafts.write_text("[]", encoding="utf-8")
        self.file(self.sessions, "06_Source.ncs")

    def file(self, directory, name):
        (directory / name).write_bytes(b"fixture data; inventory only")

    def call(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), str(self.pack), *args],
                              text=True, capture_output=True, timeout=5)

    def run_plan(self, *, pack=4, code=0, fresh=False):
        draft_args = ["--fresh-browser"] if fresh else ["--draft-keys", str(self.drafts)]
        result = self.call("--pack", str(pack), "--source-project", "7", *draft_args)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def test_old_archive_and_both_draft_types_reserve_native_holes(self):
        for idx in (0, 1, 2, 3, 4, 5, 7):
            self.file(self.sessions, f"{idx:02}_Busy.ncs")
        self.file(self.samples, "00_Jq9-old.WAV")
        self.file(self.samples, "01_PCM.WAV")  # Unnamed or interrupted data occupies a WAV slot.
        self.drafts.write_text(json.dumps([
            "CircuitBuddy.Slots.4.9", "CircuitBuddy.Jacquard.4.10",
            "CircuitBuddy.Slots.5.11", "CircuitBuddy.Jacquard.4.011",
        ]), encoding="utf-8")
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        report = self.run_plan()
        self.assertEqual(report["first_native_hole"], 9)
        self.assertEqual(report["candidate"], {"project": 12, "project_slot": 11,
                                              "sample_slot": 2, "archive_prefix": "JQ12-"})
        self.assertFalse(report["first_native_hole_matches_candidate"])
        self.assertEqual(report["blocked_empty_projects"], [
            {"project": 9, "reasons": ["Buddy archive"]},
            {"project": 10, "reasons": ["Buddy rack draft"]},
            {"project": 11, "reasons": ["Buddy phrase draft"]},
        ])
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_full_wav_bank_prevents_pair_even_with_free_project(self):
        for idx in range(128):
            self.file(self.samples, f"{idx:02}_Sample.wav")
        report = self.run_plan(code=1)
        self.assertEqual(report["first_native_hole"], 1)
        self.assertIsNone(report["candidate"])
        self.assertEqual(report["blockers"], ["No free WAV slot for the Buddy archive."])

    def test_last_usable_native_and_wav_slots(self):
        for idx in range(63):
            if idx != 6:
                self.file(self.sessions, f"{idx:02}_Busy.ncs")
        for idx in range(127):
            self.file(self.samples, f"{idx:02}_Sample.wav")
        report = self.run_plan(fresh=True)
        self.assertEqual(report["candidate"], {"project": 64, "project_slot": 63,
                                              "sample_slot": 127, "archive_prefix": "JQ64-"})
        self.assertTrue(report["first_native_hole_matches_candidate"])
        self.assertEqual(report["draft_basis"], "explicit fresh browser")
        self.file(self.sessions, "63_Last.ncs")
        self.assertEqual(self.run_plan(code=1)["blockers"], ["No fresh project slot."])

    def test_refuses_uncertain_inventory_and_factory_pack(self):
        def refused(pack="4", source="7", draft_args=None, error=""):
            args = ["--draft-keys", str(self.drafts)] if draft_args is None else draft_args
            r = self.call("--pack", pack, "--source-project", source, *args)
            self.assertEqual(r.returncode, 2, r.stderr + r.stdout)
            self.assertEqual(r.stdout, "")
            self.assertIn(error, r.stderr)

        refused(pack="0", error="SD pack")
        refused(source="8", error="source project")
        refused(draft_args=[], error="--fresh-browser")
        self.drafts.write_text('{"CircuitBuddy.Slots.4.2":"not keys only"}', encoding="utf-8")
        refused(error="list of keys")
        self.drafts.write_text("[]", encoding="utf-8")
        self.file(self.samples, "stray.wav")
        refused(error="Unrecognized sample filename")
        (self.samples / "stray.wav").unlink()
        self.file(self.samples, "00_One.wav")
        self.file(self.samples, "000_Duplicate.wav")
        refused(error="Duplicate sample slot")
        (self.samples / "000_Duplicate.wav").unlink()
        self.samples.rename(self.pack / "missing")
        refused(error="Missing or unsafe PCM directory")


if __name__ == "__main__":
    unittest.main()
