"""Exercise one FM-1 host request against a private Arrhythmia guest, then cold reload."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import zlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from native_save_trace import Files, PROJECT, PanelRhythmBridge, file_hash
from live_usb_bridge import encode_midi_bytes_to_usb_packets as encode, decode_usb_midi_sysex as decode
from emulation_dashboard.rhythm_file_replace_probe import build_card

PREFIX = [240, 0, 32, 41, 0, 96, 19, 1]


def check(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def current(g, step, level=None):
    info = g.request({"cmd": "save_fixture_state"})
    print(info, flush=True)
    check((info["pack"], info["slot"], info["running"], info["step6"]) == (2, 0, 0, step),
          "unexpected live project, transport or step")
    check(level is None or info["level"] == level, "unexpected level")


def send(g, message, ms=50):
    return g.send_usb_midi(encode(message), ms, 10)


def exchange(g, message, budget):
    print("TX", bytes(message).hex(), flush=True)
    partial = []
    packets = send(g, message)
    for elapsed in range(50, budget + 1, 50):
        frames = [m for m in decode(packets, partial) if m[:8] == PREFIX]
        if frames:
            check(len(frames) == 1, "ambiguous reply")
            print("RX", bytes(frames[0]).hex(), elapsed, flush=True)
            return bytes(frames[0])
        if elapsed < budget:
            packets = g.tick(50, 10)
    raise RuntimeError("no response, do not retry")


def read(g):
    partial = []
    files = Files(lambda msg: decode(send(g, msg, 20), partial),
                  lambda: decode(g.tick(20, 10), partial))
    result, data = files.read(PROJECT, 2, 0)
    check(result[0] == "ack" and data, f"file service failed {result}")
    return data


def transaction(g, folder):
    current(g, 0, 100)
    g.request({"cmd": "save_fixture_step6"})
    send(g, [176, 29, 83], 500)
    current(g, 1)
    peer = folder / "peer"
    subprocess.run(["cc", "-std=c11", "-O2", "-I", ROOT / "firmware",
                    ROOT / "tests/firmware/native_save_peer.c", "-o", peer], check=True)
    with subprocess.Popen([peer], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as fm:
        try:
            for op, budget in [(0, 1000), (2, 6000)]:
                request = bytes.fromhex(fm.stdout.readline().strip())
                check(len(request) == 17 and request[8] == op, "FM-1 refused request")
                reply = exchange(g, request, budget)
                current(g, 1)
                print(reply.hex(), file=fm.stdin, flush=True)
            check(fm.stdout.readline().strip() == "READ 2 0", "no commit evidence")
            data = read(g)
            print("file read", len(data), data[0x30e], data[0x28d30], flush=True)
            # The stock file session can clear the live step. This isolated
            # bench has no second editor. Explicitly reload before handoff.
            g.tick(500, 10)
            info = g.request({"cmd": "save_fixture_state"})
            print("after file session", info, flush=True)
            check((info["pack"], info["slot"], info["running"]) == (2, 0, 0), "context changed")
            send(g, [207, 0], 600)
            current(g, 1, 83)
            path = folder / "fresh.ncs"
            path.write_bytes(data)
            print(path, file=fm.stdin, flush=True)
            verdict = fm.stdout.readline().strip()
            print(verdict, flush=True)
            check(verdict == f"VERIFIED {zlib.crc32(data):08x}" and fm.wait() == 0, "unverified")
            check(data[0x30e] & 63 and data[0x28d30] == 83, "edits missing")
            return data
        finally:
            fm.stdin.close()


def run(stage, image, renode):
    with TemporaryDirectory(prefix="cb-native-save-") as tmp:
        root = Path(tmp)
        local = root / "guest"
        shutil.copytree(stage, local)
        shutil.copyfile(image, local / "rhythm.bin")
        seed = build_card(root / "seed.img")
        saved = root / "saved.img"
        digest = file_hash(seed)
        opts = dict(stage_dir=local, renode_bin=renode, itcm=True, startup_timeout=360)
        with PanelRhythmBridge(sd_image=seed, sd_output=saved, **opts) as g:
            data = transaction(g, root)
        check(file_hash(seed) == digest, "seed changed")
        extracted = subprocess.check_output(["mtype", "-i", saved, "::/Rhythm/01_CB Probe/Sessions/00_Probe.ncs"])
        check(extracted == data, "exported card mismatch")
        with PanelRhythmBridge(sd_image=saved, **opts) as g:
            current(g, 1, 83)
            g.request({"cmd": "save_fixture_step6"})
            current(g, 0)
            send(g, [207, 0], 600)
            current(g, 1, 83)
            check(read(g) == data, "cold USB readback mismatch")
        print(json.dumps({"guest": file_hash(image), "project": hashlib.sha256(data).hexdigest(),
                          "cold_reload": True, "buddy_commit": False}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("image", type=Path)
    parser.add_argument("renode")
    run(**vars(parser.parse_args()))
