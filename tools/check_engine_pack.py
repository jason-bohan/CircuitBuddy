"""Inspect a backed-up Rhythm pack before trying an Arrhythmia track-8 engine."""
import argparse
import filecmp
import re
import subprocess
import sys
from pathlib import Path


if __package__:
    from .rhythm_project_format import PROJECT_SIZE, SAMPLE_SLOTS_AT, is_project
else:
    from rhythm_project_format import PROJECT_SIZE, SAMPLE_SLOTS_AT, is_project

# The same native project layout used by web/rhythm-kit.js.
TRACK_8_SLOT = SAMPLE_SLOTS_AT + 7


def child(folder, name):
    """FAT names are case-insensitive even when a backup is on Linux."""
    matches = [p for p in folder.iterdir() if p.name.casefold() == name.casefold()]
    if len(matches) > 1:
        raise ValueError(f"Ambiguous {name} in {folder}")
    return matches[0] if matches else None


def engine_filename(name):
    if not re.fullmatch(r"[a-z0-9_-]{1,8}\.dse", name.lower(), re.ASCII) or name.lower() == "default.dse":
        raise ValueError(f"Invalid Rhythm engine filename: {name!r}")
    return name.lower()


def configured_engine(pack, engines):
    config = child(pack, "engine.cfg")
    if config is None and engines is not None:
        config = child(engines, "default.cfg")
    if config is None:
        return "Samples (no pack or card selection)"
    with config.open("rb") as stream:
        data = stream.read(33)
    lines = data.decode("ascii").splitlines()
    if len(data) > 32 or len(lines) != 1:
        raise ValueError(f"Expected one engine selection in {config}")
    value = lines[0].lower()
    if value == "none":
        return f"Samples ({config.name} selects none)"
    name = engine_filename(value)
    selected = child(engines, name) if engines else None
    if selected is None or not selected.is_file():
        return f"{name} ({config.name}; engine file missing, host falls back to samples)"
    return f"{name} ({config.name}; engine file present)"


def inspect_pack(pack, candidate):
    if pack.parent.name.casefold() != "rhythm":
        raise ValueError("Expected a card backup with the pack at Rhythm/<pack>")
    name = engine_filename(candidate.name)
    if not candidate.is_file():
        raise ValueError(f"Missing candidate engine: {candidate}")
    engines = child(pack.parent.parent, "engines")
    selection = configured_engine(pack, engines)
    installed = child(engines, name) if engines else None
    if installed is None:
        copy = "absent"
    elif not installed.is_file():
        raise ValueError(f"Expected an engine file at {installed}")
    elif filecmp.cmp(candidate, installed, shallow=False):
        copy = "matches candidate"
    else:
        copy = "same filename, different contents"

    sessions, pcm = child(pack, "Sessions"), child(pack, "PCM")
    if not sessions or not pcm:
        raise ValueError(f"Missing Sessions or PCM in {pack}")
    projects = sorted((p for p in sessions.iterdir() if p.suffix.lower() == ".ncs"), key=lambda p: p.name.casefold())
    if not projects:
        raise ValueError(f"No saved .ncs projects in {sessions}")
    slots = {}
    for wav in pcm.iterdir():
        match = re.fullmatch(r"(\d{2,3})_.*\.wav", wav.name, re.I | re.ASCII)
        if match and wav.is_file():
            slots.setdefault(int(match[1]), []).append(wav.name)

    report = [f"Pack: {pack.name}", f"Configured track 8: {selection}",
              f"Candidate card copy ({name}): {copy}", "Native track 8 base sample by project:"]
    for project in projects:
        if project.stat().st_size != PROJECT_SIZE:
            raise ValueError(f"Unsupported project size: {project.name}")
        data = project.read_bytes()
        if not is_project(data):
            raise ValueError(f"Unsupported project image: {project.name}")
        slot = data[TRACK_8_SLOT]
        if slot >= 128:
            raise ValueError(f"Invalid sample slot {slot} in {project.name}")
        files = slots.get(slot, [])
        if len(files) != 1:
            raise ValueError(f"{project.name}: slot {slot:02d} has {len(files)} matching WAV files")
        report.append(f"  {project.name}: file slot {slot:02d} ({files[0]})")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path, help="card backup's Rhythm/<pack> directory")
    parser.add_argument("candidate", type=Path, help="candidate .dse engine")
    parser.add_argument("--sdk", required=True, type=Path, help="trusted local Arrhythmia SDK checkout")
    parser.add_argument("--build", required=True, type=int, help="installed Arrhythmia host build number")
    args = parser.parse_args(argv)
    if args.build <= 0:
        parser.error("--build must be positive")
    try:
        report = inspect_pack(args.pack.resolve(), args.candidate.resolve())
        checker = (args.sdk / "tools" / "module.py").resolve(strict=True)
        print("\n".join(report), flush=True)
        print(f"Static check for host build {args.build}:", flush=True)
        return subprocess.run([sys.executable, "-I", "-B", str(checker), "card", "engine-put",
                               f"--check={args.build}", str(args.candidate.resolve())]).returncode
    except (OSError, ValueError) as error:
        print(f"Inspection failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
