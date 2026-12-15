"""Desktop half of tests/multilock-reopen.mjs: the bridge's engine slots through tools/project_store.py.

stdin: {"rhythm": {...}, "engines": [...], "corrupt": [[label, engines], ...]}
stdout: {"loaded": engines after save and load, "refused": [[label, save error, load error], ...]}

Each corrupt case must be refused whole on save (nothing published, the good revision
still loads) and, written straight into a checksummed revision, refused on load.
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import project_store  # noqa: E402
from project_store import ProjectError, load, save  # noqa: E402


def main():
    request = json.load(sys.stdin)
    rhythm, engines = request["rhythm"], request["engines"]
    song = {"name": "Eight-bar multi-lock", "engines": engines}
    out = {"refused": []}
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp) / "song"
        first = save(folder, song, rhythm)
        loaded, revision, recovered = load(folder, rhythm)
        assert (revision, recovered) == (first, False), (revision, recovered)
        out["loaded"] = loaded["engines"]
        manifests = sorted(p.name for p in folder.iterdir())
        for label, bad in request["corrupt"]:
            save_error = load_error = None
            try:
                save(folder, {"name": song["name"], "engines": bad}, rhythm)
            except ProjectError as e:
                save_error = str(e)
            # Refused whole: no new revision, and the good one still loads unchanged.
            assert sorted(p.name for p in folder.iterdir()) == manifests, label
            again, revision, _ = load(folder, rhythm)
            assert again["engines"] == engines and revision == first, label
            # The same damage inside an older, correctly checksummed archive.
            damaged = Path(temp) / ("damaged-" + str(len(out["refused"])))
            save(damaged, song, rhythm)
            path = damaged / "song-0.json"
            record = json.loads(path.read_bytes())["record"]
            record["song"]["engines"] = bad
            path.write_bytes(project_store.encode(
                dict(record=record, sha256=project_store.digest(project_store.encode(record)))))
            try:
                load(damaged, rhythm)
            except ProjectError as e:
                load_error = str(e)
            out["refused"].append([label, save_error, load_error])
    json.dump(out, sys.stdout)


if __name__ == "__main__":
    main()
