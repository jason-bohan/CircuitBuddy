"""Actual stock 7474 USB applied-project beacon A/B control using a disposable card.

Never uses owner media, writes native SAVE, or flashes a device. The old module
is pinned by Git blob and SHA-256; the candidate is the checked-in module.
The selected slot is corroborated by distinct native step/level values.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rhythm-renode"))
from go_cr_renode import SDK, Rehearsal
from managed_receipt_guest import prepare_passive_observer
from native_retention_probe import APP_HASH, NOR_HASH, build_card, native_project, sha
from native_save_trace import file_hash
from rhythm_panel_transport import make_guest
from stock_same_slot_reload import tick

ROOT = Path(__file__).resolve().parents[2]
OLD_BLOB = "e63429604fa05ce94176c2f5e57ddcaba3457711"
OLD_SHA = "98e33cc4fdc95ee8054a34f5e15133afa6de726c55088f0262d284d4df5fd4cf"


def observer(folder):
    server = prepare_passive_observer(folder)
    fixture = folder / "native_save_fixture.py"
    text = fixture.read_text()
    needle = 'return {"observer_flags": flags,'
    assert text.count(needle) == 1
    fixture.write_text(text.replace(
        needle, 'return {"tm_tag": word(0x2004f440), "tm_ctrl": word(0x2004f444), '
        '"tm_gen": word(0x2004f44c), "controller": p, "observer_flags": flags,',
    ))
    return server


def run(stage, renode, output, old_path=None):
    assert file_hash(stage / "rhythm.bin") == APP_HASH
    assert file_hash(stage / "nor.bin") == NOR_HASH
    if output.exists():
        raise FileExistsError(output)
    old = old_path.read_bytes() if old_path else subprocess.check_output(
        ["git", "-C", str(ROOT), "cat-file", "blob", OLD_BLOB],
    )
    assert sha(old) == OLD_SHA
    new = (ROOT / "rhythm-companion/02cbgrid.mod").read_bytes()
    assert old[:32] != new[:32]
    report = {
        "scope": __doc__, "firmware_sha256": APP_HASH, "nor_sha256": NOR_HASH,
        "images": {"old": sha(old), "new": sha(new)}, "trials": [],
        "program_change_tx_note": "No outgoing PC observed in beacon windows; setting itself not changed.",
    }
    with tempfile.TemporaryDirectory(prefix="cb-grid-selector-") as tmp:
        folder = Path(tmp)
        seed = build_card(folder / "seed.img")

        def copy(data, target, replace=False):
            local = folder / Path(target).name
            local.write_bytes(data)
            subprocess.run(["mcopy", *(["-o"] if replace else []), "-i", str(seed),
                            str(local), "::" + target], check=True)

        raw = bytearray(native_project("Probe", slots=(0,)))
        raw[0x30E], raw[0x28D30] = 1, 83
        copy(raw, "/Rhythm/01_CB Probe/Sessions/00_Probe.ncs", True)
        copy(native_project("Control", slots=(0,)), "/Rhythm/01_CB Probe/Sessions/01_Control.ncs")
        copy(old, "/Modules/02_Old.mod")
        copy(new, "/Modules/06_New.mod")
        report["seed_sha256"] = file_hash(seed)
        with make_guest(stage_dir=stage, renode_bin=str(renode), server_script=observer(folder),
                        itcm=True, startup_timeout=360, sd_image=seed) as g:
            tick(g, 4000)
            report["boot"] = g.request({"cmd": "save_fixture_state"})
            print("boot", report["boot"], flush=True)
            r = Rehearsal(g, None)

            def wait(ms):
                for at in range(0, ms, 250):
                    r.tick(min(250, ms - at))

            for slot in (1, 0):
                r.send(SDK + [0, 0xF7], 250)
                wait(500)
                r.send([207, slot], 250)
                wait(2250)
                state = g.request({"cmd": "save_fixture_state"})
                assert state["ok"] and (state["selector_slot"], state["step6"], state["level"],
                                        state["running"], state["phase"]) == (
                    slot, 0 if slot else 1, 100 if slot else 83, 0, 0,
                ), state
                for name, pad, data in (("old", 1, old), ("new", 5, new)):
                    r.send(SDK + [0, 0xF7], 250)
                    wait(500)
                    r.send(SDK + [6, 0, 0xF7], 250)
                    wait(250)
                    mark = len(r.heard)
                    r.send(SDK + [6, 1, pad, 0xF7], 250)
                    wait(4000)
                    status, grid = r.status7f(), r.grid_status()
                    head = r.ask(SDK + [0x7D, 0, 0, 0, 8, 0, 0xF7], 0x7D)
                    assert head and len(head) == 77, head
                    header = bytes(head[12 + 2*i] * 16 + head[13 + 2*i] for i in range(32))
                    assert header == data[:32], (name, header.hex(), data[:32].hex())
                    post = g.request({"cmd": "save_fixture_state"})
                    assert post == state, post
                    beacons = [m for _, m in r.heard[mark:] if len(m) == 3 and m[:2] == [175, 67]]
                    pcs = [m for _, m in r.heard[mark:] if len(m) == 2 and m[0] == 207]
                    wanted = 1 if name == "old" else slot
                    assert status and status["owned"] and status["mod_check"] == 1
                    assert grid and grid["tag"] == "0x3153514a"
                    assert beacons and {m[2] & 63 for m in beacons} == {wanted} and not pcs, beacons
                    trial = {
                        "name": name, "picker_pad": pad, "slot": slot, "state": state, "post_state": post,
                        "status": status, "grid": grid, "header_hex": header.hex(), "beacons": beacons,
                        "pc_tx": pcs,
                    }
                    report["trials"].append(trial)
                    print(name, "native slot", slot, "beacons", beacons, "header", header.hex(), flush=True)
            r.send(SDK + [0, 0xF7], 250)
        assert file_hash(seed) == report["seed_sha256"]
        report["seed_unchanged"] = True
        report["result"] = "old stale slot reproduced; candidate selected slot verified"
    output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--renode", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--old-module", type=Path, help="Pinned old module if Git blob unavailable")
    args = parser.parse_args()
    run(args.stage.resolve(), args.renode.resolve(), args.out, args.old_module)
