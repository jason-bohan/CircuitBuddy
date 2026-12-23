#!/usr/bin/env python3
"""Build or verify the portable, unsigned Xcode source download (no signing)."""
import argparse
import hashlib
import re
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "downloads/CircuitBuddyDisplay-Xcode.zip"
README = ROOT / "downloads/README.md"
PREFIX = "CircuitBuddyDisplay-Xcode/"
SDK = "platform/fm1-base"
STATIC_PATHS = ("LICENSE", "firmware/shapes.h")
APP_PATHS = ("ios/CircuitBuddyDisplay", "ios/CircuitBuddyDisplay.xcodeproj")
FONT_PATHS = ("assets/fonts/Barlow-OFL.txt", "assets/fonts/BarlowSemiCondensed-SemiBold.ttf")
START = """CircuitBuddy Display for iPhone — Xcode source

Source commit: {source}

On your Mac:
1. Unzip, then open ios/CircuitBuddyDisplay.xcodeproj in Xcode.
2. Connect your iPhone. Sign in with your Apple Account in Xcode. In the
   app target's Signing & Capabilities, choose your Personal Team.
3. Select your iPhone as the run destination and click Run. Enable
   Developer Mode on the iPhone if prompted.
4. On compatible FM-1 firmware enable Wireless Display, and use the
   app's connection screen to choose the FM-1. Tap Song to show the rack
   or Live to follow the instrument's current page.

To bench Buddy Play on a powered dock, note the source commit above and your
FM-1 build. With the laptop bridge closed, turn a knob, hold and release one
note and reconnect the display. Check that values and voice state follow.

Keep the entire folder together. The source includes the required shapes,
Barlow font and its license. No paid membership or TestFlight is needed.
With free signing you may need to re-run the app in Xcode after seven days.
This is not an IPA and does not install or change FM-1 firmware.
"""


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def source_paths(root, source):
    paths = git(root, "ls-tree", "-r", "--name-only", source,
                *APP_PATHS).decode().splitlines()
    if not paths or "ios/CircuitBuddyDisplay.xcodeproj/project.pbxproj" not in paths:
        raise ValueError("Missing Xcode project at source commit")
    return sorted([*paths, *STATIC_PATHS])


def git_checkout(root):
    # check_all.py's Windows-to-WSL source export intentionally omits .git.
    return (root / ".git").exists()


def checkout_paths(root):
    if git_checkout(root):
        return source_paths(root, "HEAD")
    paths = [path.relative_to(root).as_posix() for folder in APP_PATHS
             for path in (root / folder).rglob("*") if path.is_file()
             and "xcuserdata" not in path.parts and not path.name.startswith(".")]
    if "ios/CircuitBuddyDisplay.xcodeproj/project.pbxproj" not in paths:
        raise ValueError("Missing Xcode project in exported checkout")
    return sorted([*paths, *STATIC_PATHS])


def pinned_files(root, source):
    source = git(root, "rev-parse", "--verify", f"{source}^{{commit}}").decode().strip()
    link = git(root, "ls-tree", source, SDK).decode().split()
    if len(link) != 4 or link[:2] != ["160000", "commit"] or link[-1] != SDK:
        raise ValueError("Source must pin the FM-1 SDK submodule")
    files = {p: git(root, "show", f"{source}:{p}") for p in source_paths(root, source)}
    for path in FONT_PATHS:
        files[f"{SDK}/{path}"] = git(root / SDK, "show", f"{link[2]}:{path}")
    files["SOURCE_COMMIT.txt"] = (source + "\n").encode()
    files["START-HERE.txt"] = START.format(source=source).encode()
    return source, files


def pack(root, source, archive):
    source, files = pinned_files(root, source)
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for path, data in sorted(files.items()):
            entry = zipfile.ZipInfo(PREFIX + path, (2020, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            bundle.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return source, hashlib.sha256(archive.read_bytes()).hexdigest()


def verify(root, archive, readme, extract_root=None):
    """Compare all unpacked build inputs to current checkout, not merely ZIP CRCs.

    CI may shallow-clone the PR's merge commit, so provenance is recorded as a
    source commit in the ZIP and README; checkout content equality is the gate.
    """
    metadata = readme.read_text(encoding="utf-8")
    source = re.search(r"^Source commit: `([0-9a-f]{40})`$", metadata, re.MULTILINE)
    sha = re.search(r"^SHA-256: `([0-9a-f]{64})`$", metadata, re.MULTILINE)
    if source is None or sha is None or hashlib.sha256(archive.read_bytes()).hexdigest() != sha[1]:
        raise ValueError("Download README source or SHA-256 does not match archive")
    paths = checkout_paths(root) + [f"{SDK}/{p}" for p in FONT_PATHS]
    expected = {path: (root / path).read_bytes() for path in paths}
    expected["SOURCE_COMMIT.txt"] = (source[1] + "\n").encode()
    expected["START-HERE.txt"] = START.format(source=source[1]).encode()
    # If the pinned commit is available, also prove that provenance. A shallow
    # merge checkout and the WSL export still have the byte-for-byte input gate.
    if git_checkout(root) and subprocess.run(["git", "-C", str(root), "cat-file", "-e", f"{source[1]}^{{commit}}"],
                                              check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        _, pinned = pinned_files(root, source[1])
        if pinned != expected:
            raise ValueError("Pinned source commit does not match the current Xcode inputs")
    with zipfile.ZipFile(archive) as bundle:
        names = bundle.namelist()
        if len(names) != len(set(names)) or set(names) != {PREFIX + path for path in expected}:
            raise ValueError("Download has missing, duplicate or unexpected entries")
        for path, data in expected.items():
            if bundle.read(PREFIX + path) != data:
                raise ValueError(f"Stale or modified Xcode download entry: {path}")
        if extract_root is not None:
            # Write validated bytes only under a new folder (no arbitrary ZIP paths).
            target = extract_root / PREFIX.rstrip("/")
            target.mkdir(parents=True, exist_ok=False)
            for path, data in expected.items():
                destination = target / path
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(data)
    return source[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("pack", "verify"))
    parser.add_argument("--source", default="HEAD", help="Commit whose app, shapes and SDK font go into the ZIP")
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--readme", type=Path, default=README)
    parser.add_argument("--extract-root", type=Path, help="Verify and write the portable tree to a new folder")
    args = parser.parse_args()
    if args.action == "pack":
        source, sha = pack(ROOT, args.source, args.archive)
        text = args.readme.read_text(encoding="utf-8")
        text, n1 = re.subn(r"^Source commit: `[0-9a-f]{40}`$", f"Source commit: `{source}`", text, flags=re.MULTILINE)
        text, n2 = re.subn(r"^SHA-256: `[0-9a-f]{64}`$", f"SHA-256: `{sha}`", text, flags=re.MULTILINE)
        if (n1, n2) != (1, 1):
            raise ValueError("Expected one source and hash line in download README")
        args.readme.write_text(text, encoding="utf-8")
    source = verify(ROOT, args.archive, args.readme, args.extract_root)
    print(f"Verified portable Xcode source {source} ({args.archive.name})")


if __name__ == "__main__":
    main()
