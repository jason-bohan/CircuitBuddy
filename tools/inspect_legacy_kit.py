# SPDX-License-Identifier: MPL-2.0
"""Read-only FM-1 sample budget check for selected tracks in an offline Rhythm copy.

Example: python tools/inspect_legacy_kit.py COPY.ncs PACK/PCM --tracks 1 2 3
The result separates base sample fit from differences against the authored\npattern subset. It never approves or writes a conversion.
"""
import argparse
import json
from pathlib import Path
import re
import struct

if __package__:
    from .rhythm_project_format import (
        PATTERN_START, PATTERN_STRIDE, PATTERN_TRACK_STRIDE as TRACK_STRIDE, PROJECT_SIZE,
        SAMPLE_SLOTS_AT as SAMPLE_SLOTS, is_project_v1)  # noqa: F401 (re-exported for the audit)
else:
    from rhythm_project_format import (
        PATTERN_START, PATTERN_STRIDE, PATTERN_TRACK_STRIDE as TRACK_STRIDE, PROJECT_SIZE,
        SAMPLE_SLOTS_AT as SAMPLE_SLOTS, is_project_v1)  # noqa: F401
POOL_FRAMES = 16384  # firmware/fm1-kit.h
SOURCE_RATE, DEVICE_RATE = 48000, 44100
SAMPLE_NAME = re.compile(r"([0-9]{2,3})_.+\.wav", re.IGNORECASE)


def pcm_info(path):
    """Validate one complete 48 or 44.1 kHz mono PCM16 file, including zero-size RIFF."""
    length = path.stat().st_size
    with path.open("rb") as wav:
        header = wav.read(12)
        if len(header) != 12 or header[:4] != b"RIFF" or header[8:] != b"WAVE":
            raise ValueError("invalid WAV header")
        if int.from_bytes(header[4:8], "little") not in (0, length - 8):
            raise ValueError("incomplete WAV")
        fmt = frames = None
        while wav.tell() < length:
            head = wav.read(8)
            if len(head) != 8:
                raise ValueError("incomplete WAV chunk")
            name, size = struct.unpack("<4sI", head)
            end = wav.tell() + size + (size & 1)
            if end > length:
                raise ValueError("incomplete WAV chunk")
            if name == b"fmt ":
                if size < 16 or fmt is not None:
                    raise ValueError("invalid WAV format chunk")
                fmt = struct.unpack("<HHIIHH", wav.read(16))
            elif name == b"data":
                if not size or size & 1 or frames is not None:
                    raise ValueError("invalid WAV data chunk")
                frames = size // 2
            wav.seek(end)
        rate = fmt[2] if fmt else 0
        if rate not in (SOURCE_RATE, DEVICE_RATE) or fmt != (1, 1, rate, rate * 2, 2, 16) or frames is None:
            raise ValueError("expected 48 or 44.1 kHz mono PCM16")
        return rate, frames


def device_frames(rate, frames):
    # Keep per-slot rounding identical to the uploader in web/rhythm-kit.js.
    return max(1, (frames * DEVICE_RATE + rate // 2) // rate)


def track_summary(image, track):
    # This layout is the RUSE v1 subset authored by tools/afterglow_pack.py.
    # Count stored hits, not events in the active song's pattern chain.
    slot = image[SAMPLE_SLOTS + track - 1]
    patterns = []
    for pat in range(8):
        base = PATTERN_START + (track - 1) * TRACK_STRIDE + pat * PATTERN_STRIDE
        steps = [image[base + i * 8:base + (i + 1) * 8] for i in range(32)]
        hits = [step for step in steps if step[2] & 63]
        locks = any(value != 255 for value in image[base + 0x128:base + PATTERN_STRIDE])
        if not hits and not locks:
            continue
        patterns.append({
            "pattern": pat + 1,
            "hits": len(hits),
            "parameter_lock_data": locks,
            "steps_outside_authored_subset": sum(
                h[0:3] != bytes((72, 6, 1)) or h[4:] != bytes((7, 255, 0, 0)) for h in hits
            ),
        })
    return {"track": track, "sample_slot": slot, "hits": sum(p["hits"] for p in patterns), "patterns": patterns}


def byte_differences(read, refs):
    return [{"offset": hex(offset), "found": read(offset), "reference": reference}
            for offset, reference in refs if read(offset) != reference]


def migration_report(image, summaries):
    """Flag differences from the authored subset, not equivalence to native playback."""
    controls = (
        ("Tune", 64), ("Start", 0), ("Length", 127), ("Slope", 64),
        ("Distortion", 0), ("HP", 0), ("LP", 127), ("Resonance", 0),
        ("Level", 100), ("Pan", 64),
    )
    tracks, by_pcm = [], {}
    project_meta = byte_differences(image.__getitem__, ((0x35, 50), (0x36, 3)))
    has_differences = bool(project_meta)
    for summary in summaries:
        track = summary["track"]
        index = track - 1
        slot = summary["sample_slot"]
        params = 0x28D16 + 41 * index
        # Match the authored defaults; equal numbers on Buddy controls alone would
        # not prove that the native and Buddy DSPs work the same way.
        offsets = (*range(10, 18), 26, 27)
        changes = [{"control": name, "found": image[params + field], "reference": ref}
                   for field, (name, ref) in zip(offsets, controls, strict=True)
                   if image[params + field] != ref]
        track_meta = byte_differences(image.__getitem__, (
            (0x28CF4 + index, 72), (0x28D06 + index, 3), (params + 5, 16), (params + 19, 127),
        ))
        outcomes = []
        counted = {p["pattern"]: p for p in summary["patterns"]}
        for pat in range(8):
            base = PATTERN_START + index * TRACK_STRIDE + pat * PATTERN_STRIDE
            header = (31 if pat == 0 else 15, 0, 3, 0, *([0] * (0x128 - 0x104)))
            metadata = byte_differences(
                lambda offset: image[base + offset], enumerate(header, start=0x100)
            )
            invalid = [step + 1 for step in range(32)
                       if image[base + step * 8 + 2] & 63
                       and not 1 <= image[base + step * 8 + 3] <= 127]
            row = counted.get(pat + 1, {})
            outside = row.get("steps_outside_authored_subset", 0)
            locks = row.get("parameter_lock_data", False)
            if metadata or invalid or outside or locks:
                outcomes.append({
                    "pattern": pat + 1,
                    "metadata_differences": metadata,
                    "unplayable_velocity_steps": invalid,
                    "steps_outside_authored_subset": outside,
                    "parameter_lock_data": locks,
                })
        tracks.append({
            "track": track,
            # Keep editable identities stable across subsetting and independent
            # of the shared PCM. Two native lanes may hit the same WAV together.
            "sound_id": index,
            "sample_slot": slot,
            "control_differences": changes,
            "track_metadata_differences": track_meta,
            "patterns": outcomes,
        })
        by_pcm.setdefault(slot, []).append(index)
        has_differences |= bool(changes or track_meta or outcomes)
    return {
        "scope": "Compared with the authored subset only; no conversion or parity is certified.",
        "has_known_differences": has_differences,
        "unverified": ["pattern chains", "track playback modes", "mix and FX", "timing and audio parity"],
        "project_metadata_differences": project_meta,
        "tracks": tracks,
        "shared_pcm": [{"sample_slot": slot, "sound_ids": sound_ids}
                       for slot, sound_ids in sorted(by_pcm.items()) if len(sound_ids) > 1],
    }


def inspect(image, pcm_folder, tracks):
    if not is_project_v1(image):
        raise ValueError("expected a complete native RUSE v1 project")
    if not tracks or len(set(tracks)) != len(tracks) or any(t not in range(1, 8) for t in tracks):
        raise ValueError("select unique drum tracks 1–7 explicitly; Track 8 is reserved")
    summaries = [track_summary(image, track) for track in sorted(tracks)]
    by_slot = {track["sample_slot"]: [] for track in summaries}
    for path in pcm_folder.iterdir():
        match = SAMPLE_NAME.fullmatch(path.name)
        if match and path.is_file() and not path.is_symlink():
            slot = int(match[1])
            if slot in by_slot:
                by_slot[slot].append(path)
    samples = []
    for slot, paths in sorted(by_slot.items()):
        line = {"slot": slot}
        samples.append(line)
        if slot > 127:
            line["error"] = "invalid sample slot"
        elif len(paths) > 1:
            line["error"] = "ambiguous sample slot"
        elif not paths:
            line["error"] = "sample file missing"
        else:
            line["file"] = paths[0].name
            try:
                rate, frames = pcm_info(paths[0])
                line.update(source_rate_hz=rate, source_frames=frames, frames=device_frames(rate, frames))
            except (OSError, ValueError) as e:
                line["error"] = str(e)
    total = None if any("error" in s for s in samples) else sum(s["frames"] for s in samples)
    return {
        "scope": "Base samples only. Pattern chains and per-step behavior are not converted or validated.",
        "tracks": summaries, "samples": samples, "rate_hz": DEVICE_RATE, "budget_frames": POOL_FRAMES,
        "required_frames": total,
        "over_budget_frames": None if total is None else max(total - POOL_FRAMES, 0),
        "fits_pcm": total is not None and total <= POOL_FRAMES,
        "migration": migration_report(image, summaries),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="offline copy of a native RUSE .ncs project")
    parser.add_argument("pcm_folder", type=Path, help="the copied pack's PCM directory")
    parser.add_argument("--tracks", nargs="+", type=int, required=True, help="selected physical drum tracks, 1–7")
    args = parser.parse_args()
    try:
        report = inspect(args.project.read_bytes(), args.pcm_folder, args.tracks)
    except (OSError, ValueError) as e:
        parser.error(str(e))
    print(json.dumps(report, indent=2))
    return 0 if report["fits_pcm"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
