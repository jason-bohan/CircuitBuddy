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
        for shards in (2, 5, 12):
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

    def test_ci_runs_every_part(self):
        # The workflow's matrix must list parts 1..N for the N it passes to --shard.
        workflow = (ROOT / ".github/workflows/check.yml").read_text()
        import re
        shards = int(re.search(r"python tools/check_all.py --shard \$\{\{ matrix.part \}\}/(\d+)", workflow)[1])
        self.assertIn(f"part: [{', '.join(str(k) for k in range(1, shards + 1))}]", workflow)


if __name__ == "__main__":
    unittest.main()
