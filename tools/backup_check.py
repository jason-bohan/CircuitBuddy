"""Check a song backup before taking it live. Read-only: never writes, repairs or moves.

    python tools/backup_check.py Backups/Rhythm-2026-12-12            # every song folder
    python tools/backup_check.py Backups/Rhythm-2026-12-12 "Pocket"   # one project by name
    python tools/backup_check.py Backups/Rhythm-2026-12-12 --folder CircuitBuddy/Night-4
    python tools/backup_check.py Backups/Rhythm-2026-12-12 "Pocket" --recover-to Recovered/Pocket

Finds every song folder (song-0.json / song-1.json, see project_store.py) under the
path and reports, per project:

  * the project name and the newest readable revision on the card;
  * the newest proven-complete revision: the one project_store.load() would open,
    with every take present, hash-verified and passing the engine-track check (or none);
  * when normal loading fails, an older verified same-Rhythm revision eligible only
    for copying to a separate folder, if one exists;
  * each take the newest revision references, as
        OK         file present in this song's own audio/ folder and its SHA-256 matches
        CHANGED    file present but its content no longer matches the recorded hash
        MISSING    no such file in this song's audio/ folder
  * each native Rhythm sample reference as UNVERIFIED: sample digests in the Rhythm
    identity, a drum track's older eight-slot list, and every pack sample assigned to
    a 16-sound kit (all 16 sound addresses, including sounds not mapped to the eight
    pads; a null sound is unassigned, sample 0 is a real slot, and the same sample
    assigned to several sounds is listed once). Those files live in the Rhythm's own
    pack, and the archive holds no proof of their contents.

Matching is by content hash inside the song's own folder only, so a like-named take
in another song (or the same bytes elsewhere on the card) never counts as present.

Exit code: 0 when every reference is OK; 2 when the archive is complete but native
references are unverified; 1 when anything is missing, changed or unreadable,
even if another revision can still be recovered.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project_store  # noqa: E402
from project_store import DRUM, ProjectError  # noqa: E402

OK, CHANGED, MISSING, UNVERIFIED = "OK", "CHANGED", "MISSING", "UNVERIFIED"
SLOTS = ("song-0.json", "song-1.json")


def find_song_folders(root):
    """Folders under root (root included) holding at least one revision slot. Read-only walk."""
    root = Path(root)
    found = []
    for directory, dirs, files in os.walk(root):
        dirs.sort()
        if any(name in files for name in SLOTS):
            found.append(Path(directory))
    return found


def kit_references(track_number, kit):
    """UNVERIFIED row for the pack samples assigned to a kit's 16 sound addresses.

    Reads every entry in kit.sounds, not only the sounds the eight pads reach: an
    assigned sound that no pad currently plays still names a Rhythm pack sample.
    null is an unassigned sound, 0 is pack sample 0, and two sounds sharing one
    sample yield one slot in the list (the "(n assigned)" count still shows both).
    Older records without a sound map reference nothing here.
    """
    sounds = kit.get("sounds")
    if not isinstance(sounds, list):
        return []
    # Count assigned sounds and distinct slots separately so duplicates stay visible.
    assigned = 0
    slots = set()
    for sample in sounds:
        if type(sample) is int and 0 <= sample <= 127:
            assigned += 1
            slots.add(sample)
    if not slots:
        return []
    listed = ", ".join(str(sample) for sample in sorted(slots))
    return [(f"Track {track_number} kit sounds ({assigned} of {len(sounds)} assigned) "
             f"use pack samples [{listed}]", UNVERIFIED)]


def native_references(record):
    """References into the Rhythm's own card that the archive cannot prove."""
    refs = []
    digests = record["rhythm"].get("sample_digests")
    if isinstance(digests, dict):
        for slot, value in sorted(digests.items()):
            refs.append((f"Rhythm sample {slot} ({value})", UNVERIFIED))
    engines = record["song"].get("engines")
    if isinstance(engines, list):
        for i, track in enumerate(engines):
            if not isinstance(track, dict):
                continue
            if isinstance(track.get("kit"), dict):
                refs.extend(kit_references(i + 1, track["kit"]))
            if track.get("type") == DRUM and isinstance(track.get("samples"), list):
                slots = ", ".join(str(s) for s in track["samples"])
                refs.append((f"Track {i + 1} Rhythm sample slots [{slots}]", UNVERIFIED))
    return refs


def audio_status(folder, record):
    """[(take name, sha, status)] for the record's takes, using project_store's own hash check."""
    bad = set(project_store.missing_audio(folder, record))
    rows = []
    for name, sha in sorted(record["audio"].items()):
        if name not in bad:
            status = OK
        elif (folder / "audio" / f"{sha}.wav").is_file():
            status = CHANGED
        else:
            status = MISSING
        rows.append((name, sha, status))
    return rows


def copy_only_revision(folder, revisions):
    """Look for a strictly older, independently loadable revision for desktop recovery."""
    newest, _, current = revisions[-1]
    for candidate in reversed(revisions[:-1]):
        revision, _, record = candidate
        if revision >= newest or record["rhythm"] != current["rhythm"]:
            continue
        try:
            return project_store.checked_load_revision(folder, [candidate], current["rhythm"])
        except ProjectError:
            continue
    return None


def check_folder(folder):
    folder = Path(folder)
    report = dict(folder=str(folder), name=folder.name, newest=None, proven=None,
                  damaged=False, error=None, audio=[], native=[], copy_only=None,
                  candidate_slot=None, fingerprints={})
    try:
        revisions, damaged = project_store.read_revisions(folder, fingerprints=report["fingerprints"])
    except ProjectError as e:
        report["error"] = str(e)
        return report
    report["damaged"] = damaged
    if not revisions:
        report["error"] = "Project not found"
        return report
    revision, _, record = revisions[-1]
    song = record["song"]
    if isinstance(song.get("name"), str) and song["name"]:
        report["name"] = song["name"]
    report["newest"] = revision
    report["audio"] = audio_status(folder, record)
    report["native"] = native_references(record)
    if len({rev for rev, _, _ in revisions}) != len(revisions):
        report["error"] = "Both manifest slots claim the same revision number"
        return report
    try:
        report["proven"], report["candidate_slot"], _ = project_store.checked_load_revision(
            folder, revisions, record["rhythm"])
    except ProjectError as e:
        report["error"] = str(e)
        copy_only = copy_only_revision(folder, revisions)
        if copy_only is not None:
            report["copy_only"], report["candidate_slot"], _ = copy_only
    return report


def verdict(report):
    if report["damaged"] or report["proven"] is None:
        return 1
    if any(status != OK for _, _, status in report["audio"]):
        return 1
    return 2 if report["native"] else 0


def _split_option(args, flag, message):
    """Remove an optional single-value flag from the command line."""
    args = list(args)
    if flag not in args:
        return args, None
    index = args.index(flag)
    if args.count(flag) != 1 or index + 1 == len(args) or not args[index + 1]:
        raise ProjectError(message)
    return args[:index] + args[index + 2:], args[index + 1]


def split_folder_option(args):
    """Remove an optional exact-folder selector from the command line."""
    return _split_option(args, "--folder", "Supply one backup-relative folder after --folder")


def split_recover_option(args):
    """Remove an optional --recover-to destination from the command line."""
    return _split_option(args, "--recover-to", "Supply one destination folder after --recover-to")


def recover_song(report, dest_dir):
    """Copy a verified revision and its takes into a fresh folder, then re-verify hashes."""
    if verdict(report) == 1 or report["proven"] is None or report["candidate_slot"] is None:
        raise ProjectError("Refusing recovery: source song has missing, changed or unreadable files")
    folder = Path(report["folder"])
    dest = Path(dest_dir)
    if dest.exists() or dest.is_symlink():
        raise ProjectError(f"Refusing recovery: destination already exists: {dest}")
    if folder.resolve() in dest.resolve().parents:
        raise ProjectError("Refusing recovery: destination cannot be inside the source song folder")

    slot = report["candidate_slot"]
    revisions, damaged = project_store.read_revisions(folder)
    if damaged:
        raise ProjectError("Refusing recovery: source song has a damaged revision slot")
    selected = next(
        (item for item in revisions if item[0] == report["proven"] and item[1] == slot),
        None,
    )
    if selected is None:
        raise ProjectError("Refusing recovery: verified revision is no longer present")
    _, _, record = selected

    manifest_name = f"song-{slot}.json"
    raw_manifest = (folder / manifest_name).read_bytes()
    manifest_sha = project_store.digest(raw_manifest)
    expected_sha = report.get("fingerprints", {}).get(slot)
    if expected_sha is not None and manifest_sha != expected_sha:
        raise ProjectError("Refusing recovery: source manifest changed during check")

    takes_bytes = {}
    for sha in sorted(set(record["audio"].values())):
        data = (folder / "audio" / f"{sha}.wav").read_bytes()
        if project_store.digest(data) != sha:
            raise ProjectError(f"Refusing recovery: audio/{sha}.wav hash mismatch")
        takes_bytes[sha] = data

    dest.mkdir(parents=True, exist_ok=False)
    project_store.write_verified(dest / manifest_name, raw_manifest)
    if takes_bytes:
        (dest / "audio").mkdir()
        for sha, data in takes_bytes.items():
            project_store.write_verified(dest / "audio" / f"{sha}.wav", data)

    if project_store.digest((dest / manifest_name).read_bytes()) != manifest_sha:
        raise ProjectError("Recovery verification failed: manifest hash mismatch")
    dest_report = check_folder(dest)
    if (dest_report["damaged"] or dest_report["proven"] != report["proven"]
            or dest_report["audio"] != report["audio"] or verdict(dest_report) == 1):
        raise ProjectError("Recovery verification failed: destination check did not match")
    return dest_report


def check_backup(root, project=None, *, folder=None):
    """Review by display name, or by the exact folder shown in the backup listing."""
    if folder is not None and project is not None:
        raise ProjectError("Choose either a project name or --folder")
    folders = find_song_folders(root)
    if folder is not None:
        relative = Path(folder)
        if not str(folder) or relative.anchor or ".." in relative.parts:
            raise ProjectError("Use a folder relative to the backup root")
        folders = [f for f in folders if f.relative_to(root) == relative]
    reports = [check_folder(f) for f in folders]
    if project is not None:
        reports = [r for r in reports if project in (r["name"], Path(r["folder"]).name)]
    return reports


def exit_code(reports):
    if not reports:
        return 1
    codes = [verdict(r) for r in reports]
    return 1 if 1 in codes else max(codes)


def format_report(report, root=None):
    where = report["folder"]
    if root is not None:
        try:
            where = Path(where).relative_to(root).as_posix() or "."
        except ValueError:
            pass
    lines = [f"Project: {report['name']}  ({where})"]
    if report["newest"] is not None:
        label = "Newest readable revision" if report["damaged"] else "Newest revision"
        warning = "  (one revision slot is damaged)" if report["damaged"] else ""
        lines.append(f"  {label}: {report['newest']}{warning}")
    proven = report["proven"]
    if proven is None:
        lines.append("  Proven complete revision: none")
    elif proven == report["newest"]:
        lines.append(f"  Proven complete revision: {proven}")
    else:
        lines.append(f"  Proven complete revision: {proven} (older; the newest is incomplete)")
    if report["error"]:
        lines.append(f"  Problem: {report['error']}")
    if report["copy_only"] is not None:
        lines.append(f"  Copy-out only revision: {report['copy_only']} (not a normal load)")
    for name, sha, status in report["audio"]:
        lines.append(f"  {status:<10} take {name}  audio/{sha}.wav")
    for label, status in report["native"]:
        lines.append(f"  {status:<10} {label}  (lives on the Rhythm card; not in the archive)")
    if not report["audio"] and not report["native"] and report["newest"] is not None:
        lines.append("  No audio or sample references.")
    return "\n".join(lines)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        argv, folder = split_folder_option(argv)
        argv, recover_to = split_recover_option(argv)
    except ProjectError as exc:
        print(exc)
        return 1
    if not argv or len(argv) > 2 or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 1 if not argv or len(argv) > 2 else 0
    root = Path(argv[0])
    if not root.is_dir():
        print(f"Not a folder: {root}")
        return 1
    try:
        reports = check_backup(root, argv[1] if len(argv) > 1 else None, folder=folder)
    except ProjectError as exc:
        print(exc)
        return 1
    if not reports:
        selector = f" in folder {folder}" if folder is not None else (f" named {argv[1]}" if len(argv) > 1 else "")
        print(f"No CircuitBuddy project found{selector} under {root}")
        return 1
    for report in reports:
        print(format_report(report, root))
        print()
    code = exit_code(reports)
    print({0: "All references verified.",
           1: "Not ready: missing, changed or unreadable project data. Nothing was changed.",
           2: "Archive verified; native Rhythm sample references are unverified."}[code])
    if recover_to is not None:
        if len(reports) != 1:
            print(f"Refusing recovery: expected 1 project, matched {len(reports)}. Pass a project name or --folder.")
            return 1
        try:
            dest_report = recover_song(reports[0], recover_to)
        except ProjectError as exc:
            print(exc)
            return 1
        print(f"Recovered revision {dest_report['proven']} to {recover_to} "
              f"({len(dest_report['audio'])} take(s), hashes re-verified).")
    return code


if __name__ == "__main__":
    sys.exit(main())
