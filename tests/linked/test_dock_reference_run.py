"""Compiled test-hub evidence and local export checks, without physical devices."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dock_reference_run as run

try:
    import unicorn
except ImportError:
    unicorn = None


@unittest.skipUnless(unicorn and sys.platform == "linux", "test hub requires Linux and Unicorn")
class CompiledDockReference(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.host = run.build_serve_host(folder.name, hub=True)

    def test_deliberate_selection_with_a_synthetic_card(self):
        for case in run.CASES:
            with self.subTest(case=case):
                report = run.exercise(self.host, case)
                counts = report["counts"]
                self.assertEqual(report["case"], case)
                self.assertEqual(report["dropped"], 0)
                self.assertEqual(report["bp_ready"], 2 if case == "ready" else 0)
                self.assertGreater(counts["R->F BP_MASK"], 0)
                self.assertEqual(counts["F->R FILE_BEGIN"], counts["F->R FILE_END"])
                self.assertNotIn("F->R FILE_WRITE", counts)
                self.assertNotIn("F->R TRANSPORT", counts)
                self.assertNotIn("F->R clock", counts)
                self.assertNotRegex(json.dumps(report), r"Blunt|Gilt|\.wav|Linked Pack")
                if case in ("refusal", "timeout"):
                    self.assertNotIn("F->R DIRECTORY", counts)
                    self.assertNotIn("F->R note_on", counts)
                    self.assertEqual("R->F FILE_RESULT" in counts, case == "refusal")
                else:
                    self.assertGreater(counts["R->F DIRECTORY_ENTRY"], 0)
                    self.assertEqual(counts["F->R note_on"], 1)
                    self.assertEqual(counts.get("F->R note_off", 0), int(case == "ready"))
                    self.assertEqual(counts["R->F TRANSPORT"], 2 if case == "ready" else 1)


class Export(unittest.TestCase):
    @patch.object(run, "build_serve_host", return_value=None)
    def test_exclusive_json_file_and_quiet_errors(self, _build):
        errors = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stderr(errors):
            out = Path(folder) / "dock.json"
            args = ["--case", "timeout", "--out", str(out)]
            with patch.object(run, "exercise", return_value={"case": "timeout"}):
                self.assertEqual(run.main(args), 0)
            with patch.object(run, "exercise", return_value={"case": "other"}):
                with self.assertRaises(SystemExit):
                    run.main(args)
            self.assertEqual(json.loads(out.read_text()), {"case": "timeout"})
            with patch.object(run, "exercise", side_effect=AssertionError("private MIDI bytes")):
                with self.assertRaises(SystemExit):
                    run.main([])
            self.assertNotIn("private MIDI bytes", errors.getvalue())
