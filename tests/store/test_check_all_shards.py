# SPDX-License-Identifier: MPL-2.0
"""CI runs tools/check_all.py --shard K/N in N jobs: together they must run every suite once."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import check_all  # noqa: E402


class Shards(unittest.TestCase):
    def test_parts_cover_every_suite_once(self):
        every = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").rglob("test_*.py"))
        self.assertIsNone(check_all.shard_tests(1, 1))
        for shards in (2, 4, 5):
            parts = [check_all.shard_tests(k, shards) for k in range(1, shards + 1)]
            self.assertEqual(sorted(t for part in parts for t in part), every, shards)
            self.assertTrue(all(parts), f"an empty part of {shards}")

    def test_timings_name_real_suites(self):
        # A renamed or deleted suite left in the table would only skew the split, so keep it tidy.
        for name in json.loads((ROOT / "tools/check_times.json").read_text()):
            self.assertTrue((ROOT / name).is_file(), name)

    def test_ci_runs_every_part(self):
        # The workflow's matrix must list parts 1..N for the N it passes to --shard.
        workflow = (ROOT / ".github/workflows/check.yml").read_text()
        self.assertIn("python tools/check_all.py --shard ${{ matrix.part }}/5", workflow)
        self.assertIn("part: [1, 2, 3, 4, 5]", workflow)


if __name__ == "__main__":
    unittest.main()
