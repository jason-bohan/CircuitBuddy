"""Recover a checked song from a backup copy into a new, separate folder.

    python tools/backup_recover.py Backups/Rhythm-2026-12-12 "Pocket break" Recovered/Pocket-break
    python tools/backup_recover.py Backups/Rhythm-2026-12-12 "Pocket break" Recovered/Pocket-break --dry-run

When names repeat, select the path printed by the check, for example:
    python tools/backup_recover.py Backups/Rhythm-2026-12-12 --folder CircuitBuddy/Night-4 Recovered/Pocket-break

It always runs and prints backup_check.py's read-only review first. It then copies only
the proven-complete revision (or the verified older copy-out-only revision): that revision's
song-N.json and the takes it references, each re-checked by SHA-256 in the source and
again after copying. It refuses when:

  * no project, or more than one, matches (name a project when the copy holds several);
  * the project has no proven-complete or verified copy-out-only revision;
  * the destination exists and is not an empty folder, its parent folder does not exist,
    or it lies inside the source tree (or the source inside it).

Nothing in the source is written, moved or deleted. The copy is built in a temporary
folder beside the destination and renamed into place only after every file verifies
and the copy loads with project_store.load(). If the final parent directory sync
fails, the command reports where the verified copy was published.

The destination gets recovery-manifest.json, listing what was recovered and what was
left out: CHANGED and MISSING takes, takes of the newer incomplete revision, and native
Rhythm sample references, which stay UNVERIFIED and are never copied or invented.
This does not make the bridge-assisted save authoritative: the Rhythm card remains the
source of the native samples.

Exit code: 0 when recovered (or the dry-run plan is possible); 1 when refused or failed.
"""
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup_check  # noqa: E402
import project_store  # noqa: E402
from backup_check import OK, UNVERIFIED  # noqa: E402
from project_store import ProjectError  # noqa: E402

MANIFEST = "recovery-manifest.json"
NOT_IN_REVISION = "NOT IN RECOVERED REVISION"


class RecoveryError(Exception):
    """Recovery was refused or could not be confirmed."""


class PublishedRecoveryError(RecoveryError):
    """The verified copy is visible, but the final directory sync failed."""


def _inside(path, folder):
    return path == folder or folder in path.parents


def check_destination(destination, source):
    """Refuse unless destination is a new or empty folder outside the source tree."""
    dest = Path(destination).resolve()
    src = Path(source).resolve()
    if _inside(dest, src):
        raise RecoveryError(f"Destination is inside the source backup: {destination}")
    if _inside(src, dest):
        raise RecoveryError(f"Source backup is inside the destination: {destination}")
    if not dest.parent.is_dir():
        raise RecoveryError(f"Destination's parent folder does not exist: {dest.parent}")
    if os.path.lexists(dest):
        if dest.is_symlink() or not dest.is_dir():
            raise RecoveryError(f"Destination exists and is not a folder: {destination}")
        if any(dest.iterdir()):
            raise RecoveryError(f"Destination is not empty: {destination}")
    return dest


def select_report(source, project, log, folder=None):
    reports = backup_check.check_backup(source, project, folder=folder)
    for report in reports:
        log(backup_check.format_report(report, source))
        log("")
    if not reports:
        selector = f" in folder {folder}" if folder is not None else (f" named {project}" if project else "")
        raise RecoveryError(f"No CircuitBuddy project found{selector} under {source}")
    if len(reports) > 1:
        choices = ", ".join(Path(r["folder"]).relative_to(source).as_posix() for r in reports)
        raise RecoveryError(f"{len(reports)} projects match. Choose one with --folder: {choices}")
    report = reports[0]
    if report["candidate_slot"] is None:
        raise RecoveryError(f"{report['name']} has no proven-complete revision; nothing can be recovered safely")
    return report


def plan_recovery(report):
    """What to copy and what to leave out, from the exact reviewed manifest slot."""
    folder = Path(report["folder"])
    fingerprints = {}
    try:
        revisions, _ = project_store.read_revisions(folder, fingerprints=fingerprints)
    except ProjectError as e:
        raise RecoveryError(f"Manifest changed since the review: {e}") from e
    if fingerprints != report["fingerprints"]:
        raise RecoveryError("Manifest changed since the review")
    slot = report["candidate_slot"]
    revision, _, record = next(r for r in revisions if r[1] == slot)
    song_file = f"song-{slot}.json"
    takes = backup_check.audio_status(folder, record)
    bad = [(name, status) for name, _, status in takes if status != OK]
    if bad:  # load() proved these; a change since the review means the source is moving
        raise RecoveryError("Takes changed since the review: " + ", ".join(f"{n} {s}" for n, s in bad))
    recovered_shas = {sha for _, sha, _ in takes}
    left_takes = [dict(take=name, file=f"audio/{sha}.wav", status=status if status != OK else NOT_IN_REVISION,
                       revision=report["newest"])
                  for name, sha, status in report["audio"]
                  if status != OK or sha not in recovered_shas]
    return dict(
        folder=folder, name=report["name"], revision=revision, newest=report["newest"],
        song_file=song_file, song_sha=fingerprints[slot], rhythm=record["rhythm"],
        takes=[dict(take=name, file=f"audio/{sha}.wav", sha256=sha) for name, sha, _ in takes],
        left_out_takes=left_takes,
        native=[dict(reference=label, status=UNVERIFIED) for label, _ in backup_check.native_references(record)],
    )


def format_plan(plan, destination, dry_run):
    verb = "Would copy" if dry_run else "Copying"
    lines = [f"{verb} {plan['name']} revision {plan['revision']} to {destination}:",
             f"  {plan['song_file']}"]
    lines += [f"  {t['file']}  (take {t['take']})" for t in plan["takes"]]
    lines.append(f"  {MANIFEST}")
    if plan["left_out_takes"] or plan["native"]:
        lines.append("Left out:")
        lines += [f"  {t['status']:<10} take {t['take']}  {t['file']} (revision {t['revision']})" for t in plan["left_out_takes"]]
        lines += [f"  {n['status']:<10} {n['reference']}  (stays on the Rhythm card; not copied)" for n in plan["native"]]
    return "\n".join(lines)


def _write_file(path, data):
    """Write and fsync one file. Kept separate so tests can simulate a bad copy."""
    with open(path, "xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _read_source(path, sha):
    data = path.read_bytes()
    if project_store.digest(data) != sha:
        raise RecoveryError(f"Source changed during recovery: {path.name}")
    return data


def build_copy(plan, staging):
    """Copy the plan into staging and verify every file by hash. Returns the manifest."""
    source = plan["folder"]
    copied = []
    song_bytes = _read_source(source / plan["song_file"], plan["song_sha"])
    expected = {plan["song_file"]: plan["song_sha"]}
    _write_file(staging / plan["song_file"], song_bytes)
    if plan["takes"]:
        (staging / "audio").mkdir()
    for take in plan["takes"]:
        if take["file"] in expected:  # several take names can share one content-addressed WAV
            continue
        data = _read_source(source / take["file"], take["sha256"])
        expected[take["file"]] = take["sha256"]
        _write_file(staging / take["file"], data)
    for name, sha in expected.items():
        if project_store.digest((staging / name).read_bytes()) != sha:
            raise RecoveryError(f"Copy failed hash verification: {name}")
        copied.append(dict(file=name, sha256=sha))
    try:
        _, revision, _ = project_store.load(staging, plan["rhythm"])
    except ProjectError as e:
        raise RecoveryError(f"Recovered copy does not load: {e}") from e
    if revision != plan["revision"]:
        raise RecoveryError(f"Recovered copy loads revision {revision}, not {plan['revision']}")
    manifest = dict(
        format=1, tool="backup_recover", recovered_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        project=plan["name"], source=str(source), revision=plan["revision"], newest_revision=plan["newest"],
        rhythm=plan["rhythm"], recovered=copied,
        recovered_takes=[dict(take=t["take"], file=t["file"], sha256=t["sha256"]) for t in plan["takes"]],
        left_out=dict(takes=plan["left_out_takes"], native=plan["native"]),
        note="Native Rhythm samples are not in this copy and were not verified; they stay on the Rhythm card.",
    )
    _write_file(staging / MANIFEST, (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
    if plan["takes"]:
        project_store.sync_directory(staging / "audio")
    project_store.sync_directory(staging)
    return manifest


def _publish(staging, dest):
    if dest.exists() and os.name == "nt":
        dest.rmdir()  # empty, checked; Windows cannot rename over a folder
    os.rename(staging, dest)  # POSIX renames over an empty folder atomically
    try:
        project_store.sync_directory(dest.parent)
    except OSError as e:
        raise PublishedRecoveryError(f"Verified copy published to {dest}. Could not confirm it was flushed to disk: {e}") from e


def recover(source, destination, project=None, dry_run=False, log=print, *, folder=None):
    """Review, then copy one verified revision into a new folder.

    Returns {"plan": ..., "manifest": ... or None when dry_run}. Raises RecoveryError.
    """
    source = Path(source)
    if not source.is_dir():
        raise RecoveryError(f"Not a folder: {source}")
    report = select_report(source, project, log, folder)
    dest = check_destination(destination, source)
    plan = plan_recovery(report)
    log(format_plan(plan, destination, dry_run))
    if dry_run:
        log("Dry run: nothing was written.")
        return dict(plan=plan, manifest=None)
    staging = Path(tempfile.mkdtemp(prefix=f".{dest.name}.recovering-", dir=dest.parent))
    try:
        manifest = build_copy(plan, staging)
        _publish(staging, dest)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    log(f"Recovered {plan['name']} revision {plan['revision']} to {destination}. The source was not changed.")
    return dict(plan=plan, manifest=manifest)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    dry_run = "--dry-run" in argv
    args = [a for a in argv if a != "--dry-run"]
    if any(a in ("-h", "--help") for a in args):
        print(__doc__.strip())
        return 0
    try:
        args, folder = backup_check.split_folder_option(args)
    except ProjectError as exc:
        print(exc)
        return 1
    if len(args) not in (2, 3):
        print(__doc__.strip())
        return 1
    source, destination = args[0], args[-1]
    project = args[1] if len(args) == 3 else None
    try:
        recover(source, destination, project, dry_run, folder=folder)
    except PublishedRecoveryError as e:
        print(e)
        return 1
    except (RecoveryError, ProjectError, OSError) as e:
        print(f"Not recovered: {e}. Nothing was written to the destination and the source was not changed.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
