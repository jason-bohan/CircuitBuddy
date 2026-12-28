"""Stock 7474 A/B proof for the Rhythm-side dock log (#1274) on disposable Renode cards.

Each trial boots a fresh guest from its own copy of a synthetic card, loads one module
through the Arrhythmia picker, presses Play and Stop on the emulated panel, and (Buddy
Grid only) makes a level edit and presses the panel SAVE key three times. The same steps
run with the module images from before the ring (Git BASELINE) and with the checked-in
ones. The proof: identical native state, identical module MIDI and an identical saved
project file, plus a ring that reads back over SysEx 7D and survives a switch to Blunt.

Never uses owner media, never flashes. Card images and the 7474 stage stay outside Git.

    python3 tools/emulation_dashboard/dock_log_guest.py --stage <midi-verified-4> \\
        --renode <renode> --out dock-log-7474.json
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools/rhythm-renode"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import rhythm_dock_log as dock  # noqa: E402
from go_cr_renode import SDK, Rehearsal  # noqa: E402
from grid_applied_selector_guest import observer  # noqa: E402
from native_retention_probe import APP_HASH, NOR_HASH, build_card, native_project  # noqa: E402
from native_save_trace import capture, file_hash  # noqa: E402
from rhythm_panel_transport import make_guest  # noqa: E402
from stock_same_slot_reload import tick  # noqa: E402

BASELINE = "d98bb13"            # main before #1274
GRID, BLUNT = "rhythm-companion/02cbgrid.mod", "rhythm-companion/blunt/08blunt.mod"
SAVE_KEY = (21, 2)              # docs/RHYTHM_RENODE.md, verified panel SAVE (logical 25)
PROJECT = "/Rhythm/01_CB Probe/Sessions/00_Probe.ncs"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def seed_card(folder, modules):
    seed = build_card(folder / "seed.img")
    for target, data in [(PROJECT, native_project("Probe", slots=(0,)))] + modules:
        local = folder / Path(target).name
        local.write_bytes(data)
        subprocess.run(["mcopy", "-o", "-i", str(seed), str(local), "::" + target], check=True)
    return seed


def project_bytes(image, folder):
    local = folder / "saved.ncs"
    subprocess.run(["mcopy", "-o", "-i", str(image), "::" + PROJECT, str(local)], check=True)
    return local.read_bytes()


def trial(stage, renode, folder, name, modules, save=False):
    """modules: [(picker pad, image)] loaded in order. Returns the observations."""
    work = folder / name
    work.mkdir()
    seed = seed_card(work, [(f"/Modules/{pad + 1:02d}_M{pad}.mod", data) for pad, data in modules])
    seed_hash = file_hash(seed)
    after = work / "after.img" if save else None
    out = {"name": name, "modules": [{"pad": p, "sha256": sha(d)} for p, d in modules], "steps": []}
    with make_guest(stage_dir=stage, renode_bin=str(renode), server_script=observer(work), itcm=True,
                    startup_timeout=360, sd_image=seed, sd_output=after) as g:
        tick(g, 4000)
        r = Rehearsal(g, None)

        def wait(ms):
            for at in range(0, ms, 250):
                r.tick(min(250, ms - at))

        def state():
            s = g.request({"cmd": "save_fixture_state"})
            return {k: s.get(k) for k in ("ok", "selector_slot", "running", "step6", "level", "phase")}

        def heard(mark):
            return [m for _, m in r.heard[mark:] if m[:1] not in ([0xF8], [0xFE])]

        for pad, _ in modules:
            r.send(SDK + [0, 0xF7], 250)
            wait(500)
            r.send(SDK + [6, 0, 0xF7], 250)
            wait(250)
            r.send(SDK + [6, 1, pad, 0xF7], 250)
            wait(4000)
            status = r.status7f()
            assert status and status["mod_check"] == 1, status
            step = {"pad": pad, "loaded": state(), "status": status}
            mark = len(r.heard)
            g.request({"cmd": "panel_play"})
            wait(1500)
            step["playing"] = state()
            g.request({"cmd": "panel_play"})
            wait(1500)
            step["stopped"] = state()
            step["module_midi"] = heard(mark)
            out["steps"].append(step)
        reader = dock.Reader(lambda q: [r.ask(list(q), 0x7D)])
        blob = reader.image()
        out["ring_valid"] = dock.header(blob)["valid"]
        out["ring_events"] = dock.decode(blob)[0] if out["ring_valid"] else []
        if save:
            r.send([0xB0, 0x1D, 0x53], 250)          # Track 1 level 83: the edit SAVE must keep
            wait(500)
            mark = len(r.heard)
            out["save_trace"] = [capture(g, verified_save_key=SAVE_KEY, confirm=True, observe_ms=2000),
                                 capture(g, verified_save_key=SAVE_KEY, observe_ms=4000)]
            out["save_midi"] = heard(mark)
            out["after_save"] = state()
            # Reading the ring after SAVE: the module has handed over, the ring is unchanged RAM.
            out["ring_after_save"] = dock.decode(reader.image())[0]
        r.send(SDK + [0, 0xF7], 250)
    assert file_hash(seed) == seed_hash          # the seed itself is never written
    if save:
        data = project_bytes(after, work)
        out["saved_project"] = {"sha256": sha(data), "level": data[0x28D30], "step6": data[0x30E]}
    for t in out.get("save_trace", []):
        for phase in t["phases"]:
            phase["usb"] = len(phase["usb"])     # counts only: keep the report small
    return out


def comparable(t):
    keep = {k: t[k] for k in ("steps", "after_save", "saved_project", "save_midi") if k in t}
    for s in keep["steps"]:
        s.pop("status", None)
    return json.loads(json.dumps(keep))


def run(stage, renode, output):
    assert file_hash(stage / "rhythm.bin") == APP_HASH
    assert file_hash(stage / "nor.bin") == NOR_HASH
    if output.exists():
        raise FileExistsError(output)
    old = {p: subprocess.check_output(["git", "-C", str(ROOT), "show", f"{BASELINE}:{p}"]) for p in (GRID, BLUNT)}
    new = {p: (ROOT / p).read_bytes() for p in (GRID, BLUNT)}
    report = {"scope": __doc__, "firmware_sha256": APP_HASH, "nor_sha256": NOR_HASH, "baseline": BASELINE,
              "images": {p: {"old": sha(old[p]), "new": sha(new[p])} for p in new}, "trials": {}}
    with tempfile.TemporaryDirectory(prefix="cb-dock-log-") as tmp:
        folder = Path(tmp)
        for label, images in (("old", old), ("new", new)):
            report["trials"][f"grid-save-{label}"] = trial(stage, renode, folder, f"grid-save-{label}",
                                                           [(1, images[GRID])], save=True)
            report["trials"][f"blunt-{label}"] = trial(stage, renode, folder, f"blunt-{label}", [(7, images[BLUNT])])
            print(label, "done", flush=True)
        report["trials"]["switch-new"] = trial(stage, renode, folder, "switch-new", [(1, new[GRID]), (7, new[BLUNT])])
    t = report["trials"]
    checks = {
        "grid_same_state_midi_and_saved_file": comparable(t["grid-save-old"]) == comparable(t["grid-save-new"]),
        "blunt_same_state_and_midi": comparable(t["blunt-old"]) == comparable(t["blunt-new"]),
        "old_images_leave_no_ring": not t["grid-save-old"]["ring_valid"] and not t["blunt-old"]["ring_valid"],
        "grid_ring": [e["event"] for e in t["grid-save-new"]["ring_events"]][:6],
        "switch_ring": [(e["event"], e.get("name"), e.get("running")) for e in t["switch-new"]["ring_events"]],
        "save_kept_edit": t["grid-save-new"]["saved_project"]["level"] == 83,
    }
    report["checks"] = checks
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(checks, indent=2))
    if not (checks["grid_same_state_midi_and_saved_file"] and checks["blunt_same_state_and_midi"]
            and checks["old_images_leave_no_ring"]):
        sys.exit("A/B difference: see the report")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--renode", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not shutil.which("mcopy"):
        sys.exit("needs mtools (mcopy)")
    run(args.stage.resolve(), args.renode.resolve(), args.out)
