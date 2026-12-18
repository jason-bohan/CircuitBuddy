# SPDX-License-Identifier: MPL-2.0
"""Plan space for a native project and its Buddy archive in one copied SD pack.

Example (explicitly using a new browser profile with no Buddy drafts):
  python tools/plan_drum_copy_destination.py "copy/03_My Pack" --pack 4 --source-project 7 --fresh-browser

This is a read-only inventory, not a reservation, migration, or live-card check.
Project numbers are one-based; the project and WAV file slot IDs are zero-based.
"""
import argparse
import json
from pathlib import Path
import re
import sys

PROJECTS, SAMPLES = 64, 128
# Restore strips the numeric file prefix before matching JQ<project number>-.
ARCHIVE = re.compile(r"^JQ([1-9][0-9]?)-", re.ASCII | re.IGNORECASE)
DRAFT = re.compile(r"^CircuitBuddy\.(Slots|Jacquard)\.([1-9][0-9]?)\.(0|[1-9][0-9]?)$", re.ASCII)


def inventory(directory, extension, limit, kind):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(f"Missing or unsafe {directory.name} directory.")
    rows = {}
    for entry in sorted(directory.iterdir()):
        if entry.suffix.lower() != extension:
            continue
        match = re.fullmatch(r"([0-9]{2,3})_(.+)", entry.stem)
        if not match or entry.is_symlink() or not entry.is_file():
            raise ValueError(f"Unrecognized {kind} filename: {entry.name!r}.")
        slot = int(match[1])
        if not 0 <= slot < limit:
            raise ValueError(f"Out-of-range {kind} slot: {entry.name!r}.")
        if slot in rows:
            raise ValueError(f"Duplicate {kind} slot {slot}.")
        rows[slot] = match[2]
    return rows


def plan_directory(root, pack, source_project, draft_keys, draft_basis):
    if not 1 <= pack <= 31:
        raise ValueError("Choose an SD pack (1–31), not the factory pack.")
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Choose a local copy of one SD pack directory.")
    projects = inventory(root / "Sessions", ".ncs", PROJECTS, "project")
    samples = inventory(root / "PCM", ".wav", SAMPLES, "sample")
    if source_project - 1 not in projects:
        raise ValueError("The source project number is not present in the copy.")

    archives = {int(match[1]) for name in samples.values() if (match := ARCHIVE.match(name))}
    drafts = {"Slots": set(), "Jacquard": set()}
    for key in draft_keys:
        match = DRAFT.fullmatch(key)
        if match and int(match[2]) == pack:
            drafts[match[1]].add(int(match[3]) + 1)

    first = available = None
    skipped = []
    for slot in range(PROJECTS):
        if slot in projects:
            continue
        number = slot + 1
        if first is None:
            first = number
        reasons = [reason for occupied, reason in [
            (archives, "Buddy archive"),
            (drafts["Slots"], "Buddy rack draft"),
            (drafts["Jacquard"], "Buddy phrase draft"),
        ] if number in occupied]
        if reasons:
            skipped.append({"project": number, "reasons": reasons})
        elif available is None:
            available = number

    wav_slot = next((slot for slot in range(SAMPLES) if slot not in samples), None)
    blockers = []
    if available is None:
        blockers.append("No fresh project slot.")
    if wav_slot is None:
        blockers.append("No free WAV slot for the Buddy archive.")
    candidate = None if blockers else {
        "project": available, "project_slot": available - 1,
        "sample_slot": wav_slot, "archive_prefix": f"JQ{available}-",
    }
    return {
        "scope": "Offline directory inventory only. No reservation, file contents or migration verified.",
        "pack": pack, "source_project": source_project, "draft_basis": draft_basis,
        "first_native_hole": first, "blocked_empty_projects": skipped,
        "first_native_hole_matches_candidate": candidate is not None and available == first,
        "candidate": candidate, "blockers": blockers,
        "before_write": "Recheck both device catalogues and drafts. The ordinary save chooses its own slot.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pack_folder", type=Path, help="offline pack copy containing Sessions/ and PCM/")
    parser.add_argument("--pack", type=int, required=True, help="SD pack ID (1–31)")
    parser.add_argument("--source-project", type=int, required=True, help="existing project number (1–64)")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--draft-keys", type=Path, help="JSON list of storage keys only, not their values")
    group.add_argument("--fresh-browser", action="store_true", help="explicitly plan for a new empty browser profile")
    args = parser.parse_args()
    try:
        if args.draft_keys is None:
            keys, basis = [], "explicit fresh browser"
        else:
            keys = json.loads(args.draft_keys.read_text(encoding="utf-8"))
            if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
                raise ValueError("Provide a JSON list of keys only, not browser draft values.")
            basis = "supplied draft key inventory"
        report = plan_directory(args.pack_folder, args.pack, args.source_project, keys, basis)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))
    return 1 if report["blockers"] else 0


if __name__ == "__main__":
    sys.exit(main())
