"""Rebuild rhythm-companion/grid.c with the pinned Arrhythmia SDK and LLVM 21,
and check that the result is byte-for-byte the committed 02cbgrid.mod.

    python tools/check_grid_build.py build/product4-sdk

The SDK must be a checkout of SDK_COMMIT (see README.md). CI runs this in the
"Buddy Grid module rebuild" job; it writes nothing in the repository.
"""
import hashlib
import os
import struct
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "rhythm-companion/grid.c"
IMAGE = ROOT / "rhythm-companion/02cbgrid.mod"
SDK_COMMIT = "9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30"
TOOLS = ("clang", "llvm-readelf", "llvm-objcopy")
# A pattern-write module keeps its request block below 0x3E00 (the SDK's PW_TOP);
# the builder refuses a bigger one. Report what is left so a growing module is seen early.
PW_TOP = 0x3E00
CAP_MAGIC = 0x31585243  # 'CRX1'


def block_room(image):
    """Bytes left between the end of the capability trailer's request block and PW_TOP."""
    magic, w1, w2, _ = struct.unpack_from("<4I", image, len(image) - 16)
    if magic != CAP_MAGIC:
        return None
    block, length = w2 & 0xFFFF, w2 >> 16
    return PW_TOP - (block + length)


def main(argv):
    if len(argv) != 2:
        print(__doc__.strip())
        return 2
    sdk = Path(argv[1]).resolve()
    builder = sdk / "tools/build_module.py"
    if not builder.is_file():
        print(f"No SDK builder at {builder}")
        return 2
    head = subprocess.run(["git", "-C", str(sdk), "rev-parse", "HEAD"], capture_output=True, text=True)
    if head.returncode or head.stdout.strip() != SDK_COMMIT:
        print(f"The SDK at {sdk} is not the pinned {SDK_COMMIT}: {head.stdout.strip() or head.stderr.strip()}")
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        # build_module.py runs plain "clang": put LLVM 21 first.
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        for tool in TOOLS:
            found = shutil.which(f"{tool}-21")
            if not found:
                print(f"{tool}-21 is missing: install LLVM 21 (README.md, Rhythm module development)")
                return 2
            for name in {tool, f"{tool}-21"}:
                (bin_dir / name).symlink_to(found)
        env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                   C_INCLUDE_PATH=str(sdk / "modules"))
        out = Path(tmp) / "02cbgrid.mod"
        subprocess.run([sys.executable, "-I", str(builder), str(SOURCE), str(out)], env=env, check=True)
        built, committed = out.read_bytes(), IMAGE.read_bytes()
    digest = lambda data: hashlib.sha256(data).hexdigest()
    if built != committed:
        print(f"02cbgrid.mod is stale: grid.c builds {len(built)} bytes, sha256 {digest(built)}; "
              f"committed {len(committed)} bytes, sha256 {digest(committed)}. "
              "Rebuild it from grid.c as README.md shows and update tools/native_grid.py's IMAGE_SHA256.")
        return 1
    print(f"02cbgrid.mod matches grid.c: {len(built)} bytes, sha256 {digest(built)}")
    room = block_room(built)
    if room is None:
        print("02cbgrid.mod has no pattern-write capability trailer")
        return 1
    print(f"Pattern-write room left: {room} bytes below 0x{PW_TOP:x}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
