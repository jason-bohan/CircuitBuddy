"""Check that two empty file sessions preserve edits without SAVE or reload."""
import argparse
import base64
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from exercise import Files, PanelRhythmBridge, build_card, check, current, decode, file_hash, send


def snapshot(g):
    reply = g.request({"cmd": "save_fixture_state", "scratch_bytes": True})
    data = base64.b64decode(reply["scratch"], validate=True)
    check(len(data) == 0x25800, "short live sequence snapshot")
    return data


def cycle(g, step):
    g.request({"cmd": "save_fixture_step6"})
    g.tick(500, 10)
    current(g, step, 100)
    before = snapshot(g)
    partial = []
    files = Files(lambda msg: decode(send(g, msg, 20), partial),
                  lambda: decode(g.tick(20, 10), partial))
    # The guest borrows project RAM during the session. Only inspect it
    # after END, then again after a settling interval to catch late changes.
    for op in (64, 65):
        status, reply = files.command([op])
        check(status == "ack", f"file command {op} failed: {status} {reply}")
    for delay in (100, 500):
        g.tick(delay, 10)
        current(g, step, 100)
        check(snapshot(g) == before, "borrowed sequence bytes changed after END")


def run(stage, image, renode):
    with TemporaryDirectory(prefix="cb-file-preserve-") as tmp:
        root = Path(tmp)
        local = root / "guest"
        shutil.copytree(stage, local)
        shutil.copyfile(image, local / "rhythm.bin")
        seed = build_card(root / "seed.img")
        seed_hash = file_hash(seed)
        exported = root / "after.img"
        opts = dict(stage_dir=local, renode_bin=renode, itcm=True, startup_timeout=360)
        with PanelRhythmBridge(sd_image=seed, sd_output=exported, **opts) as g:
            current(g, 0, 100)
            cycle(g, 1)
            cycle(g, 0)
        check(file_hash(seed) == seed_hash, "seed changed")
        for name in ("Sessions/00_Probe.ncs", "PCM/00_Seed.wav"):
            path = "::/Rhythm/01_CB Probe/" + name
            original, after = (subprocess.check_output(["mtype", "-i", card, path])
                               for card in (seed, exported))
            check(original == after, f"guest changed {name}")
        print("Verified both live snapshots, native project and sample",
              "seed", seed_hash, "export", file_hash(exported))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("image", type=Path)
    parser.add_argument("renode")
    run(**vars(parser.parse_args()))
