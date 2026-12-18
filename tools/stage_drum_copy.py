# SPDX-License-Identifier: MPL-2.0
"""Revalidate a paired drum overlay and stage a complete copy of ONE offline pack.

Example:
  python tools/stage_drum_copy.py 'snapshot/Rhythm/03_Rings' drums.zip \
      --pack 4 --fresh-browser --output staged-rings.zip

For an existing browser profile, pass --draft-keys keys.json instead.
Never point at a live card. This command publishes a new ZIP only, not an
installation. It preserves all original pack files including the Rings config.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MAX_OVERLAY = 8 * 1024 * 1024
MAX_PACK = 512 * 1024 * 1024
MAX_FILES = 4096
NATIVE = re.compile(r"Sessions/[0-9]{2}_Buddy Drum Copy\.ncs")
ARCHIVE = re.compile(r"PCM/[0-9]{2,3}_JQ[1-9][0-9]?-drum-copy\.wav")
JQ_SOURCE = re.compile(r"PCM/[0-9]{2,3}_JQ[1-9][0-9]?-[^/\\]+\.wav", re.I)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def read_overlay(path):
    info = path.lstat()
    check(stat.S_ISREG(info.st_mode) and info.st_size <= MAX_OVERLAY,
          "Expected a small, regular paired ZIP file.")
    with zipfile.ZipFile(path) as z:
        entries = z.infolist()
        names = {info.filename for info in entries}
        check(len(entries) == len(names) == 3 and "manifest.json" in names and
              sum(bool(NATIVE.fullmatch(n)) for n in names) == 1 and
              sum(bool(ARCHIVE.fullmatch(n)) for n in names) == 1,
              "The paired ZIP contains an unexpected member or a duplicate name.")
        check(sum(info.file_size for info in entries) <= MAX_OVERLAY and
              z.getinfo("manifest.json").file_size <= 64 * 1024,
              "The paired ZIP exceeds the offline size limit.")
        # Never extract an incoming name or accept bytes on the manifest alone.
        return {name: z.read(name) for name in names}


def export_arguments(overlay, pack_id, name):
    manifest = json.loads(overlay["manifest.json"])
    check(isinstance(manifest, dict) and manifest.get("pack") == pack_id and
          manifest.get("pack_folder") == name, "The paired ZIP does not match this numbered pack.")
    source = manifest.get("source")
    check(isinstance(source, dict) and type(source.get("project")) is int and
          1 <= source["project"] <= 64 and isinstance(source.get("files"), dict),
          "Missing source identity in the paired ZIP.")
    archives = [n for n in source["files"] if JQ_SOURCE.fullmatch(n)]
    tracks = manifest.get("tracks")
    check(len(archives) == 1 and isinstance(tracks, list) and 1 <= len(tracks) <= 7 and
          all(type(t) is int and 1 <= t <= 7 for t in tracks) and len(set(tracks)) == len(tracks),
          "Missing archive or drum-track identity in the paired ZIP.")
    return ["--source-project", str(source["project"]), "--archive", Path(archives[0]).name,
            *(arg for t in tracks for arg in ("--track", str(t)))]


def snapshot(source, into):
    """Copy regular files only; no symlinks and no colliding pack names."""
    count = size = 0
    pending = [(source, into)]
    while pending:
        folder, dest = pending.pop()
        dest.mkdir()
        seen = set()
        for child in sorted(folder.iterdir()):
            name = child.name
            folded = name.casefold()
            check(folded not in seen and not re.search(r'[<>:"/\\|?*\x00-\x1f]', name) and
                  not name.endswith((".", " ")), f"Unsafe or colliding pack name: {name!r}.")
            seen.add(folded)
            count += 1
            check(count <= MAX_FILES, "The pack snapshot has too many entries.")
            info = child.lstat()
            if stat.S_ISDIR(info.st_mode):
                pending.append((child, dest / name))
            else:
                check(stat.S_ISREG(info.st_mode), f"{name!r} is not a regular file or directory.")
                size += info.st_size
                check(size <= MAX_PACK, "The pack exceeds the offline size limit.")
                shutil.copyfile(child, dest / name)


def stage(pack, overlay_path, pack_id, output, draft_keys):
    pack = pack.absolute()
    check(stat.S_ISDIR(pack.lstat().st_mode) and
          re.fullmatch(rf"{pack_id - 1:02}_.+", pack.name) is not None,
          "Expected a local copy of the original numbered pack folder.")
    parent = output.absolute().parent.resolve(strict=True)
    dest = parent / output.name
    check(dest.suffix.lower() == ".zip" and not dest.is_relative_to(pack.resolve()),
          "Choose a new ZIP outside the source pack.")
    check(not os.path.lexists(dest), "Output ZIP already exists.")
    provided = read_overlay(overlay_path)
    args = export_arguments(provided, pack_id, pack.name)
    with tempfile.TemporaryDirectory(prefix=".cb-stage-", dir=parent) as temp:
        scratch = Path(temp)
        copied = scratch / pack.name
        snapshot(pack, copied)
        # Re-export from the actual staged bytes and current draft inventory.
        # This learns the safe destination afresh and verifies the original
        # session, archive and referenced PCM, rather than trusting a ZIP hash
        # submitted by the caller.
        ref = scratch / "verified-overlay.zip"
        basis = ["--draft-keys", str(draft_keys.resolve())] if draft_keys else ["--fresh-browser"]
        command = [os.environ.get("CB_NODE", "node"), "tools/export_drum_copy.mjs",
                   "--pack-copy", str(copied), "--pack", str(pack_id), *args,
                   *basis, "--output", str(ref)]
        rebuilt = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=45,
                                 env={**os.environ, "CB_PYTHON": sys.executable})
        check(rebuilt.returncode == 0, "The paired ZIP does not match a safe current export: " + rebuilt.stderr.strip())
        expected = read_overlay(ref)
        check(expected == provided, "The paired ZIP does not match this snapshot and draft inventory.")
        for name, data in expected.items():
            if name != "manifest.json":
                with (copied / name).open("xb") as content:
                    content.write(data)
        zip_path = scratch / "staged.zip"
        pack_path = Path("Rhythm") / pack.name
        with zipfile.ZipFile(zip_path, "x", compression=zipfile.ZIP_DEFLATED) as output_zip:
            for path in sorted(copied.rglob("*")):
                if path.is_file():
                    output_zip.write(path, (pack_path / path.relative_to(copied)).as_posix())
        with zipfile.ZipFile(zip_path) as output_zip:
            check(output_zip.testzip() is None, "The staged ZIP did not verify.")
        os.link(zip_path, dest)  # Same volume; never replace an existing path.
    manifest = json.loads(expected["manifest.json"])
    return {"scope": "Offline snapshot ZIP only; no hardware or card writes.",
            "pack": pack_id, "folder": pack_path.as_posix(),
            "destination": manifest["destination"], "zip": str(dest)}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("pack_copy", type=Path, help="local copy of the original numbered pack")
    p.add_argument("overlay", type=Path, help="two-file ZIP from export_drum_copy.mjs")
    p.add_argument("--pack", type=int, choices=range(1, 32), required=True, help="confirmed SD pack ID")
    p.add_argument("--output", type=Path, required=True, help="new ZIP path, outside the source pack")
    basis = p.add_mutually_exclusive_group(required=True)
    basis.add_argument("--draft-keys", type=Path, help="JSON list of browser keys, not values")
    basis.add_argument("--fresh-browser", action="store_true", help="use a fresh profile with no drafts")
    args = p.parse_args()
    try:
        report = stage(args.pack_copy, args.overlay, args.pack, args.output, args.draft_keys)
    except (ValueError, OSError, RuntimeError, NotImplementedError, zipfile.BadZipFile, subprocess.SubprocessError) as error:
        p.error(str(error))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
