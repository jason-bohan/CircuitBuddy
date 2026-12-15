"""Build the CircuitBuddy + Arrhythmia module ZIP offline; no hardware or card access."""
import argparse
import hashlib
import io
import json
import re
import stat
import struct
import subprocess
import zipfile
import zlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARRHYTHMIA_REV = "9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30"
STOCK = (
    "01life.mod", "02rain.mod", "03balls.mod", "04stars.mod", "05lights.mod",
    "09paint.mod", "10euclid.mod", "11pulse.mod", "17snake.mod", "18mole.mod",
    "19pong.mod",
)
BUDDY_SOURCE = "rhythm-companion/02cbgrid.mod"
BUDDY_NAME = "06cbgrid.mod"


def read_git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], stderr=subprocess.PIPE)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify_module(name, data):
    if not 26 <= len(data) <= 15360:
        raise ValueError(f"{name}: invalid module size")
    magic, size, crc, initial, frame, event = struct.unpack_from("<4s5I", data)
    if magic not in (b"CRM1", b"CRM2") or size != len(data):
        raise ValueError(f"{name}: invalid module header")
    header = 28 if magic == b"CRM2" else 24
    if size < header + 2:
        raise ValueError(f"{name}: truncated module header")
    clock = struct.unpack_from("<I", data, 24)[0] if header == 28 else 0
    for offset in (frame, *(x for x in (initial, event, clock) if x)):
        if not offset & 1 or not header <= offset - 1 <= size - 2:
            raise ValueError(f"{name}: invalid module entry")
    if zlib.crc32(data[:8] + bytes(4) + data[12:]) != crc:
        raise ValueError(f"{name}: invalid module header CRC")


def build_bundle(upstream, buddy, buddy_revision):
    """Read pinned files through two readers and return a deterministic ZIP."""
    rows = json.loads(upstream("web/module-assets.json"))
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Invalid upstream module manifest")
    if len(rows) != len(STOCK) or sorted(str(row.get("file")) for row in rows) != sorted(STOCK):
        raise ValueError("Upstream manifest does not contain exactly the expected stock modules")
    if len({name[:2] for name in (*STOCK, BUDDY_NAME)}) != len(STOCK) + 1:
        raise ValueError("Duplicate module pad")

    members = {}
    for row in rows:
        name = row["file"]
        data = upstream(f"web/modules/{name}")
        actual = len(data), zlib.crc32(data), digest(data)
        if actual != (row.get("size"), row.get("crc"), row.get("sha256")):
            raise ValueError(f"{name}: differs from the pinned upstream manifest")
        verify_module(name, data)
        members[f"modules/{name}"] = data

    data = buddy(BUDDY_SOURCE)
    verify_module(BUDDY_NAME, data)
    members[f"modules/{BUDDY_NAME}"] = data
    members["licenses/Arrhythmia-MIT.txt"] = upstream("LICENSE")
    members["licenses/CircuitBuddy-MPL-2.0.txt"] = buddy("LICENSE")
    members["SHA256SUMS.txt"] = "".join(
        f"{digest(value)}  {name}\n" for name, value in sorted(members.items())
    ).encode("ascii")
    members["README.txt"] = (
        "CircuitBuddy + Arrhythmia module bundle\n"
        "Target: Circuit Rhythm, Arrhythmia 0.3.3 build 7474.\n"
        "This is not firmware. No device was connected or updated to build this ZIP.\n"
        "Rain stays on pad 2; Buddy Grid uses pad 6. Only one module runs at a time.\n"
        "Back up the card before copying any files. Archive legacy 02cbgrid.mod off\n"
        "the card first. Do not overwrite a custom module without checking its slot.\n"
        "Open the module picker with Shift + Sample Rec.\n\n"
        f"Upstream guide: https://github.com/llcoolkm/arrhythmia/blob/{ARRHYTHMIA_REV}/docs/user/modules.md\n"
        f"Arrhythmia sources: https://github.com/llcoolkm/arrhythmia/tree/{ARRHYTHMIA_REV}\n"
        f"Buddy Grid sources: https://github.com/jason-bohan/CircuitBuddy/tree/{buddy_revision}/rhythm-companion\n"
    ).encode("ascii")

    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, value in sorted(members.items()):
            item = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            archive.writestr(item, value, compress_type=zipfile.ZIP_STORED)
    return output.getvalue()


def picker_layout(names):
    """Arrhythmia 7474's list_cmp, name_insert and two-pass layout for known 8.3 names."""
    def pad(name):
        prefix = name[:2]
        if prefix.isdigit() and 1 <= int(prefix) <= 32:
            return int(prefix)
        return 0

    ordered = sorted(names, key=lambda name: (not pad(name), name.upper()))
    pads = [None] * 32
    unplaced = []
    for name in ordered[:32]:
        number = pad(name)
        if number and pads[number - 1] is None:
            pads[number - 1] = name
        else:
            unplaced.append(name)
    free = (i for i, occupant in enumerate(pads) if occupant is None)
    for name in unplaced:
        pads[next(free)] = name
    return pads, ordered[32:]


def check_card(root, bundle):
    """Compare a backup's module directory with a freshly built, trusted bundle."""
    folders = [p for p in root.iterdir() if p.name.lower() == "modules" and p.is_dir()]
    if len(folders) != 1:
        raise ValueError("Expected one modules directory at the card backup root")
    files = {}
    by_pad = {}
    issues = []
    eligible = []
    known_names = True
    for path in sorted(folders[0].iterdir()):
        name = path.name.lower()
        if path.suffix.lower() != ".mod" or path.name.startswith(".") or not path.is_file():
            continue
        info = path.stat()
        if getattr(info, "st_file_attributes", 0) & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM):
            continue
        files.setdefault(name, []).append(path)
        if 26 <= info.st_size <= 15360:
            eligible.append(path.name)
            by_pad.setdefault(name[:2], []).append(path.name)
            if not re.fullmatch(r"[A-Za-z0-9!#$%&'()@^_`{}~-]{1,8}", path.stem):
                issues.append(f"Check FAT short-name alias for {path.name}")
                known_names = False
    if len({name.upper() for name in eligible}) != len(eligible):
        issues.append("Some module names are identical on FAT")
        known_names = False
    if len(eligible) > 32:
        issues.append(f"{len(eligible)} eligible files exceed the 32-pad picker")

    rows = []
    matched = 0
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        for name in sorted((*STOCK, BUDDY_NAME)):
            expected = archive.read(f"modules/{name}")
            candidates = files.get(name, [])
            if not candidates:
                status = "missing"
            elif len(candidates) > 1:
                status = "ambiguous filename"
            elif candidates[0].stat().st_size != len(expected) or candidates[0].read_bytes() != expected:
                status = "contents differ"
            else:
                status = "matches"
                matched += 1
            rows.append(f"Pad {name[:2]}  {name:<13} {status}")
            others = [other for other in by_pad.get(name[:2], []) if other.lower() != name]
            if others:
                issues.append(f"Pad {name[:2]} also requested by {', '.join(others)}")
    report = [*rows, *issues, f"{matched}/{len(rows)} bundled files match"]
    if known_names:
        pads, omitted = picker_layout(eligible)
        report.append("Expected picker (top row first)")
        for start in range(0, 32, 8):
            cells = [Path(name).stem if name else "-" for name in pads[start:start+8]]
            report.append(f"{start+1:02}-{start+8:02}  " + "  ".join(f"{s:<8}" for s in cells).rstrip())
        if omitted:
            report.append(f"Outside the picker: {', '.join(omitted)}")
    else:
        report.append("Picker layout unavailable: the backup does not establish unique FAT short names.")
    return matched == len(rows) and not issues, report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arrhythmia", type=Path, required=True,
                        help="Local Arrhythmia Git checkout with the pinned commit available")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path, help="New local ZIP path; will not overwrite")
    action.add_argument("--check-card", type=Path, help="Read-only comparison of a card backup root")
    args = parser.parse_args(argv)
    try:
        revision = read_git(ROOT, "rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()
        data = build_bundle(
            lambda path: read_git(args.arrhythmia, "show", f"{ARRHYTHMIA_REV}:{path}"),
            lambda path: read_git(ROOT, "show", f"{revision}:{path}"),
            revision,
        )
        if args.check_card is not None:
            ok, report = check_card(args.check_card, data)
            print("\n".join(report))
            return 0 if ok else 1
        with args.output.open("xb") as stream:
            stream.write(data)
    except subprocess.CalledProcessError as error:
        parser.exit(1, f"Could not read the required Git objects: {error.stderr.decode(errors='replace').strip()}\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"Module bundle: {error}\n")
    print(f"Wrote {args.output} ({len(STOCK) + 1} modules)")


if __name__ == "__main__":
    raise SystemExit(main())
