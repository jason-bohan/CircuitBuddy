import contextlib
import hashlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import backup_check
import project_store
from backup_check import CHANGED, MISSING, OK, UNVERIFIED, check_backup, exit_code
from project_store import save


def wav(frames, level=0):
    """Minimal mono 16-bit RIFF/WAVE; level makes otherwise equal takes differ."""
    data = level.to_bytes(2, "little", signed=True) * frames
    fmt = (1).to_bytes(2, "little") + (1).to_bytes(2, "little") + (22050).to_bytes(4, "little") \
        + (44100).to_bytes(4, "little") + (2).to_bytes(2, "little") + (16).to_bytes(2, "little")
    body = b"WAVE" + b"fmt " + len(fmt).to_bytes(4, "little") + fmt + b"data" + len(data).to_bytes(4, "little") + data
    return b"RIFF" + len(body).to_bytes(4, "little") + body


def phrase(**notes):
    return {"version": 1, "bars": 1, "automation": {},
            "notes": {s[1:]: {"pitch": p, "velocity": 100, "gate": 12} for s, p in notes.items()}}


def snapshot(root):
    """Every path with its size, mtime and content hash."""
    state = {}
    for directory, dirs, files in os.walk(root):
        for name in dirs + files:
            path = Path(directory) / name
            st = path.stat()
            content = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "dir"
            state[path.relative_to(root).as_posix()] = (st.st_size if path.is_file() else 0, st.st_mtime_ns, content)
    return state


class BackupCheckTest(unittest.TestCase):
    """Two songs on one card copy with like-named takes, one missing and one changed file."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        S = project_store
        self.snare_bytes = wav(3000, 5)  # identical bytes in both songs

        # Song A: revision 1 holds kick; revision 2 adds snare, whose file is then lost.
        self.a = self.root / "CircuitBuddy" / "Night-4"
        self.rhythm_a = {"pack": "Night", "slot": 4}
        save(self.a, {"name": "Pocket break"}, self.rhythm_a, takes={"kick": wav(2000, 1)})
        save(self.a, {"name": "Pocket break"}, self.rhythm_a, takes={"snare": self.snare_bytes}, keep_audio=["kick"])
        self.a_snare = self.a / "audio" / f"{project_store.digest(self.snare_bytes)}.wav"
        self.a_snare.unlink()

        # Song B: same take names, its own kick, the same snare bytes, and native sample references.
        self.b = self.root / "CircuitBuddy" / "Day-2"
        self.rhythm_b = {"pack": "Day", "slot": 2, "sample_digests": {"12": "kick-909"}}
        engines = [
            {"type": S.DRUM, "phrase": phrase(s0=36)},
            {"type": S.WTS, "patch": [48, 3, 70]},
            {"type": S.RESAMPLE, "take": "kick", "phrase": phrase(s0=60)},
            {"type": S.RESAMPLE, "take": "snare", "phrase": phrase(s4=60)},
            None, None,
            {"type": S.DRUM, "samples": [0, 1, 2, 3, 4, 5, 6, 7], "phrase": phrase()},
            None,
        ]
        self.b_kick = wav(2500, 9)
        save(self.b, {"name": "Groove", "engines": engines}, self.rhythm_b,
             takes={"kick": self.b_kick, "snare": self.snare_bytes})
        changed = self.b / "audio" / f"{project_store.digest(self.b_kick)}.wav"
        changed.write_bytes(wav(2500, 10))  # same size and name, different content

    def by_name(self, reports):
        return {r["name"]: r for r in reports}

    def statuses(self, report):
        return {name: status for name, _, status in report["audio"]}

    def test_reports_both_songs_without_writing(self):
        before = snapshot(self.root)
        reports = self.by_name(check_backup(self.root))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = backup_check.main([str(self.root)])
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(code, 1)
        self.assertEqual(set(reports), {"Pocket break", "Groove"})
        text = out.getvalue()
        self.assertIn("Project: Pocket break", text)
        self.assertIn("Project: Groove", text)
        self.assertIn("MISSING    take snare", text)
        self.assertIn("CHANGED    take kick", text)

    def test_missing_take_is_not_satisfied_by_like_named_file_elsewhere(self):
        a = self.by_name(check_backup(self.root))["Pocket break"]
        self.assertEqual(self.statuses(a), {"kick": OK, "snare": MISSING})
        self.assertTrue(any(p.name == self.a_snare.name for p in self.root.rglob("*.wav")))
        self.assertEqual((a["newest"], a["proven"]), (2, 1))  # older revision is complete
        self.assertEqual(a["native"], [])

    def test_changed_take_and_native_references(self):
        b = self.by_name(check_backup(self.root))["Groove"]
        self.assertEqual(self.statuses(b), {"kick": CHANGED, "snare": OK})
        self.assertEqual((b["newest"], b["proven"]), (1, None))
        self.assertEqual([s for _, s in b["native"]], [UNVERIFIED, UNVERIFIED])
        self.assertIn("kick-909", b["native"][0][0])
        self.assertIn("Track 7", b["native"][1][0])

    def test_project_filter_and_exit_codes(self):
        self.assertEqual([r["name"] for r in check_backup(self.root, "Pocket break")], ["Pocket break"])
        self.assertEqual([r["name"] for r in check_backup(self.root, "Day-2")], ["Groove"])
        self.assertEqual(check_backup(self.root, "Nope"), [])
        self.assertEqual(exit_code([]), 1)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(backup_check.main([str(self.root), "Pocket break"]), 1)
            self.assertEqual(backup_check.main([str(self.root), "Nope"]), 1)
            self.assertEqual(backup_check.main([str(self.root / "absent")]), 1)

    def test_complete_song_is_zero_and_native_only_is_two(self):
        clean = self.root / "clean"
        save(clean / "Plain", {"name": "Plain"}, {"pack": "Night", "slot": 1}, takes={"kick": wav(100, 2)})
        save(clean / "Native", {"name": "Native"}, {"pack": "Night", "slot": 2, "sample_digests": {"3": "x"}})
        before = snapshot(self.root)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(backup_check.main([str(clean), "Plain"]), 0)
            self.assertEqual(backup_check.main([str(clean), "Native"]), 2)
            self.assertEqual(backup_check.main([str(clean)]), 2)
        plain = check_backup(clean, "Plain")[0]
        self.assertEqual((self.statuses(plain), plain["proven"]), ({"kick": OK}, 1))
        self.assertEqual(snapshot(self.root), before)

    def test_unreadable_project_is_reported_not_repaired(self):
        broken = self.root / "broken"
        broken.mkdir()
        (broken / "song-0.json").write_bytes(b"broken")
        before = snapshot(self.root)
        report = check_backup(self.root, "broken")[0]
        self.assertIsNone(report["proven"])
        self.assertIn("No readable project revision", report["error"])
        self.assertEqual(exit_code([report]), 1)
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual((broken / "song-0.json").read_bytes(), b"broken")


if __name__ == "__main__":
    unittest.main()
