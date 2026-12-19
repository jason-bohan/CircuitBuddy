import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup_check
import backup_recover
import project_store
from backup_recover import MANIFEST, RecoveryError, recover
from project_store import save
from test_backup_check import phrase, snapshot, wav


def quiet():
    return contextlib.redirect_stdout(io.StringIO())


class BackupRecoverTest(unittest.TestCase):
    """The two-song card copy from test_backup_check, plus one clean song with a Resample take."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.root = self.work / "Rhythm-2026-12-12"
        self.out = self.work / "Recovered"
        self.out.mkdir()
        S = project_store

        # Pocket break: revision 1 holds kick; revision 2 adds snare, whose file is then lost.
        self.a = self.root / "CircuitBuddy" / "Night-4"
        self.rhythm_a = {"pack": "Night", "slot": 4, "sample_digests": {"3": "clap-808"}}
        self.kick = wav(2000, 1)
        self.snare = wav(3000, 5)
        save(self.a, {"name": "Pocket break"}, self.rhythm_a, takes={"kick": self.kick})
        save(self.a, {"name": "Pocket break"}, self.rhythm_a, takes={"snare": self.snare}, keep_audio=["kick"])
        (self.a / "audio" / f"{S.digest(self.snare)}.wav").unlink()

        # Groove: like-named takes, its kick changed in place: no proven revision.
        self.b = self.root / "CircuitBuddy" / "Day-2"
        b_kick = wav(2500, 9)
        save(self.b, {"name": "Groove"}, {"pack": "Day", "slot": 2}, takes={"kick": b_kick, "snare": self.snare})
        (self.b / "audio" / f"{S.digest(b_kick)}.wav").write_bytes(wav(2500, 10))

        # Organ loop: a complete song whose engines need the take to load.
        self.c = self.root / "CircuitBuddy" / "Organ-1"
        self.rhythm_c = {"pack": "Organ", "slot": 1}
        self.engines = [
            {"type": S.DRUM, "phrase": phrase(s0=36)},
            {"type": S.WTS, "patch": [48, 3, 70]},
            {"type": S.RESAMPLE, "take": "hit", "phrase": phrase(s0=60)},
            None, None,
            {"type": S.DRUM, "samples": [0, 1, 2, 3, 4, 5, 6, 7], "phrase": phrase()},
        ]
        self.hit = wav(1500, 3)
        save(self.c, {"name": "Organ loop", "engines": self.engines}, self.rhythm_c, takes={"hit": self.hit})
        self.before = snapshot(self.root)

    def tearDown(self):
        self.assertEqual(snapshot(self.root), self.before, "the source backup changed")

    def recover(self, project, dest, **kw):
        with quiet() as out:
            result = recover(self.root, dest, project, **kw)
        return result, out.getvalue()

    def manifest(self, dest):
        return json.loads((dest / MANIFEST).read_bytes())

    def assertNoDestination(self, dest):
        self.assertFalse(dest.exists())
        self.assertEqual([p.name for p in dest.parent.iterdir() if p.name.startswith(f".{dest.name}")], [])

    def test_recovers_proven_older_revision_and_leaves_out_missing_take(self):
        dest = self.out / "Pocket"
        result, text = self.recover("Pocket break", dest)
        # The review is printed first, then the plan.
        self.assertLess(text.index("Project: Pocket break"), text.index("Copying Pocket break revision 1"))
        self.assertIn("MISSING    take snare", text)
        kick_file = f"audio/{project_store.digest(self.kick)}.wav"
        files = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
        self.assertEqual(files, sorted([kick_file, MANIFEST, result["plan"]["song_file"]]))
        self.assertEqual((dest / kick_file).read_bytes(), self.kick)
        song, revision, damaged = project_store.load(dest, self.rhythm_a)
        self.assertEqual((song, revision, damaged), ({"name": "Pocket break"}, 1, False))
        self.assertEqual(project_store.load_audio(dest, "kick"), self.kick)
        m = self.manifest(dest)
        self.assertEqual((m["project"], m["revision"], m["newest_revision"]), ("Pocket break", 1, 2))
        self.assertEqual([t["take"] for t in m["recovered_takes"]], ["kick"])
        self.assertEqual([(t["take"], t["status"]) for t in m["left_out"]["takes"]], [("snare", "MISSING")])
        self.assertEqual([n["status"] for n in m["left_out"]["native"]], ["UNVERIFIED"])
        self.assertIn("clap-808", m["left_out"]["native"][0]["reference"])
        self.assertTrue(all(project_store.digest((dest / f["file"]).read_bytes()) == f["sha256"] for f in m["recovered"]))

    def test_recovers_engine_song_without_native_samples(self):
        dest = self.out / "Organ"
        self.recover("Organ loop", dest)
        song, revision, _ = project_store.load(dest, self.rhythm_c)
        self.assertEqual((song["engines"], revision), (self.engines, 1))
        self.assertEqual(project_store.load_audio(dest, "hit"), self.hit)
        m = self.manifest(dest)
        self.assertEqual(m["left_out"]["takes"], [])
        self.assertEqual([n["status"] for n in m["left_out"]["native"]], ["UNVERIFIED"])
        self.assertIn("Track 6", m["left_out"]["native"][0]["reference"])
        self.assertEqual(sorted(p.name for p in (dest / "audio").iterdir()), [f"{project_store.digest(self.hit)}.wav"])

    def test_ok_take_of_incomplete_newer_revision_is_listed_not_copied(self):
        late = wav(1800, 7)
        save(self.a, {"name": "Pocket break"}, self.rhythm_a, takes={"late": late}, keep_audio=["kick"])
        # Revision 3 is complete, so lose its new take to make revision 1 the proven one again.
        (self.a / "audio" / f"{project_store.digest(late)}.wav").write_bytes(wav(1800, 8))
        self.before = snapshot(self.root)
        dest = self.out / "Pocket"
        self.recover("Pocket break", dest)
        m = self.manifest(dest)
        self.assertEqual(m["revision"], 1)
        self.assertEqual({t["take"]: t["status"] for t in m["left_out"]["takes"]}, {"late": "CHANGED"})
        self.assertEqual([t["take"] for t in m["recovered_takes"]], ["kick"])

    def test_dry_run_shows_plan_and_writes_nothing(self):
        dest = self.out / "Pocket"
        out_before = snapshot(self.out)
        result, text = self.recover("Pocket break", dest, dry_run=True)
        self.assertIsNone(result["manifest"])
        self.assertIn("Would copy Pocket break revision 1", text)
        self.assertIn("Left out:", text)
        self.assertIn("Dry run: nothing was written.", text)
        self.assertEqual(snapshot(self.out), out_before)
        self.assertNoDestination(dest)

    def test_refuses_without_proven_revision(self):
        dest = self.out / "Groove"
        with self.assertRaisesRegex(RecoveryError, "no proven-complete revision"):
            self.recover("Groove", dest)
        self.assertNoDestination(dest)

    def test_cli_selects_exact_copy_when_song_and_folder_names_repeat(self):
        root = self.work / "Two sessions"
        title = "Buddy Backbeat"
        takes = {}
        for session in ("Rehearsal", "Show"):
            folder = root / session / "Buddy-1"
            takes[session] = wav(1500, len(session))
            save(folder, {"name": title}, {"pack": session, "slot": 1}, takes={"kick": takes[session]})
        before = snapshot(root)
        dest = self.out / "selected"
        with quiet() as log:
            self.assertEqual(backup_recover.main([str(root), title, str(dest)]), 1)
        for session in takes:
            self.assertIn(f"{session}/Buddy-1", log.getvalue())
        self.assertNoDestination(dest)
        with quiet() as log:
            self.assertEqual(backup_check.main([str(root), "--folder", "Show/Buddy-1"]), 0)
        self.assertIn("Show/Buddy-1", log.getvalue())
        self.assertNotIn("Rehearsal/Buddy-1", log.getvalue())
        for selector in ("Buddy-1", "Gone/Buddy-1", "../Two sessions/Show/Buddy-1", str(root / "Show/Buddy-1")):
            with self.subTest(selector=selector), quiet():
                self.assertEqual(backup_recover.main([str(root), "--folder", selector, str(dest)]), 1)
                self.assertNoDestination(dest)
        with quiet():
            args = [str(root), "--folder", "Show/Buddy-1", str(dest)]
            self.assertEqual(backup_recover.main(args + ["--dry-run"]), 0)
            self.assertNoDestination(dest)
            self.assertEqual(backup_recover.main(args), 0)
        song, revision, fallback = project_store.load(dest, {"pack": "Show", "slot": 1})
        self.assertEqual((song["name"], revision, fallback), (title, 1, False))
        self.assertEqual([f.read_bytes() for f in (dest / "audio").glob("*.wav")], [takes["Show"]])
        self.assertEqual(snapshot(root), before)

    def test_refuses_unknown_or_ambiguous_project(self):
        with self.assertRaisesRegex(RecoveryError, "No CircuitBuddy project found named Nope"):
            self.recover("Nope", self.out / "x")
        with self.assertRaisesRegex(RecoveryError, "3 projects match"):
            self.recover(None, self.out / "x")
        with self.assertRaisesRegex(RecoveryError, "Not a folder"):
            recover(self.work / "absent", self.out / "x")
        self.assertNoDestination(self.out / "x")

    def test_refuses_non_empty_or_file_destination(self):
        full = self.out / "full"
        full.mkdir()
        (full / "keep.txt").write_text("mine")
        with self.assertRaisesRegex(RecoveryError, "not empty"):
            self.recover("Pocket break", full)
        self.assertEqual([p.name for p in full.iterdir()], ["keep.txt"])
        afile = self.out / "file"
        afile.write_text("mine")
        with self.assertRaisesRegex(RecoveryError, "not a folder"):
            self.recover("Pocket break", afile)
        self.assertEqual(afile.read_text(), "mine")
        with self.assertRaisesRegex(RecoveryError, "parent folder does not exist"):
            self.recover("Pocket break", self.out / "no" / "such")
        self.assertFalse((self.out / "no").exists())

    def test_empty_existing_destination_is_accepted(self):
        dest = self.out / "empty"
        dest.mkdir()
        self.recover("Pocket break", dest)
        self.assertEqual(project_store.load(dest, self.rhythm_a)[1], 1)

    def test_refuses_destination_inside_source_or_containing_it(self):
        for inside in (self.root / "Recovered", self.a / "copy", self.root):
            with self.assertRaisesRegex(RecoveryError, "inside the source"):
                self.recover("Pocket break", inside)
        with self.assertRaisesRegex(RecoveryError, "Source backup is inside the destination"):
            self.recover("Pocket break", self.work)
        # Through a symlink that points back into the source tree.
        link = self.out / "link"
        try:
            link.symlink_to(self.root, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        with self.assertRaisesRegex(RecoveryError, "inside the source"):
            self.recover("Pocket break", link / "Pocket")
        self.assertFalse((self.root / "Pocket").exists())

    def test_hash_verification_catches_corrupted_copy(self):
        dest = self.out / "Pocket"
        real = backup_recover._write_file

        def flip_audio(path, data):
            if path.suffix == ".wav":
                data = data[:-1] + bytes([data[-1] ^ 1])
            real(path, data)

        with mock.patch.object(backup_recover, "_write_file", flip_audio):
            with self.assertRaisesRegex(RecoveryError, "hash verification: audio/"):
                self.recover("Pocket break", dest)
        self.assertNoDestination(dest)

    def test_interrupted_copy_and_rename_retry_from_intact_backup(self):
        song = {"name": "Organ loop", "engines": self.engines}
        # Two names share one recorded WAV. The saved song also owns a distinct second WAV.
        takes = {"hit": self.hit, "layer": self.snare, "repeat": self.hit}
        save(self.c, song, self.rhythm_c, takes=takes)
        self.before = snapshot(self.root)
        preflight = project_store.load(self.c, self.rhythm_c)
        self.assertEqual(preflight, (song, 2, False))
        write = backup_recover._write_file

        def short_write(path, data):
            if data == self.snare:
                self.assertTrue((path.parent / f"{project_store.digest(self.hit)}.wav").is_file())
                write(path, data[:len(data)//2])
                raise OSError("out of space during take copy")
            write(path, data)

        def fail_rename(staging, dest):
            self.assertEqual(project_store.load(staging, self.rhythm_c), preflight)
            self.assertTrue((staging / MANIFEST).is_file())
            self.assertFalse(dest.exists())
            raise OSError("rename interrupted")

        for name, fault in [
            ("copy", mock.patch.object(backup_recover, "_write_file", short_write)),
            ("publish", mock.patch.object(backup_recover.os, "rename", fail_rename)),
        ]:
            with self.subTest(name):
                dest = self.out / name
                args = [str(self.root), "Organ loop", str(dest)]
                with fault, quiet() as output:
                    self.assertEqual(backup_recover.main(args), 1)
                self.assertIn("out of space" if name == "copy" else "rename interrupted", output.getvalue())
                self.assertNoDestination(dest)
                self.assertEqual(snapshot(self.root), self.before)
                with quiet():
                    self.assertEqual(backup_recover.main(args), 0)
                self.assertEqual(project_store.load(dest, self.rhythm_c), preflight)
                for take, data in takes.items():
                    self.assertEqual(project_store.load_audio(dest, take), data)
                manifest = self.manifest(dest)
                self.assertEqual({t["take"]: t["sha256"] for t in manifest["recovered_takes"]},
                                 {take: project_store.digest(data) for take, data in takes.items()})
                self.assertCountEqual([f["file"] for f in manifest["recovered"]],
                                      [f"audio/{project_store.digest(data)}.wav" for data in (self.hit, self.snare)]
                                      + [next(dest.glob("song-*.json")).name])

    def test_parent_sync_error_reports_already_published_copy(self):
        dest = self.out / "Pocket"
        sync = project_store.sync_directory

        def fail_after_rename(folder):
            if folder == dest.parent:
                raise OSError("parent directory sync failed")
            sync(folder)

        with mock.patch.object(project_store, "sync_directory", fail_after_rename), quiet() as output:
            self.assertEqual(backup_recover.main([str(self.root), "Pocket break", str(dest)]), 1)
        self.assertIn("parent directory sync failed", output.getvalue())
        self.assertNotIn("Nothing was written to the destination", output.getvalue())
        self.assertIn("published", output.getvalue())
        self.assertEqual(project_store.load(dest, self.rhythm_a), ({"name": "Pocket break"}, 1, False))
        self.assertEqual(project_store.load_audio(dest, "kick"), self.kick)
        self.assertEqual(self.manifest(dest)["revision"], 1)

    def test_source_changed_after_review_is_refused(self):
        dest = self.out / "Pocket"
        kick = self.a / "audio" / f"{project_store.digest(self.kick)}.wav"
        real = backup_recover.plan_recovery

        def plan_then_damage(report):
            plan = real(report)
            os.chmod(kick, 0o644)
            kick.write_bytes(wav(2000, 2))  # a second writer touches the card copy mid-recovery
            self.before = snapshot(self.root)
            return plan

        with mock.patch.object(backup_recover, "plan_recovery", plan_then_damage):
            with self.assertRaisesRegex(RecoveryError, "Source changed during recovery"):
                self.recover("Pocket break", dest)
        self.assertNoDestination(dest)

    def rewrite_revision(self, folder, revision, change):
        _, slot, _ = next(r for r in project_store.read_revisions(folder)[0] if r[0] == revision)
        path = folder / f"song-{slot}.json"
        record = json.loads(path.read_bytes())["record"]
        change(record)
        path.write_bytes(project_store.encode(dict(record=record,
                                                   sha256=project_store.digest(project_store.encode(record)))))
        self.before = snapshot(self.root)
        return path

    def invalid_newest(self):
        song = {"name": "Organ loop", "engines": self.engines}
        save(self.c, song, self.rhythm_c, takes={"hit": self.hit, "later": self.snare})
        self.rewrite_revision(self.c, 2, lambda r: r["song"].update(engines={}))

    def test_copies_valid_older_revision_when_newest_engine_list_is_invalid(self):
        self.invalid_newest()
        with self.assertRaisesRegex(project_store.ProjectError, "Invalid engine track list"):
            project_store.load(self.c, self.rhythm_c)
        with quiet() as output:
            self.assertEqual(backup_check.main([str(self.root), "Organ loop"]), 1)
        self.assertIn("Invalid engine track list", output.getvalue())
        self.assertIn("Copy-out only revision: 1", output.getvalue())
        dest = self.out / "Organ"
        self.recover("Organ loop", dest)
        song, revision, _ = project_store.load(dest, self.rhythm_c)
        self.assertEqual((song["engines"], revision), (self.engines, 1))
        self.assertEqual(project_store.load_audio(dest, "hit"), self.hit)
        self.assertEqual([t["take"] for t in self.manifest(dest)["left_out"]["takes"]], ["later"])
        self.assertEqual(self.manifest(dest)["left_out"]["native"][0]["status"], "UNVERIFIED")

    def test_refuses_copy_out_with_invalid_or_different_older_revision(self):
        self.invalid_newest()
        old = next(path for path in self.c.glob("song-*.json")
                   if json.loads(path.read_bytes())["record"]["revision"] == 1)
        original = old.read_bytes()
        for name, change in [
            ("identity", lambda r: r["rhythm"].update(sample_digests={"0": "different"})),
            ("engines", lambda r: r["song"].update(engines={})),
            ("audio", lambda r: r["audio"].update(hit="a" * 64)),
            ("duplicate", lambda r: r.update(revision=2)),
        ]:
            with self.subTest(name=name):
                old.write_bytes(original)
                self.rewrite_revision(self.c, 1, change)
                with self.assertRaisesRegex(RecoveryError, "no proven-complete revision"):
                    self.recover("Organ loop", self.out / name)
                self.assertNoDestination(self.out / name)

    def test_duplicate_revision_numbers_refuse_even_when_both_slots_load_alone(self):
        save(self.c, {"name": "Organ loop", "engines": self.engines}, self.rhythm_c, takes={"hit": self.hit})
        self.rewrite_revision(self.c, 1, lambda r: r.update(revision=2))
        report = backup_check.check_folder(self.c)
        self.assertEqual(backup_check.verdict(report), 1)
        self.assertIn("same revision number", report["error"])
        dest = self.out / "duplicate"
        with self.assertRaisesRegex(RecoveryError, "no proven-complete revision"):
            self.recover("Organ loop", dest)
        self.assertNoDestination(dest)

    def test_same_revision_replacement_is_not_copied_after_review_or_plan(self):
        for stage in ("review", "plan"):
            with self.subTest(stage=stage):
                dest = self.out / stage
                real = backup_recover.plan_recovery

                def replace(report):
                    if stage == "plan":
                        plan = real(report)
                    self.rewrite_revision(self.a, 1, lambda r: r["song"].update(tempo=140))
                    return real(report) if stage == "review" else plan

                with mock.patch.object(backup_recover, "plan_recovery", replace):
                    with self.assertRaisesRegex(RecoveryError, "changed (since the review|during recovery)"):
                        self.recover("Pocket break", dest)
                self.assertNoDestination(dest)
                self.rewrite_revision(self.a, 1, lambda r: r["song"].pop("tempo"))

    def test_cli(self):
        dest = self.out / "Pocket"
        with quiet() as out:
            self.assertEqual(backup_recover.main([str(self.root), "Pocket break", str(dest), "--dry-run"]), 0)
            self.assertFalse(dest.exists())
            self.assertEqual(backup_recover.main([str(self.root), "Pocket break", str(dest)]), 0)
            self.assertEqual(backup_recover.main([str(self.root), "Pocket break", str(dest)]), 1)
            self.assertEqual(backup_recover.main([str(self.root), "Groove", str(self.out / "g")]), 1)
            self.assertEqual(backup_recover.main([str(self.root)]), 1)
        self.assertIn("Not recovered:", out.getvalue())
        self.assertEqual(project_store.load(dest, self.rhythm_a)[1], 1)
        self.assertFalse((self.out / "g").exists())


if __name__ == "__main__":
    unittest.main()
