"""Read-only native SAVE bench evidence from four independent local copies.

This does not perform SAVE, select a project, operate on a card, or prove
that the observed RUSE bytes were applied in live RAM. The owner supplies
copies of Sessions from the four acceptance steps in SONG_SELECTION.md.
"""

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

try:
    from tools.rhythm_project_format import PROJECT_SIZE, is_project_v1, pattern_offset
except ImportError:
    from rhythm_project_format import PROJECT_SIZE, is_project_v1, pattern_offset


class ProofError(ValueError):
    pass


@dataclass(frozen=True)
class NativeFile:
    name: str
    digest: str
    data: bytes


def stamp(s):
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def identity(s):
    if not s.st_ino:
        raise ProofError("filesystem identity unverified; use independent ordinary local copies")
    return s.st_dev, s.st_ino


def native_bytes(path, seen):
    start = path.lstat()
    if not stat.S_ISREG(start.st_mode) or start.st_size != PROJECT_SIZE:
        raise ProofError(f"unsupported or incomplete RUSE v1: {path.name}")
    key = identity(start)
    if key in seen:
        raise ProofError(f"aliased native file across copied snapshots: {path.name}")
    seen.add(key)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if stamp(start) != stamp(opened) or not stat.S_ISREG(opened.st_mode):
            raise ProofError(f"native file changed before read: {path.name}")
        data = stream.read(PROJECT_SIZE + 1)
        if stamp(opened) != stamp(os.fstat(stream.fileno())):
            raise ProofError(f"native file changed during read: {path.name}")
    if stamp(start) != stamp(path.lstat()):
        raise ProofError(f"native file changed during read: {path.name}")
    if not is_project_v1(data):
        raise ProofError(f"unsupported or incomplete RUSE v1: {path.name}")
    return NativeFile(path.name, hashlib.sha256(data).hexdigest(), data)


def native_inventory(folder, seen):
    """Return every actual numbered native .ncs file in the copied Sessions."""
    original = folder.lstat()
    if not stat.S_ISDIR(original.st_mode):
        raise ProofError("use ordinary local Sessions copy directories")
    names = sorted(p.name for p in folder.iterdir() if p.suffix.lower() == ".ncs")
    inventory = {}
    for name in names:
        match = re.fullmatch(r"([0-9]{2})_.+\.ncs", name, re.IGNORECASE)
        if not match or int(match[1]) >= 64:
            raise ProofError(f"invalid native filename: {name}")
        slot = int(match[1]) + 1
        if slot in inventory:
            raise ProofError(f"duplicate native slot: {slot}")
        inventory[slot] = native_bytes(folder / name, seen)
    if (names != sorted(p.name for p in folder.iterdir() if p.suffix.lower() == ".ncs")
            or stamp(original) != stamp(folder.lstat())):
        raise ProofError("copied native inventory changed during read")
    return inventory


def masks(image):
    # A native step's low-six hit bits describe the micro-positions.
    # Ignore upper flag bits; a nonzero high flag is not a played hit.
    return tuple(image[pattern_offset(t, p) + 8 * s + 2] & 63
                 for t in range(8) for p in range(8) for s in range(32))


def prove(*, before, cancelled, saved, cold, source, destination, track, pattern, step, expect):
    if not (1 <= source <= 64 and 1 <= destination <= 64 and source != destination
            and 1 <= track <= 8 and 1 <= pattern <= 8 and 1 <= step <= 32
            and expect in ("on", "off")):
        raise ProofError("invalid source/destination or step selection")
    paths = [Path(p) for p in (before, cancelled, saved, cold)]
    if any(not stat.S_ISDIR(p.lstat().st_mode) for p in paths):
        raise ProofError("use ordinary local Sessions copy directories")
    real = [p.resolve(strict=True) for p in paths]
    if (len({identity(p.stat()) for p in real}) != 4
            or any(a == b or a in b.parents or b in a.parents
                   for i, a in enumerate(real) for b in real[i + 1:])):
        raise ProofError("use four distinct independent copy directories")
    seen = set()
    base, cancel, after, restart = [native_inventory(p, seen) for p in real]
    if source not in base:
        raise ProofError("original source slot is missing")
    if destination in base:
        raise ProofError("destination already existed in baseline inventory")
    if cancel != base:
        raise ProofError("cancelled inventory or bytes changed")
    if set(after) != set(base) | {destination}:
        raise ProofError("saved inventory must add only the reserved destination")
    if any(after[s] != value for s, value in base.items()):
        raise ProofError("original native file changed")
    original, new = base[source], after[destination]
    old_masks, new_masks = masks(original.data), masks(new.data)
    index = ((track - 1) * 8 + pattern - 1) * 32 + step - 1
    if (bool(old_masks[index]) == bool(new_masks[index])
            or bool(new_masks[index]) != (expect == "on")):
        raise ProofError("expected step toggle was not saved")
    if any(a != b for i, (a, b) in enumerate(zip(old_masks, new_masks)) if i != index):
        raise ProofError("non-target step mask changed")
    if restart != after:
        raise ProofError("cold inventory or bytes changed")
    return {
        "version": 1, "state": "native-save-copy-check-passed",
        "scope": "copied-native-bytes-only",
        "physicalGesture": "unverified", "appliedProject": "unverified",
        "source": {"slot": source, "name": original.name, "sha256": original.digest},
        "destination": {"slot": destination, "name": new.name, "sha256": new.digest},
        "step": {"track": track, "pattern": pattern, "step": step,
                 "before": old_masks[index], "saved": new_masks[index],
                 "cold": masks(restart[destination].data)[index]},
        "unchangedSlots": sorted(base),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("before", "cancelled", "saved", "cold"):
        parser.add_argument("--" + name, required=True, type=Path, help="independent local copied Sessions")
    for name in ("source", "destination", "track", "pattern", "step"):
        parser.add_argument("--" + name, required=True, type=int, help="one-based")
    parser.add_argument("--expect", choices=("on", "off"), required=True)
    try:
        result = prove(**vars(parser.parse_args(argv)))
    except (OSError, ProofError) as exc:
        print(f"Native SAVE copy check refused: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
