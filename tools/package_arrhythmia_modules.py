"""Build the CircuitBuddy + Arrhythmia module ZIP offline; no hardware or card access."""
import argparse
import hashlib
import io
import json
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arrhythmia", type=Path, required=True,
                        help="Local Arrhythmia Git checkout with the pinned commit available")
    parser.add_argument("--output", type=Path, required=True, help="New local ZIP path; will not overwrite")
    args = parser.parse_args(argv)
    try:
        revision = read_git(ROOT, "rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()
        data = build_bundle(
            lambda path: read_git(args.arrhythmia, "show", f"{ARRHYTHMIA_REV}:{path}"),
            lambda path: read_git(ROOT, "show", f"{revision}:{path}"),
            revision,
        )
        with args.output.open("xb") as stream:
            stream.write(data)
    except subprocess.CalledProcessError as error:
        parser.exit(1, f"Could not read the required Git objects: {error.stderr.decode(errors='replace').strip()}\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"Could not build module ZIP: {error}\n")
    print(f"Wrote {args.output} ({len(STOCK) + 1} modules)")


if __name__ == "__main__":
    main()
