"""Run the temporary Songs hub against a source-built Arrhythmia guest on a fresh synthetic card."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import zlib

from exercise import ROOT, PREFIX, PanelRhythmBridge, check, encode, decode, exchange, send, file_hash

sys.path.insert(0, str(ROOT / "tests/linked"))
from test_song_native_save_handshake_hub import NativeSaveHub, knobs
from rhythm_card import SyntheticCard, project

PACK = "::/Rhythm/06_Linked Pack"
TARGET = PACK + "/Sessions/05_Walk Kit.ncs"
CONTROL = PACK + "/Sessions/00_Control.ncs"


def card(folder):
    image = folder / "seed.img"
    with image.open("xb") as f:
        f.truncate(64 << 20)
    subprocess.run(["mkfs.fat", "-F", "32", "-n", "CBHUB", image], check=True)
    subprocess.run(["mmd", "-i", image, "::/Modules", "::/Rhythm", PACK,
                    PACK + "/Sessions", PACK + "/PCM"], check=True)

    def copy(name, data):
        src = folder / Path(name).name
        src.write_bytes(data)
        subprocess.run(["mcopy", "-i", image, src, name], check=True)

    fixture = SyntheticCard(knobs.BP_CARD)
    for slot, (name, data) in fixture.samples.items():
        prefix = f"{slot:02d}_"
        copy(PACK + "/PCM/" + prefix + name.removeprefix(prefix), data)
    data = bytearray(fixture.projects[5][1])
    data[8:12] = (1).to_bytes(4, "little")
    copy(CONTROL, project("Probe", slots=(0,)))
    copy(TARGET, data)
    return image


def files(g, msg):
    # Pace long host upload frames in 64-byte USB-MIDI batches. Keep partial
    # SysEx replies across polls. Never retransmit on silence.
    packets = encode(msg)
    pending, replies = [], []
    for start in range(0, len(packets), 16):
        batch = g.send_usb_midi(packets[start:start+16], 1, 1)
        replies.extend(m for m in decode(batch, pending) if m[:7] == knobs.FILES)
    for _ in range(300):
        if any(m[7] in (3, 4, 5) for m in replies):
            break
        if msg[7] == 11 and replies and replies[0][7] == 11:
            first = replies[0]
            count = first[9] if msg[8] == 2 else first[10] + 128 * first[11]
            if len(replies) == count + 1:
                break
        batch = g.tick(20, 10)
        replies.extend(m for m in decode(batch, pending) if m[:7] == knobs.FILES)
    else:
        raise RuntimeError(f"file transfer timed out at {msg[7:19]}")
    if msg[7] == 65:
        g.tick(100, 10)
    return replies


def active(g, slot):
    info = g.request({"cmd": "save_fixture_state"})
    print(info, flush=True)
    check((info["pack"], info["slot"], info["running"]) == (7, slot, 0), "wrong context")
    return info


def tap(g, hub):
    ops = []

    def route(msg):
        if msg[:8] == PREFIX:
            ops.append(msg[8])
            check(ops == [0] or ops == [0, 2], "unexpected SAVE transaction")
            active(g, 5)
            return [list(exchange(g, msg, 1000 if msg[8] == 0 else 6000))]
        if msg[:7] == knobs.FILES:
            check(ops == [0, 2], "premature file I/O")
            return files(g, msg)
        return None  # leave performance MIDI with the linked Grid/Blunt stand-in

    active(g, 0)
    send(g, [207, 5], 600)
    check(not active(g, 5)["step6"], "seed step occupied")
    g.request({"cmd": "save_fixture_step6"})
    send(g, [176, 29, 83], 400)
    check(active(g, 5)["step6"], "missing edit")
    hub.fm1_turn("K4", -1)
    hub.pump(100)
    hub.fm1_tap("SEL")
    hub.fm1_tap("SEL")
    hub.card.answer = route
    check(hub.fm1_value("ns_probe") == 1, "probe failed")
    hub.pump(100)
    hub.fm1_tap("SAVE")
    hub.pump(18000)
    check(ops == [0, 2] and not hub.fm1_value("ns_held") and not hub.fm1_value("direct_job"),
          "incomplete operation")
    check(hub.fm1_value("ns_result") == 1, "title not verified")
    info = active(g, 5)
    check(info["step6"] == 1 and info["level"] == 83, "lost live edit after Buddy writes")


def extract(image, path):
    return subprocess.check_output(["mtype", "-i", image, path])


def cold_host(host, image):
    """No drafts or sessions shared. Feed the exported files to a new hub."""
    fresh = knobs.Chain(host, {}, card=knobs.BP_CARD, hub=True)
    try:
        for slot, kind in [(2, "Parts"), (3, "Knobs"), (4, "Title")]:
            name = f"{slot:02d}_CB {kind} 06-0001.wav"
            fresh.card.samples[slot] = (name, extract(image, PACK + "/PCM/" + name))
        fresh.card.projects = {0: ("Control", extract(image, CONTROL)),
                               5: ("Walk Kit", extract(image, TARGET))}
        fresh.pump(1500)
        fresh.rhythm.apply_project(5)
        fresh._hub_in([207, 5])
        fresh.pump(1200)
        fresh._hub_in([252])
        fresh.pump(100)
        fresh.fm1_buttons("HOME")
        fresh.pump(40)
        fresh.fm1_buttons("HOME", "SEQ")
        fresh.pump(40)
        fresh.fm1_buttons()
        fresh.pump(1200)
        fresh.fm1_turn("K2", 1)
        fresh.pump(4000)
        check(fresh.fm1_value("songs_total") == 1 and fresh.fm1_value("songs_project") == 5 and
              fresh.fm1_value("songs_name_hash") == knobs.text_hash("AA"), "cold title lookup failed")
        check(not fresh.card.writes, "cold search attempted a write")
        print("Cold host found AA in slot 5")
    finally:
        fresh.close()


def run(stage, image, renode):
    with TemporaryDirectory(prefix="cb-joined-") as tmp:
        root = Path(tmp)
        local = root / "guest"
        shutil.copytree(stage, local)
        shutil.copyfile(image, local / "rhythm.bin")
        seed, saved = card(root), root / "after.img"
        digest = file_hash(seed)
        NativeSaveHub.setUpClass()
        case = NativeSaveHub("test_delay_retains_frozen_cutoff_and_binds_verified_native_bytes")
        try:
            hub = case.joined_rig()
            opts = dict(stage_dir=local, renode_bin=renode, itcm=True, startup_timeout=360)
            with PanelRhythmBridge(sd_image=seed, sd_output=saved, **opts) as g:
                tap(g, hub)
            check(file_hash(seed) == digest and extract(seed, CONTROL) == extract(saved, CONTROL),
                  "seed or control changed")
            native = extract(saved, TARGET)
            check(native[0x30e] & 63 and native[0x28d30] == 83, "missing native edit")
            parts = extract(saved, PACK + "/PCM/02_CB Parts 06-0001.wav")
            knobs_file = extract(saved, PACK + "/PCM/03_CB Knobs 06-0001.wav")
            check(parts[:4] == b"RIFF" and knobs_file[knobs.CUTOFF_AT] & 127 == hub.join_cutoff,
                  "missing Buddy data")
            check(int.from_bytes(knobs_file[64:68], "little") == zlib.crc32(native), "wrong native CRC")
            title = extract(saved, PACK + "/PCM/04_CB Title 06-0001.wav")
            binding = b"CBN1" + bytes((1, 7, 5, 2)) + zlib.crc32(native).to_bytes(4, "little") + b"AA"
            check(title[44:58] == binding and
                  title[120:124] == zlib.crc32(title[44:120]).to_bytes(4, "little"), "title mismatch")
            cold_host(case.host, saved)
            print("Verified native project, Parts, Knobs and AA title on the exported card")
        finally:
            case.doCleanups()
            NativeSaveHub.doClassCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("image", type=Path)
    parser.add_argument("renode")
    run(**vars(parser.parse_args()))
