"""Desktop reference for CircuitBuddy save recovery. One writer per song folder.

Layout of a song folder:
    song-0.json, song-1.json   two alternating revisions; the newer valid one wins
    audio/<sha256>.wav         recorded takes, named by content, written before any
                               revision that references them is published

A save writes its new audio first and reads each file back, then writes the project
revision into the older slot. A crash at any point leaves the previous revision and
every file it references untouched. Audio referenced by neither kept revision is
removed only after the new revision is on disk.
"""
import hashlib
import re
import struct
import json
import os
import tempfile
from pathlib import Path

FORMAT = 2


class ProjectError(ValueError):
    pass


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def migrate(record):
    """Bring an older record up to FORMAT. Format 1 had no recorded audio."""
    if record["format"] == 1:
        record = dict(record, format=2, audio={})
    if record["format"] != FORMAT:
        raise ProjectError("Unsupported project version")
    return record


# ---- Product 2 engine-track contract (docs/ENGINE_TRACKS.md), mirrored from web/engine-slots.js
DRUM, WTS, RESAMPLE, BASS, CHORD, FM, ORGAN, FORMANT = 1, 2, 3, 4, 5, 6, 7, 8
POOL_BLOCKS, BLOCK_FRAMES = 384, 128  # native take pool: 384 blocks of 128 frames
TAKE_FRAMES = 32768  # one take, about 1.49 s at 22,050 Hz
KIT_LOCKS = ("start", "cutoff", "drive")  # kitShape in web/drum-kit.js, 0-127
PATCH_CONTROLS = {BASS: {"16", "17"}, CHORD: {"18"}, FM: {"19", "20", "23"}, FORMANT: {"21", "24"}}


def _int(v, lo, hi):
    return type(v) is int and lo <= v <= hi


def _check_automation(points, bars, kind, parked=False):
    allowed = PATCH_CONTROLS.get(kind, set())
    if not parked:
        allowed = allowed | {"22", "74", "93"}  # existing projects keep WTS controls across reassignment
    if not isinstance(points, dict):
        raise ProjectError("Invalid automation")
    for tick, ccs in points.items():
        if not (isinstance(tick, str) and re.fullmatch(r"[0-9]{1,18}", tick) and _int(int(tick), 0, bars * 96 - 1)) \
                or not isinstance(ccs, dict) or any(cc not in allowed or not _int(v, 0, 3 if cc == "93" else 127)
                                                   for cc, v in ccs.items()):
            raise ProjectError("Invalid automation")


def check_phrase(p, max_notes=4, kind=WTS):
    """Same rules as checkedPhrase() in web/engine-slots.js."""
    if not isinstance(p, dict) or not _int(p.get("version"), 1, 1) or not _int(p.get("bars"), 1, 2**53 - 1) \
            or not isinstance(p.get("notes"), dict) or not isinstance(p.get("automation"), dict):
        raise ProjectError("Invalid phrase")
    bars = p["bars"]
    for step, n in p["notes"].items():
        if not (isinstance(step, str) and re.fullmatch(r"[0-9]{1,18}", step) and _int(int(step), 0, bars * 16 - 1)) or not isinstance(n, dict) \
                or not _int(n.get("pitch"), 29, 103) or not _int(n.get("velocity"), 1, 127) \
                or not _int(n.get("gate"), 1, 2**53 - 1):
            raise ProjectError("Invalid phrase note")
    chords = p.get("chords", {})
    if not isinstance(chords, dict):
        raise ProjectError("Invalid chords")
    for step, extra in chords.items():
        if step not in p["notes"] or not isinstance(extra, list) or len(extra) >= max_notes:
            raise ProjectError("Invalid chord")
        seen = {p["notes"][step]["pitch"]}
        for n in extra:
            if not isinstance(n, dict) or not _int(n.get("pitch"), 29, 103) or n["pitch"] in seen \
                    or not _int(n.get("velocity"), 1, 127) or not _int(n.get("gate"), 1, 2**53 - 1):
                raise ProjectError("Invalid chord note")
            seen.add(n["pitch"])
    for note in (*p["notes"].values(), *(n for chord in chords.values() for n in chord)):
        if "scan" in note and not _int(note["scan"], 0, 127):
            raise ProjectError("Invalid hit Scan lock")
        for lock in KIT_LOCKS:  # per-hit kit locks (docs/PARAMETER_LOCKS.md)
            if lock in note and not _int(note[lock], 0, 127):
                raise ProjectError(f"Invalid hit {lock} lock")
    _check_automation(p["automation"], bars, kind)
    banks = p.get("automationByEngine", {})
    if not isinstance(banks, dict):
        raise ProjectError("Invalid engine automation")
    for owner, points in banks.items():
        if owner not in {str(k) for k in PATCH_CONTROLS} or int(owner) == kind:
            raise ProjectError("Invalid automation owner")
        _check_automation(points, bars, int(owner), parked=True)
    return p


def _wav_frames(data):
    """Mono 16-bit frames in a RIFF/WAVE file, or None if it isn't one."""
    if not isinstance(data, (bytes, bytearray)) or len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    if int.from_bytes(data[4:8], "little") not in (0, len(data) - 8):
        return None
    fmt = None
    frames = None
    i = 12
    while i + 8 <= len(data):
        size = int.from_bytes(data[i + 4:i + 8], "little")
        if i + 8 + size > len(data):
            return None
        if data[i:i + 4] == b"fmt " and size >= 16:
            fmt = struct.unpack_from("<HHIIHH", data, i + 8)
        if data[i:i + 4] == b"data" and size % 2 == 0:
            frames = size // 2
        i += 8 + size + (size & 1)
    if fmt and fmt[0:2] == (1, 1) and fmt[2] and fmt[4:6] == (2, 16) and frames:
        return frames
    return None


def check_engines(engines, takes):
    """engines: the eight-track list. takes: {name: wav bytes or None} the project will hold.

    Track 1 is the Drum Kit, track 2 the primary WTS (patch only), tracks 3-8 any engine.
    A Resample track names its take; the take must be in the project's audio.
    """
    if not isinstance(engines, list) or len(engines) > 8:
        raise ProjectError("Invalid engine track list")
    if sum(isinstance(slot, dict) and slot.get("type") == FORMANT for slot in engines) > 1:
        raise ProjectError("Only one Rhythm Formant can be assigned")
    frames_used = 0
    for i, s in enumerate(engines):
        if s is None:
            continue
        if not isinstance(s, dict):
            raise ProjectError(f"Track {i + 1}: invalid entry")
        kind, patch = s.get("type"), s.get("patch")
        if not _int(kind, DRUM, FORMANT):
            raise ProjectError(f"Track {i + 1}: invalid engine")
        if "arp" in s and (kind not in (WTS, CHORD, FM, ORGAN, FORMANT) or not _int(s["arp"], 0, 3)):
            raise ProjectError(f"Track {i + 1}: invalid arpeggiator setting")
        if "kit" in s:
            k = s["kit"]
            def vector(field, count, maximum, allow_empty=False):
                values = k.get(field)
                return isinstance(values, list) and len(values) == count and all(
                    (allow_empty and v is None) or _int(v, 0, maximum) for v in values)
            if (not (i == 0 or 2 <= i < 8) or kind != DRUM or "samples" in s or not isinstance(k, dict)
                    or not vector("sounds", 16, 127, True) or not vector("pads", 8, 15)
                    or not vector("positions", 8, 31) or len(set(k["positions"])) != 8
                    or not _int(k.get("shape"), 0, 4)
                    # Optional base sound for each of the 16 sounds, as checkKit() in web/drum-kit.js.
                    or any(lock in k and not vector(lock, 16, 127) for lock in KIT_LOCKS)):
                raise ProjectError("Invalid drum kit")
            if k["shape"] < 4:
                width = (4, 3, 8, 2)[k["shape"]]
                anchor = k["positions"][0]
                x, y = min(anchor % 8, 8-width), min(anchor // 8, 4-((7//width)+1))
                if k["positions"] != [(y+j//width)*8+x+j%width for j in range(8)]:
                    raise ProjectError("Invalid kit shape")
        if i == 1:
            if kind != WTS or not _valid_wts(patch) or "phrase" in s or "take" in s:
                raise ProjectError("Track 2: invalid primary WTS patch")
            continue
        if i == 0 and kind != DRUM:
            raise ProjectError(f"Track {i + 1}: invalid engine")
        if patch is not None and not (kind == BASS and _valid_bass(patch) or kind == CHORD and _valid_chord(patch) or kind == FM and _valid_fm(patch)
                                      or kind == ORGAN and _valid_organ(patch)
                                      or kind == WTS and _valid_wts(patch)):
            raise ProjectError(f"Track {i + 1}: invalid patch")
        if "samples" in s and (kind != DRUM or not isinstance(s["samples"], list) or len(s["samples"]) != 8
                               or not all(_int(v, 0, 127) for v in s["samples"])):
            raise ProjectError(f"Track {i + 1}: invalid kit sample references")
        if "take" in s:
            if kind != RESAMPLE:
                raise ProjectError(f"Track {i + 1}: only Resample holds a take")
            if not isinstance(s["take"], str) or s["take"] not in takes:
                raise ProjectError(f"Track {i + 1}: take {s['take']} is not in the project")
            frames = _wav_frames(takes[s["take"]] or b"")
            if frames is None:
                raise ProjectError(f"Track {i + 1}: take requires complete mono 16-bit PCM")
            if frames > TAKE_FRAMES:
                raise ProjectError(f"Track {i + 1}: take is longer than one FM-1 take (1.49 s)")
            frames_used += -(-frames // BLOCK_FRAMES) * BLOCK_FRAMES
        phrase = check_phrase(s.get("phrase"), 16 if "kit" in s else 4, kind)
        if "fill" in s:  # a synth lane's Fill section, as validateSlots() in web/engine-slots.js
            if kind == DRUM:
                raise ProjectError(f"Track {i + 1}: invalid Fill owner")
            check_phrase(s["fill"], 4, kind)
        if "kit" in s:
            hits = list(phrase["notes"].values())
            for extra in (phrase.get("chords") or {}).values():
                hits.extend(extra)
            if any(not _int(n["pitch"], 48, 63) for n in hits):
                raise ProjectError("Invalid kit note")
    if frames_used > POOL_BLOCKS * BLOCK_FRAMES:
        raise ProjectError("Project takes exceed the FM-1 track RAM pool")
    return engines


def _valid_bass(p):  # cutoff, resonance, poly, arp[, env mod, decay, accent, drive, wave, slide] (docs/BASS_ENGINE.md)
    return isinstance(p, list) and len(p) in (4, 10) and all(_int(v, 0, (127, 127, 1, 3)[i] if i < 4 else 127)
                                                            for i, v in enumerate(p))


def _valid_organ(p):
    return isinstance(p, list) and len(p) == 2 and _int(p[0], 0, 3) and _int(p[1], 0, 127)


def _valid_fm(p):  # ratio, depth, feedback, decay (firmware/fm.h)
    return isinstance(p, list) and len(p) == 4 and all(_int(v, 0, (7, 127, 127, 127)[i]) for i, v in enumerate(p))


def _valid_chord(p):  # quality, voicing, strum, tone (firmware/chord.h)
    return isinstance(p, list) and len(p) == 4 and all(_int(v, 0, (9, 3, 3, 127)[i]) for i, v in enumerate(p))


def _valid_wts(p):  # scan, chorus mode, tone
    return isinstance(p, list) and len(p) == 3 and all(_int(v, 0, 3 if i == 1 else 127) for i, v in enumerate(p))


def read_revisions(folder, *, fingerprints=None):
    """Read revision slots; optionally capture hashes of the exact bytes parsed."""
    valid = []
    damaged = False
    for slot in (0, 1):
        try:
            raw = (folder / f"song-{slot}.json").read_bytes()
        except FileNotFoundError:
            continue
        if fingerprints is not None:
            fingerprints[slot] = digest(raw)
        try:
            envelope = json.loads(raw)
            record = envelope["record"]
            if digest(encode(record)) != envelope["sha256"]:
                raise ValueError("Checksum mismatch")
            if type(record["format"]) is not int or record["format"] < 1:
                raise ValueError("Invalid format")
            record = migrate(record)
            if type(record["revision"]) is not int or record["revision"] < 1:
                raise ValueError("Invalid revision")
            if not isinstance(record["song"], dict) or not isinstance(record["rhythm"], dict):
                raise ValueError("Invalid project")
            if not isinstance(record["audio"], dict) or any(
                    not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha)
                    for sha in record["audio"].values()):
                raise ValueError("Invalid audio list")
            valid.append((record["revision"], slot, record))
        except ProjectError:
            raise
        except (ValueError, KeyError, TypeError):
            damaged = True
    if damaged and not valid:
        raise ProjectError("No readable project revision")
    return sorted(valid, key=lambda r: (r[0], r[1])), damaged


def sync_directory(path):
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def publish(source, target):
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        move = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
        move.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD)
        move.restype = wintypes.BOOL
        if not move(str(source), str(target), 0x1 | 0x8):  # REPLACE_EXISTING | WRITE_THROUGH
            raise ctypes.WinError(ctypes.get_last_error())
    else:
        os.replace(source, target)


def write_verified(path, data):
    """Write through a temp file in the same folder, fsync, read back, then rename."""
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp_path = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if temp_path.read_bytes() != data:
            raise OSError(f"Verification failed: {path.name}")
        publish(temp_path, path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def store_audio(folder, takes):
    """takes: {name: wav bytes}. Returns {name: sha256} once every file is on disk and verified."""
    refs = {}
    if not takes:
        return refs
    audio = folder / "audio"
    audio.mkdir(exist_ok=True)
    for name, data in takes.items():
        if not isinstance(data, (bytes, bytearray)) or not data:
            raise ProjectError(f"Empty take: {name}")
        sha = digest(bytes(data))
        path = audio / f"{sha}.wav"
        if not (path.exists() and digest(path.read_bytes()) == sha):
            write_verified(path, bytes(data))
        refs[name] = sha
    return refs


def missing_audio(folder, record):
    """Names whose file is absent or no longer matches its digest."""
    missing = []
    for name, sha in sorted(record["audio"].items()):
        path = folder / "audio" / f"{sha}.wav"
        try:
            if digest(path.read_bytes()) != sha:
                missing.append(name)
        except FileNotFoundError:
            missing.append(name)
    return missing


def recover_audio_revision(folder, revisions):
    """Prefer the newest complete audio set without crossing Rhythm identities."""
    newest = revisions[-1]
    missing = missing_audio(folder, newest[2])
    if missing:
        for candidate in reversed(revisions[:-1]):
            record = candidate[2]
            if record["rhythm"] == newest[2]["rhythm"] and not missing_audio(folder, record):
                return candidate, []
    return newest, missing


def collect_audio(folder):
    """Remove audio files that neither kept revision references."""
    audio = folder / "audio"
    if not audio.is_dir():
        return []
    revisions, _ = read_revisions(folder)
    keep = {sha for _, _, record in revisions for sha in record["audio"].values()}
    removed = []
    for path in audio.glob("*.wav"):
        if path.stem not in keep:
            path.unlink()
            removed.append(path.name)
    return sorted(removed)


def save(folder, song, rhythm, takes=None, keep_audio=None):
    """rhythm is the observed pack/project/sample identity of an already saved Rhythm half.

    takes are newly recorded WAVs {name: bytes}; keep_audio names audio already in the
    latest recoverable revision that this revision still uses. Both end up in the
    record's audio map.
    """
    folder = Path(folder)
    created = [d for d in (folder, *folder.parents) if not d.exists()]
    folder.mkdir(parents=True, exist_ok=True)
    for directory in reversed(created):
        sync_directory(directory.parent)
    revisions, _ = read_revisions(folder)
    if not isinstance(song, dict) or not isinstance(rhythm, dict) or not rhythm:
        raise ProjectError("Missing song or Rhythm identity")
    if revisions:
        previous, _ = recover_audio_revision(folder, revisions)
        revision, slot = revisions[-1][0] + 1, 1 - previous[1]
    else:
        previous = None
        revision, slot = 1, 0
    audio = {}
    if keep_audio:
        prior_audio = previous[2]["audio"] if previous else {}
        unknown = [n for n in keep_audio if n not in prior_audio]
        if unknown:
            raise ProjectError("Not in the saved project: " + ", ".join(sorted(unknown)))
        audio.update({n: prior_audio[n] for n in keep_audio})
        lost = missing_audio(folder, dict(audio=audio))
        if lost:
            raise ProjectError("Audio missing on card: " + ", ".join(lost))
    if "engines" in song:  # checked before anything reaches the card
        held = {n: (folder / "audio" / f"{sha}.wav").read_bytes() for n, sha in audio.items()}
        held.update(takes or {})
        check_engines(song["engines"], held)
    audio.update(store_audio(folder, takes))  # before the record that names it
    if audio:
        sync_directory(folder / "audio")  # includes verified files reused after a failed publish
        sync_directory(folder)  # the audio/ entry itself
    record = dict(format=FORMAT, revision=revision, rhythm=rhythm, song=song, audio=audio)
    write_verified(folder / f"song-{slot}.json",
                   encode(dict(record=record, sha256=digest(encode(record)))))
    sync_directory(folder)  # both manifest names must be durable before orphan collection
    collect_audio(folder)
    return revision


def check_revision_engines(folder, record):
    """Validate the engine state of a revision whose audio was already checked."""
    if "engines" in record["song"]:
        takes = {name: (folder / "audio" / f"{sha}.wav").read_bytes()
                 for name, sha in record["audio"].items()}
        check_engines(record["song"]["engines"], takes)


def checked_load_revision(folder, revisions, connected_rhythm):
    """Return the exact slot and record selected by the normal loader."""
    if not revisions:
        raise ProjectError("Project not found")
    if revisions[-1][2]["rhythm"] != connected_rhythm:
        raise ProjectError("Connect the matching Rhythm pack, project and sample revision")
    selected, missing = recover_audio_revision(folder, revisions)
    if missing:
        raise ProjectError("Audio missing on card: " + ", ".join(missing))
    check_revision_engines(folder, selected[2])
    return selected


def load(folder, connected_rhythm):
    """Newest revision whose Rhythm half matches and whose audio is all present."""
    folder = Path(folder)
    revisions, damaged = read_revisions(folder)
    revision, _, record = checked_load_revision(folder, revisions, connected_rhythm)
    return record["song"], revision, damaged or revision != revisions[-1][0]


def load_audio(folder, name):
    """A take from the same recovered revision used by load."""
    folder = Path(folder)
    revisions, _ = read_revisions(folder)
    if not revisions:
        raise ProjectError(f"No take named {name}")
    (_, _, record), missing = recover_audio_revision(folder, revisions)
    if missing:
        raise ProjectError("Audio missing on card: " + ", ".join(missing))
    if name not in record["audio"]:
        raise ProjectError(f"No take named {name}")
    sha = record["audio"][name]
    data = (folder / "audio" / f"{sha}.wav").read_bytes()
    if digest(data) != sha:
        raise ProjectError(f"Audio damaged on card: {name}")
    return data
