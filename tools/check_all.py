"""Run every CircuitBuddy test with one command.

    python tools/check_all.py            # everything
    python tools/check_all.py --quick    # skip the native simulator build and its suites
    python tools/check_all.py --shard 2/4   # one of 4 parts, as CI runs them side by side
    python tools/check_all.py --shard 2/12 --workers 3   # parts 2, 14 and 26 of 36

On Linux (or inside WSL) it runs everything locally. On Windows the Node suites run
locally, and the C and Python suites, which need a C compiler and the Linux host
simulator, run in WSL on a copy of the sources (build output and the 357 MB build/
folder are not copied). Exit code 0 only if every suite passed.

--shard K/N runs part K of N: every part builds the host simulator, and the Python suites are
split by their last measured run time (tools/check_times.json, refreshed from a CI run with
tools/update_check_times.py; a suite not listed counts as 60 s in tests/linked, 1 s elsewhere),
so the parts take about as long as each other. A suite longer than PIECE_SECONDS runs as pieces
in different parts: piece k of M is every M-th of its test ids, sorted, so the pieces together
are the whole suite. Part 1 also runs the docs link check, the Node suites and the C tests. All
N parts together run exactly what a plain run does.

    python tools/check_all.py --piece tests/linked/test_x.py 2/5   # one piece of one suite
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUICK = "--quick" in sys.argv
SHARD, SHARDS = 1, 1
if "--shard" in sys.argv:
    SHARD, SHARDS = (int(x) for x in sys.argv[sys.argv.index("--shard") + 1].split("/"))
    assert 1 <= SHARD <= SHARDS, "--shard K/N needs 1 <= K <= N"
PIECE_SECONDS = 150
AUDIO_BUDGET = "tests/firmware/test_audio_budget.py"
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
if [ "${CB_FIRST_PART:-1}" = 1 ]; then
cc_test "C waveform" sh -c 'cc -std=c11 -Wall -Wextra -Werror src/waveform.c tests/firmware/waveform_test.c -o ./cb_wt && ./cb_wt'
cc_test "C logical decoder (sanitizers)" sh -c 'cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined -I ios/CircuitBuddyDisplay ios/CircuitBuddyDisplay/LogicalState.c tests/firmware/logical_state_test.c -o ./cb_lt && ./cb_lt'
# The drum queue's thread test runs inside tests/test_drum_engine.py, with drum-engine.c.
cc_test "C chord engine (sanitizers)" sh -c 'cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined tests/firmware/chord_test.c -lm -o ./cb_ch && ./cb_ch'
cc_test "C FM engine (sanitizers)" sh -c 'cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined tests/firmware/fm_test.c -lm -o ./cb_fm && ./cb_fm'
cc_test "C output boost and soft clip (sanitizers)" sh -c 'cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined tests/firmware/mixer_levels_test.c -lm -o ./cb_ml && ./cb_ml'
cc_test "Python project store" env PYTHONPATH=tests:tests/bench:tests/browser:tests/firmware:tests/rhythm:tests/store python3 -B -m unittest discover -s tests/store -p 'test_project_store.py'
fi
if [ "${QUICK:-0}" = 1 ]; then exit $fail; fi
step "host simulator build"
if python3 platform/fm1-base/tools/build.py firmware --host >./cb_build.log 2>&1; then echo PASS; else echo FAIL; tail -20 ./cb_build.log; exit 1; fi
for t in ${CB_TESTS:-$(find tests -name 'test_*.py' | sort)}; do
  case "$t" in *test_project_store.py|*test_project_store.py::*|none) continue;; esac
  if { [ "$t" = tests/rhythm/test_rhythm_grid_native.py ] || [ "$t" = tests/store/test_rhythm_grid.py ]; } && ! python3 -c 'import unicorn' 2>/dev/null; then
    step "$t"; echo "SKIP (needs: pip install unicorn)"; continue
  fi
  case "$t" in
    *::*) cc_test "$t" env PYTHONPATH=tests:tests/bench:tests/browser:tests/firmware:tests/rhythm:tests/store python3 -B tools/check_all.py --piece "${t%%::*}" "${t##*::}";;
    *) cc_test "$t" env PYTHONPATH=tests:tests/bench:tests/browser:tests/firmware:tests/rhythm:tests/store python3 -B -m unittest discover -s "$(dirname "$t")" -p "$(basename "$t")";;
  esac
done
exit $fail
"""

SOURCES = ["firmware", "platform/fm1-base", "platform/patches", "src", "tests", "tools", "ios", "web", "rhythm-companion", "design", "downloads"]


def shard_tests(shard=None, shards=None):
    """The Python suites of part `shard` of `shards` (default: --shard), longest first onto the
    least loaded part, by tools/check_times.json; None for a plain run."""
    shard, shards = shard or SHARD, shards or SHARDS
    if shards == 1:
        return None
    seconds = json.loads((ROOT / "tools/check_times.json").read_text())
    items = {}
    for path in sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").rglob("test_*.py")):
        took = seconds.get(path, 60 if path.startswith("tests/linked/") else 1)
        pieces = 1 if path == AUDIO_BUDGET else -(-int(took) // PIECE_SECONDS)
        if pieces < 2:
            items[path] = took
        else:
            for k in range(1, pieces + 1):
                items[f"{path}::{k}/{pieces}"] = took / pieces + 20   # each piece builds its own host
    parts = [[] for _ in range(shards)]
    load = [0.0] * shards
    load[0] = 75.0   # part 1 also runs docs links, Node and C (about 75 s on the hosted runner)
    for item in sorted(items, key=lambda t: (-items[t], t)):
        i = load.index(min(load))
        parts[i].append(item)
        load[i] += items[item]
    return sorted(parts[shard - 1])


def run_workers(shard, shards, count):
    """Run disjoint shards concurrently, each with its own build and scratch files."""
    from concurrent.futures import ThreadPoolExecutor
    from tempfile import TemporaryDirectory

    def worker(root, part):
        label = f"{part}/{count * shards}"
        cmd = [sys.executable, "-u", "tools/check_all.py", "--shard", label, "--worker"]
        with subprocess.Popen(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, errors="replace") as proc:
            for line in proc.stdout:
                print(f"[{label}] {line}", end="", flush=True)
        return proc.returncode

    with TemporaryDirectory() as folder:
        roots = [ROOT]
        for i in range(1, count):
            roots.append(shutil.copytree(ROOT, Path(folder) / str(i), symlinks=True,
                                         ignore=shutil.ignore_patterns(".git", "__pycache__", ".venv", "build")))
        parts = [shard + i * shards for i in range(count)]
        benchmark = any(AUDIO_BUDGET in (shard_tests(part, count * shards) or []) for part in parts)
        with ThreadPoolExecutor(max_workers=count) as pool:
            results = list(pool.map(worker, roots, parts))
        # The audio cost model measures host cycles. Run its assigned suite once
        # after every worker has exited so sibling simulators cannot skew it.
        if benchmark:
            print(f"\n=== {AUDIO_BUDGET}", flush=True)
            results.append(subprocess.run(
                [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests/firmware",
                 "-p", Path(AUDIO_BUDGET).name], cwd=ROOT).returncode)
        return int(any(results))


def piece_ids(path, k, m):
    """The test ids of piece k of m of the suite at `path` (every m-th id, sorted)."""
    import unittest
    path = ROOT / path
    suite = unittest.defaultTestLoader.discover(str(path.parent), pattern=path.name, top_level_dir=str(path.parent))

    def flat(s):
        for t in s:
            yield from (flat(t) if isinstance(t, unittest.TestSuite) else [t])
    tests = sorted(flat(suite), key=lambda t: t.id())
    return tests[k - 1::m]


def run_piece(path, piece):
    import unittest
    k, m = (int(x) for x in piece.split("/"))
    # As under `python -m unittest` from the repo root: the root, not tools/, leads the import path
    # (suites import tools.rhythm_card and the like).
    sys.path[0] = str(ROOT)
    tests = piece_ids(path, k, m)
    print(f"piece {k} of {m} of {path}: {len(tests)} tests", flush=True)
    result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(tests))
    return 0 if result.wasSuccessful() else 1


def linux_suites():
    tests = shard_tests()
    if "--worker" in sys.argv and tests and AUDIO_BUDGET in tests:
        tests.remove(AUDIO_BUDGET)
    env = dict(os.environ, QUICK="1" if QUICK else "0", CB_FIRST_PART="1" if SHARD == 1 else "0")
    if tests is not None:
        env["CB_TESTS"] = " ".join(tests) or "none"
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
    part = " ".join(f"{k}={sh_quote(env[k])}" for k in ("QUICK", "CB_FIRST_PART", "CB_TESTS") if k in env)
    script = ("D=$(mktemp -d /tmp/cb_check_XXXXXX) && trap 'rm -rf $D' EXIT && cd $D && tar xf - && "
              f"{part} bash -c {sh_quote(LINUX_SCRIPT)}")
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
    if "--workers" in sys.argv:
        count = int(sys.argv[sys.argv.index("--workers") + 1])
        if count < 1 or "--shard" not in sys.argv or QUICK or "--piece" in sys.argv:
            sys.exit("--workers needs a positive count and a full --shard K/N run")
        sys.exit(run_workers(SHARD, SHARDS, count))
    if "--piece" in sys.argv:
        at = sys.argv.index("--piece")
        sys.exit(run_piece(sys.argv[at + 1], sys.argv[at + 2]))
    if SHARD == 1:
        docs_links()
        node_suites()
    linux_suites()
    print("\n=== summary")
    for name, ok in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    sys.exit(0 if all(ok for _, ok in results) else 1)
