"""Check live edits across file sessions, optionally interrupting guest SAVE readiness."""
import argparse
import base64
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from exercise import (PREFIX, Files, PanelRhythmBridge, build_card, check, current, decode,
                      exchange, file_hash, send)


def snapshot(g):
    reply = g.request({"cmd": "save_fixture_state", "scratch_bytes": True})
    data = base64.b64decode(reply["scratch"], validate=True)
    check(len(data) == 0x25800, "short live sequence snapshot")
    return data


def expect(g, tx, op, status=None):
    # Protocol v1, small increasing transaction IDs, pack 2 and project 0.
    target = [0, 0, 0, 0, tx, 2, 0]
    response = exchange(g, PREFIX + [op] + target + [247], 1000)
    expected = ([1] + target if status is None else [3] + target + [status] + [0] * 5)
    check(response == bytes(PREFIX + expected + [247]), f"unexpected reply for transaction {tx}")


def cycle(g, step, interrupt=False):
    g.request({"cmd": "save_fixture_step6"})
    g.tick(500, 10)
    current(g, step, 100)
    before = snapshot(g)
    partial = []
    files = Files(lambda msg: decode(send(g, msg, 20), partial),
                  lambda: decode(g.tick(20, 10), partial))
    if interrupt:
        start = g.request({"cmd": "ping"})["ms"]
        expect(g, 1 if step else 2, 0)  # READY
    # The guest borrows project RAM during the session. Only inspect it
    # after END, then again after a settling interval to catch late changes.
    for op in (64, 65):
        status, reply = files.command([op])
        check(status == "ack", f"file command {op} failed: {status} {reply}")
        if interrupt and op == 64:
            if step:
                g.tick(100, 10)  # Main must observe the transient file session.
            else:
                g.tick(2100, 10)  # The READY lease expires, but BEGIN still owns RAM.
                expect(g, 3, 0, 3)  # BUSY
    if interrupt:
        g.tick(100, 10)
        check(snapshot(g) == before, "borrowed sequence bytes changed before protocol check")
        if step:
            elapsed = g.request({"cmd": "ping"})["ms"] - start
            check(elapsed < 2000, "READY window elapsed before stale SAVE")
            print("Stale SAVE after BEGIN and END at", elapsed, "ms from PROBE", flush=True)
            expect(g, 1, 2, 4)  # Canceled, even though the target is valid again.
        else:
            expect(g, 4, 0)  # A fresh probe after explicit END gets READY.
    for delay in (100, 500):
        g.tick(delay, 10)
        current(g, step, 100)
        check(snapshot(g) == before, "borrowed sequence bytes changed after END")


def run(stage, image, renode, interrupt=False):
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
            cycle(g, 1, interrupt)
            cycle(g, 0, interrupt)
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
    parser.add_argument("--interrupt", action="store_true",
                        help="check revoked READY and a held file session on a private guest image")
    run(**vars(parser.parse_args()))
