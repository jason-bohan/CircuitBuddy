"""Run every CircuitBuddy test with one command.

    python tools/check_all.py            # everything
    python tools/check_all.py --quick    # skip the native simulator build and its suites

On Linux (or inside WSL) it runs everything locally. On Windows the Node suites run
locally, and the C and Python suites, which need a C compiler and the Linux host
simulator, run in WSL on a copy of the sources (build output and the 357 MB build/
folder are not copied). Exit code 0 only if every suite passed.
"""
import io
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUICK = "--quick" in sys.argv
results = []


def run(name, cmd, **kw):
    print(f"\n=== {name}", flush=True)
    proc = subprocess.run(cmd, cwd=kw.pop("cwd", ROOT), **kw)
    results.append((name, proc.returncode == 0))
    return proc.returncode == 0


def node_suites():
    node = shutil.which("node")
    if not node:
        results.append(("node (not installed)", False))
        return
    # CI runs Node 26 (.github/workflows/check.yml). Older Node ignores mock.module(..., {exports}),
    # so mocked bridge suites fail for the wrong reason: refuse instead of reporting false failures.
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()
    if int(version.lstrip("v").split(".")[0] or 0) < 26:
        print(f"\n=== node {version}: Node 26 or later is required, as in CI", flush=True)
        results.append((f"node {version} (need 26 or later, as CI)", False))
        return
    for test in sorted((ROOT / "tests").rglob("*.mjs")):
        if test.name.endswith("-harness.mjs"):
            continue  # driven by a Python test (tests/linked), not a suite of its own
        run(f"node {test.name}", [node, "--experimental-test-module-mocks", "--no-warnings", str(test)])


# Everything below runs on Linux: C decoder and drum tests, the host simulator build and every Python suite.
LINUX_SCRIPT = r"""
set -u
fail=0
step(){ echo; echo "=== $1"; }
cc_test(){ step "$1"; shift; if "$@"; then echo PASS; else echo FAIL; fail=1; fi; }
cc_test "C waveform" sh -c 'cc -std=c11 -Wall -Wextra -Werror src/waveform.c tests/firmware/waveform_test.c -o ./cb_wt && ./cb_wt'
cc_test "C logical decoder (sanitizers)" sh -c 'cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined -I ios/CircuitBuddyDisplay ios/CircuitBuddyDisplay/LogicalState.c tests/firmware/logical_state_test.c -o ./cb_lt && ./cb_lt'
# The drum queue's thread test runs inside tests/test_drum_engine.py, with drum-engine.c.
cc_test "C chord engine (sanitizers)" sh -c 'cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined tests/firmware/chord_test.c -lm -o ./cb_ch && ./cb_ch'
cc_test "C FM engine (sanitizers)" sh -c 'cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined tests/firmware/fm_test.c -lm -o ./cb_fm && ./cb_fm'
cc_test "C output boost and soft clip (sanitizers)" sh -c 'cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined tests/firmware/mixer_levels_test.c -lm -o ./cb_ml && ./cb_ml'
cc_test "Python project store" env PYTHONPATH=tests:tests/bench:tests/browser:tests/firmware:tests/rhythm:tests/store python3 -B -m unittest discover -s tests/store -p 'test_project_store.py'
if [ "${QUICK:-0}" = 1 ]; then exit $fail; fi
step "host simulator build"
if python3 platform/fm1-base/tools/build.py firmware --host >./cb_build.log 2>&1; then echo PASS; else echo FAIL; tail -20 ./cb_build.log; exit 1; fi
for t in $(find tests -name 'test_*.py' | sort); do
  case "$t" in *test_project_store.py) continue;; esac
  if { [ "$t" = tests/rhythm/test_rhythm_grid_native.py ] || [ "$t" = tests/store/test_rhythm_grid.py ]; } && ! python3 -c 'import unicorn' 2>/dev/null; then
    step "$t"; echo "SKIP (needs: pip install unicorn)"; continue
  fi
  cc_test "$t" env PYTHONPATH=tests:tests/bench:tests/browser:tests/firmware:tests/rhythm:tests/store python3 -B -m unittest discover -s "$(dirname "$t")" -p "$(basename "$t")"
done
exit $fail
"""

SOURCES = ["firmware", "platform/fm1-base", "platform/patches", "src", "tests", "tools", "ios", "web", "rhythm-companion", "design", "downloads"]


def linux_suites():
    env = dict(os.environ, QUICK="1" if QUICK else "0")
    if os.name != "nt":
        run("C and Python suites", ["bash", "-c", LINUX_SCRIPT], env=env)
        return
    if not shutil.which("wsl.exe"):
        results.append(("C and Python suites (need WSL or Linux)", False))
        return
    pack = io.BytesIO()
    skip = {"build", "__pycache__", ".pytest_cache", ".git"}
    with tarfile.open(fileobj=pack, mode="w") as tar:
        tar.add(ROOT / "LICENSE", arcname="LICENSE")
        for top in SOURCES:
            for path in (ROOT / top).rglob("*"):
                rel = path.relative_to(ROOT)
                if path.is_file() and not skip.intersection(rel.parts):
                    tar.add(path, arcname=rel.as_posix())
    script = ("D=$(mktemp -d /tmp/cb_check_XXXXXX) && trap 'rm -rf $D' EXIT && cd $D && tar xf - && "
              f"QUICK={'1' if QUICK else '0'} bash -c {sh_quote(LINUX_SCRIPT)}")
    print("\n=== copying sources into WSL", flush=True)
    proc = subprocess.run(["wsl.exe", "-e", "bash", "-c", script], input=pack.getvalue())
    results.append(("C and Python suites (WSL)", proc.returncode == 0))


def sh_quote(s):
    return "'" + s.replace("'", "'\"'\"'") + "'"


def docs_links():
    # Every relative link and #anchor in docs/*.md must resolve (tools/check_docs_links.py).
    # README is left out: it links into the platform/fm1-base submodule, which the checker cannot see.
    run("docs links", [sys.executable, str(ROOT / "tools" / "check_docs_links.py"), "--docs"])


if __name__ == "__main__":
    docs_links()
    node_suites()
    linux_suites()
    print("\n=== summary")
    for name, ok in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    sys.exit(0 if all(ok for _, ok in results) else 1)
