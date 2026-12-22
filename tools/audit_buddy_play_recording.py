# SPDX-License-Identifier: MPL-2.0
"""Compare note and automation changes in two offline Rhythm RUSE v1 copies."""

import argparse
import json
import struct
from pathlib import Path

if __package__:
    from .inspect_legacy_kit import (
        PATTERN_START,
        PATTERN_STRIDE,
        PROJECT_SIZE,
        SAMPLE_SLOTS,
        TRACK_STRIDE,
    )
else:
    from inspect_legacy_kit import (
        PATTERN_START,
        PATTERN_STRIDE,
        PROJECT_SIZE,
        SAMPLE_SLOTS,
        TRACK_STRIDE,
    )


# Stored lock lane/CC correspondence: the pinned Arrhythmia MIDI exporter.
# https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/tools/crsong.py
LOCK_AT, LANE_BYTES = 0x128, 192
CONTROLS = ((21, "Tune"), (22, "Start"), (23, "Length"), (24, "Slope"),
            (25, "Distortion"), (26, "HP"), (27, "Cutoff"), (28, "Resonance"),
            (31, "Reverb"), (32, "Delay"), (29, "Level"), (30, "Pan"))


def stored_note(raw):
    microsteps = [i + 1 for i in range(6) if raw[2] & (1 << i)]
    if not microsteps:
        return None
    return {"stored_pitch": raw[0], "gate": raw[1], "microsteps": microsteps,
            "velocity": raw[3] & 127, "sample_flip": None if raw[5] == 255 else raw[5],
            "raw": raw.hex()}


def pattern_delta(before, after, base, pattern):
    if before[base:base + PATTERN_STRIDE] == after[base:base + PATTERN_STRIDE]:
        return None
    notes, locks, unknown = [], [], 0
    for step in range(32):
        at = base + step * 8
        a, b = (stored_note(image[at:at + 8]) for image in (before, after))
        if a != b:
            notes.append({"step": step + 1, "before": a, "after": b})
    for lane, (cc, name) in enumerate(CONTROLS):
        start = base + LOCK_AT + lane * LANE_BYTES
        for offset, (a, b) in enumerate(zip(before[start:start + LANE_BYTES],
                                            after[start:start + LANE_BYTES], strict=True)):
            if a == b:
                continue
            if 127 < a < 255 or 127 < b < 255:
                unknown += 1
                continue
            step, microstep = divmod(offset, 6)
            locks.append({"control": name, "cc": cc, "step": step + 1, "microstep": microstep + 1,
                          "before": None if a == 255 else a, "after": None if b == 255 else b})
    timing_changed = before[base + 0x100:base + LOCK_AT] != after[base + 0x100:base + LOCK_AT]
    if notes or locks or unknown or timing_changed:
        return {"pattern": pattern, "note_steps": notes, "locks": locks,
                "unrecognized_lock_cells": unknown, "pattern_metadata_changed": timing_changed}
    return None


def compare(before, after, tracks):
    for image in (before, after):
        if len(image) != PROJECT_SIZE or struct.unpack_from("<4sII", image) != (b"RUSE", PROJECT_SIZE, 1):
            raise ValueError("expected two complete native RUSE v1 project copies")
    if not tracks or len(set(tracks)) != len(tracks) or any(t not in range(1, 9) for t in tracks):
        raise ValueError("select unique one-based Rhythm tracks 1–8")
    rows = []
    for i in range(8):
        params = 0x28D16 + 41 * i
        offsets = {"Cutoff": params + 16, "Level": params + 26, "Pan": params + 27}
        controls = {name: [before[at], after[at]] for name, at in offsets.items() if before[at] != after[at]}
        slot = SAMPLE_SLOTS + i
        slots = [before[slot], after[slot]]
        patterns = []
        for pat in range(8):
            base = PATTERN_START + i * TRACK_STRIDE + pat * PATTERN_STRIDE
            change = pattern_delta(before, after, base, pat + 1)
            if change:
                patterns.append(change)
        if controls or slots[0] != slots[1] or patterns:
            rows.append({"track": i + 1, "sample_slot": slots, "base_controls": controls, "patterns": patterns})
    return {"scope": "Stored sample-track cells only; not MIDI reception, playback, or proof of the source of a lock.",
            "identical_copies": before == after,
            "selected_tracks": sorted(tracks),
            "outside_selected_tracks": [row["track"] for row in rows if row["track"] not in tracks],
            "tracks": rows}


def counts(changes):
    added = sum(change["before"] is None for change in changes)
    removed = sum(change["after"] is None for change in changes)
    return f"+{added} / changed {len(changes) - added - removed} / removed {removed}"


def summarize(report):
    """Short bench result; the default JSON retains the exact step/microstep coordinates."""
    lines = [report["scope"]]
    if report["identical_copies"]:
        lines.append("Copies are byte-identical. Check that the take was saved and the right file was copied.")
    rows = {row["track"]: row for row in report["tracks"]}
    for track in report["selected_tracks"]:
        row = rows.get(track)
        if row is None:
            lines.append(f"Track {track}: no tracked changes")
            continue
        patterns = row["patterns"]
        steps = [step for pattern in patterns for step in pattern["note_steps"]]
        lines.append(f"Track {track}: note steps {counts(steps)}")
        for _, label in CONTROLS:
            locks = [lock for pattern in patterns for lock in pattern["locks"] if lock["control"] == label]
            if locks or label in ("Cutoff", "Level", "Pan"):
                lines.append(f"  {label} locks: {counts(locks)}")
        if row["base_controls"]:
            controls = ", ".join(f"{name} {a} -> {b}" for name, (a, b) in row["base_controls"].items())
            lines.append(f"  Base controls (not automation): {controls}")
        a, b = row["sample_slot"]
        if a != b:
            lines.append(f"  Selected sample slot (stored): {a} -> {b}")
        meta = [str(pattern["pattern"]) for pattern in patterns if pattern["pattern_metadata_changed"]]
        if meta:
            lines.append("  Pattern metadata also changed: " + ", ".join(meta))
        unknown = sum(p["unrecognized_lock_cells"] for p in patterns)
        if unknown:
            lines.append(f"  Unrecognized lock cells (not counted as automation): {unknown}")
    unexpected = report["outside_selected_tracks"]
    lines.append("Outside selected tracks: " + (", ".join(map(str, unexpected)) if unexpected else "none detected"))
    return "\n".join(lines)


def read_image(path):
    with path.open("rb") as file:
        return file.read(PROJECT_SIZE + 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="untouched offline .ncs copy")
    parser.add_argument("after", type=Path, help="offline .ncs copy after one specific take")
    parser.add_argument("--tracks", type=int, nargs="+", required=True, help="physical sample tracks used for the take")
    parser.add_argument("--summary", action="store_true", help="print a short, pasteable bench result instead of JSON")
    args = parser.parse_args()
    try:
        report = compare(read_image(args.before), read_image(args.after), args.tracks)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(summarize(report) if args.summary else json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
