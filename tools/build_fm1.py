# SPDX-License-Identifier: MPL-2.0
"""Build the FM-1 firmware with this repository's patches to fm1-base.

    python tools/build_fm1.py firmware            the package for the device
    python tools/build_fm1.py firmware --host     any other tools/build.py option works too

platform/fm1-base and its bsp are other people's repositories, so a fix to them cannot be
committed here. Each platform/patches/*.patch is applied to a fresh copy of fm1-base, which
then builds the app; the submodule itself is never changed. A patch that no longer applies
stops the build. The toolchain is found as fm1-base finds it: JIELI_TOOLCHAIN and AC79_SDK,
or what platform/fm1-base/tools/setup_toolchain.sh fetched into its .toolchain folder.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "platform/fm1-base"
PATCHES = ROOT / "platform/patches"
SKIP = shutil.ignore_patterns(".git", ".toolchain", ".venv", "build", "__pycache__")


def patched_base(dest):
    """A copy of fm1-base at dest with every patch applied. Raises SystemExit if one does not apply."""
    dest = Path(dest).resolve()
    if not (BASE / "bsp/chip/usb_host.c").is_file():
        raise SystemExit("platform/fm1-base is empty: run git submodule update --init --recursive")
    patches = sorted(PATCHES.glob("*.patch"))
    if not patches:
        raise SystemExit(f"no patches in {PATCHES}")
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(BASE, dest, ignore=SKIP, symlinks=True)
    # A Windows checkout may have CRLF sources, which neither the patches nor sh accept.
    for path in [*dest.rglob("*.sh"), dest / "host/plat_host.c",
                 *(dest / "bsp").rglob("*.c"), *(dest / "bsp").rglob("*.h")]:
        data = path.read_bytes()
        if b"\r\n" in data:
            path.write_bytes(data.replace(b"\r\n", b"\n"))
    # Inside a repository git apply silently skips paths it does not track: hide ours from it.
    env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(dest.parent)}
    for patch in patches:
        text = patch.read_bytes().replace(b"\r\n", b"\n")
        result = subprocess.run(["git", "apply", "-"], cwd=dest, env=env, input=text, capture_output=True)
        if result.returncode:
            raise SystemExit(f"{patch.name} does not apply to platform/fm1-base; update or remove it:\n"
                             + result.stderr.decode(errors="replace"))
    return dest


def main(args):
    base = patched_base(ROOT / "build/fm1-base-patched")
    env = dict(os.environ)
    for key, folder in (("JIELI_TOOLCHAIN", "jieli/toolchain"), ("AC79_SDK", "ac79-sdk")):
        fetched = BASE / ".toolchain" / folder
        if key not in env and fetched.exists():
            env[key] = str(fetched)
    return subprocess.run([sys.executable, str(base / "tools/build.py"), *args], cwd=ROOT, env=env).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["firmware"]))
