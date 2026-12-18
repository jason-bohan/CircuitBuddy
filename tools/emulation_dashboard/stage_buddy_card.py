"""Build a private FAT32 image for the emulated Rhythm from an offline 00_Buddy backup.

On Linux with dosfstools and mtools installed, run from the repo root:
  python3 tools/emulation_dashboard/stage_buddy_card.py /path/to/00_Buddy \
      --engines /path/to/engines --output build/paired-packs/buddy.img
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stage_drum_copy import snapshot


PROJECT = Path("Rhythm/00_Buddy/Sessions/00_Buddy Backbeat.ncs")
BUILD = Path(__file__).resolve().parents[2] / "build"


def inventory(root):
    return {p.relative_to(root): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


def stage(pack, engines, output):
    if pack.name != "00_Buddy" or not stat.S_ISDIR(pack.lstat().st_mode):
        raise ValueError("Select an offline copy of the 00_Buddy pack directory.")
    if not (pack / PROJECT.relative_to("Rhythm/00_Buddy")).is_file():
        raise ValueError("Missing the slot-one project Sessions/00_Buddy Backbeat.ncs.")
    destination = output.parent.resolve() / output.name
    if not destination.is_relative_to(BUILD.resolve()) or destination.suffix != ".img":
        raise ValueError("Choose a new .img file inside the checkout's ignored build directory.")
    if destination.is_relative_to(pack.resolve()) or (engines and destination.is_relative_to(engines.resolve())):
        raise ValueError("Keep the output outside the offline source directories.")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    for tool in ("mkfs.fat", "mcopy", "fsck.fat"):
        if not shutil.which(tool):
            raise RuntimeError(f"{tool} is required. Install dosfstools and mtools on Linux.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        work = Path(tmp)
        source = work / "source"
        (source / "Rhythm").mkdir(parents=True)
        copied = source / "Rhythm/00_Buddy"
        snapshot(pack, copied)
        config = copied / "engine.cfg"
        if config.is_file():
            engine = config.read_text(encoding="ascii").strip()
            if not re.fullmatch(r"[\w.-]+\.dse", engine, flags=re.ASCII):
                raise ValueError("Expected one engine filename in engine.cfg.")
            if engines is None or not (engines / engine).is_file() or not stat.S_ISREG((engines / engine).lstat().st_mode):
                raise ValueError(f"Supply the offline --engines directory containing {engine}.")
            (source / "engines").mkdir()
            shutil.copyfile(engines / engine, source / "engines" / engine)
        expected = inventory(source)
        payload_bytes = sum((source / name).stat().st_size for name in expected)
        # A power-of-two capacity is representable in the SD model's CSD geometry.
        capacity = max(64 << 20, 1 << (payload_bytes * 2 - 1).bit_length())
        image = work / "card.img"
        with image.open("xb") as disk:
            disk.truncate(capacity)
        subprocess.run(["mkfs.fat", "-F", "32", "-n", "BUDDY", image], check=True)
        subprocess.run(["mcopy", "-s", "-i", image, *sorted(source.iterdir()), "::/"], check=True)
        subprocess.run(["fsck.fat", "-n", image], check=True)
        restored = work / "readback"
        restored.mkdir()
        subprocess.run(["mcopy", "-s", "-i", image, "::/*", restored], check=True)
        if inventory(restored) != expected:
            raise ValueError("FAT readback differs from the offline pack or engine.")
        os.link(image, destination)  # Publish only the verified regular file, never replace media.
        return len(expected), expected[PROJECT]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("--engines", type=Path)
    parser.add_argument("--output", type=Path, default=BUILD / "paired-packs/buddy.img")
    args = parser.parse_args()
    count, digest = stage(args.pack, args.engines, args.output)
    print(f"{args.output}: verified {count} files; {PROJECT} SHA-256 {digest}")
