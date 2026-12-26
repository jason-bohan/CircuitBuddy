# SPDX-License-Identifier: MPL-2.0
"""CI runs tools/check_all.py --shard K/N in N jobs: together they must run every suite once."""
import json
import sys
import unittest
import tempfile
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import check_all  # noqa: E402
import update_check_times  # noqa: E402


class Shards(unittest.TestCase):
    def test_parts_cover_every_suite_once(self):
        every = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").rglob("test_*.py"))
        self.assertIsNone(check_all.shard_tests(1, 1))
        for shards in (2, 5, 12, 36):
            parts = [check_all.shard_tests(k, shards) for k in range(1, shards + 1)]
            items = sorted(t for part in parts for t in part)
            self.assertEqual(len(items), len(set(items)), shards)
            self.assertEqual(sorted({t.split("::")[0] for t in items}), every, shards)
            pieces = {}
            for item in items:
                if "::" in item:
                    path, piece = item.split("::")
                    k, m = (int(x) for x in piece.split("/"))
                    pieces.setdefault((path, m), set()).add(k)
                else:
                    self.assertFalse(any(t.startswith(item + "::") for t in items), item)
            for (path, m), ks in pieces.items():
                self.assertEqual(ks, set(range(1, m + 1)), path)
            self.assertTrue(all(parts), f"an empty part of {shards}")

    def test_pieces_are_the_whole_suite(self):
        # Piece k of m is every m-th test id: together the pieces hold each test exactly once.
        path = "tests/store/test_check_all_shards.py"
        whole = [t.id() for t in check_all.piece_ids(path, 1, 1)]
        self.assertGreater(len(whole), 2)
        for m in (2, 3, 7):
            ids = [t.id() for k in range(1, m + 1) for t in check_all.piece_ids(path, k, m)]
            self.assertEqual(sorted(ids), sorted(whole), m)

    def test_timings_table_is_well_formed(self):
        # A renamed or deleted suite left in the table is ignored by the split (it only skews it a
        # little until tools/update_check_times.py runs again), so it must not fail CI for whoever
        # renamed it: check only that the table is suite paths with positive seconds.
        table = json.loads((ROOT / "tools/check_times.json").read_text())
        self.assertTrue(table)
        for name, seconds in table.items():
            self.assertRegex(name, r"^tests/.+/test_[^/]+\.py$")
            self.assertGreater(seconds, 0, name)

    def test_workers_are_isolated_and_any_failure_propagates(self):
        for failed in ("", "2/36", "14/36", "26/36"):
            with tempfile.TemporaryDirectory() as tmp, patch.object(check_all, "ROOT", Path(tmp)):
                script = Path(tmp) / "tools/check_all.py"
                script.parent.mkdir()
                (script.parent / "check_times.json").write_text("{}")
                script.write_text(f"""import sys
from pathlib import Path
part = sys.argv[sys.argv.index("--shard") + 1]
assert part in ("2/36", "14/36", "26/36")
with open("built", "x") as out:
    out.write(part)
sys.exit(int(part == {failed!r}))
""")
                self.assertEqual(check_all.run_workers(2, 12, 3), int(bool(failed)))
                self.assertEqual((Path(tmp) / "built").read_text(), "2/36")

    def test_audio_benchmark_runs_once_after_workers_and_can_fail_job(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(check_all, "ROOT", Path(tmp)):
            root = Path(tmp)
            (root / "tools").mkdir()
            (root / "tools/check_times.json").write_text("{}")
            (root / "tools/check_all.py").write_text("""import sys
assert "--worker" in sys.argv
""")
            audio = root / check_all.AUDIO_BUDGET
            audio.parent.mkdir(parents=True)
            audio.touch()
            # With no other suites the benchmark is scheduled on part 2.
            with patch("subprocess.run") as run:
                run.return_value.returncode = 1
                self.assertEqual(check_all.run_workers(1, 2, 2), 0)
                run.assert_not_called()
                self.assertEqual(check_all.run_workers(2, 2, 2), 1)
                run.assert_called_once()
                self.assertIn(audio.name, run.call_args.args[0])

    def test_interleaved_and_legacy_timings(self):
        log = """2026-01-01T01:00:00.000Z [1/24] === tests/a.py::1/2
2026-01-01T01:00:02.000Z [13/24] === tests/a.py::2/2
2026-01-01T01:00:05.000Z [1/24] === summary
2026-01-01T01:00:10.000Z [13/24] === summary"""
        self.assertEqual(update_check_times.suite_times(log), {"tests/a.py": 13})
        self.assertEqual(update_check_times.suite_times(log.replace("[1/24] ", "")), {"tests/a.py": 13})

    def test_ci_runs_every_part(self):
        # The workflow's matrix must list parts 1..N for the N it passes to --shard.
        workflow = (ROOT / ".github/workflows/check.yml").read_text()
        import re
        shards = int(re.search(r"python tools/check_all.py --shard \$\{\{ matrix.part \}\}/(\d+)", workflow)[1])
        self.assertIn(f"part: [{', '.join(str(k) for k in range(1, shards + 1))}]", workflow)


if __name__ == "__main__":
    unittest.main()
