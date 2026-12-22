"""Can the Rhythm replace a file in place? (#662, step 1 of the Buddy Play settings file.)

Buddy Play's per-preset knob settings are to live in one small file in the
confirmed Rhythm pack. The laptop bridge only ever writes a new file into an
empty slot (web/rhythm-sample.js saveRhythmFile), and nothing in the repository
shows an overwrite or delete. A settings file that changes needs one of them,
or every save would take another slot. This probe asks the real 7474 firmware
on the Renode guest, over its own USB file service:

1. Does the file session open at all? (The December 18 bench run was refused
   with code 03; the answer is recorded either way.)
2. Does a tiny 48 kHz WAV carrying an extra RIFF chunk save into an empty slot,
   list under its name and read back byte for byte?
3. Writing different bytes of the same length to that occupied slot: is the
   header acknowledged or refused (and with which code), and what reads back?
4. The same with a different length.
5. Renaming (07) the occupied slot: refused or accepted?

The card is a synthetic FAT32 image (one pack with a seed sample and a project),
built under the ignored build/ folder; Renode opens it with persistence off, so
nothing outlives the run. Never the owner's card, and no physical I/O.

Run on the bench PC (Renode 1.17.1 and the staged 7474 guest):
  python tools/emulation_dashboard/rhythm_file_replace_probe.py --out build/file-replace/probe.json
"""
import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/rhythm-renode"))
sys.path.insert(0, str(ROOT / "tools"))
from rhythm_card import project as native_project

FILE = [0xF0, 0x00, 0x20, 0x29, 0x01, 0x63, 0x03]
CARD = ROOT / "build/file-replace/card.img"
PACK_DIR = "01_CB Probe"
TICK = 20
WAV, PROJECT = 5, 3


def wav(frames, tag=b"", rate=48000):
    """Mono 16-bit WAV of `frames` frames of a small ramp, plus an optional
    `cbks` chunk, the shape a settings file would take."""
    pcm = struct.pack(f"<{frames}h", *((i * 37) % 2000 - 1000 for i in range(frames)))
    extra = b"cbks" + struct.pack("<I", len(tag)) + tag + (b"\0" if len(tag) % 2 else b"") if tag else b""
    body = (b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
            + extra + b"data" + struct.pack("<I", len(pcm)) + pcm)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def hex_digits(n):
    return [(n >> (28 - 4 * i)) & 15 for i in range(8)]


def nibbles(values):
    out = 0
    for v in values:
        out = out * 16 + v
    return out


def encode_block(data):
    out = []
    for i in range(0, len(data), 7):
        part = data[i:i + 7]
        out.append(sum((b >> 7) << j for j, b in enumerate(part)))
        out += [b & 127 for b in part]
    return out


def unpack(data):
    out = bytearray()
    for i in range(0, len(data), 8):
        for j in range(1, 8):
            if i + j < len(data):
                out.append(data[i + j] | (((data[i] >> (j - 1)) & 1) << 7))
    return bytes(out)


def build_card(path=CARD):
    """FAT32 image: Rhythm/01_CB Probe/{PCM/00_Seed.wav, Sessions/00_Probe.ncs}."""
    path = Path(path)
    if path.exists():
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    wsl = ["wsl"] if os.name == "nt" else []
    if wsl:
        from live_usb_bridge import to_wsl_path as conv
    else:
        conv = str
        for tool in ("mkfs.fat", "mcopy", "mmd"):
            if not shutil.which(tool):
                raise RuntimeError(f"{tool} is required (dosfstools and mtools).")
    staging = path.parent / "files"
    shutil.rmtree(staging, ignore_errors=True)
    (staging / "PCM").mkdir(parents=True)
    (staging / "Sessions").mkdir()
    (staging / "PCM/00_Seed.wav").write_bytes(wav(4800))
    (staging / "Sessions/00_Probe.ncs").write_bytes(native_project("Probe", slots=(0,)))
    with path.open("xb") as disk:
        disk.truncate(64 << 20)
    run = lambda *cmd: subprocess.run([*wsl, *cmd], check=True, capture_output=True)
    run("mkfs.fat", "-F", "32", "-n", "CBPROBE", conv(path))
    pack = f"::/Rhythm/{PACK_DIR}"
    run("mmd", "-i", conv(path), "::/Modules", "::/Rhythm", pack, f"{pack}/PCM", f"{pack}/Sessions")
    run("mcopy", "-i", conv(path), conv(staging / "PCM/00_Seed.wav"), f"{pack}/PCM/00_Seed.wav")
    run("mcopy", "-i", conv(path), conv(staging / "Sessions/00_Probe.ncs"), f"{pack}/Sessions/00_Probe.ncs")
    return path


class Files:
    """The Novation file service over a guest with send(msg) -> [messages] and tick() -> [messages]."""

    def __init__(self, send, tick):
        self._send, self._tick = send, tick
        self.log = []

    def _io(self, body):
        got = self._send(FILE + body + [0xF7])
        self.log.append({"sent": body[:12], "len": len(body)})
        return [m for m in got if m[:7] == FILE]

    def _wait(self, got, want, tries=150):
        for _ in range(tries):
            for m in got:
                if want(m):
                    return m, got
            got = [m for m in self._tick() if m[:7] == FILE]
        return None, got

    def command(self, body, address=None, file=None):
        """Send one write-session command; the reply is ('ack', msg), ('refused', code) or ('silent', None)."""
        def answer(m):
            if len(m) > 7 and m[7] == 5:
                return True
            return len(m) > 7 and m[7] == 4 and (address is None or m[8:8 + 8 + len(file or [])] == address + (file or []))
        m, _ = self._wait(self._io(body), answer)
        if m is None:
            return "silent", None
        return ("refused", m[19] if len(m) > 19 else None) if m[7] == 5 else ("ack", m)

    def begin(self):
        return self.command([64])

    def end(self):
        self._io([65])

    def directory(self, kind=None, pack=None):
        """Entries {id: name} for packs (kind None) or one pack's files of `kind`."""
        state = self.begin()
        if state[0] != "ack":
            return state, {}
        packs = kind is None
        got = self._io([11, 2] if packs else [11, kind, pack, 2])
        entries, expected = {}, -1
        for _ in range(200):
            for m in got:
                if len(m) < 10 or m[7] not in (11, 12):
                    continue
                if m[7] == 11:
                    expected = m[9] if packs else m[10] + 128 * m[11]
                else:
                    at = 9 if packs else 10
                    entries[m[at]] = bytes(m[at + 1:-1]).rstrip(b"\0").decode("latin-1")
            if expected >= 0 and len(entries) >= expected:
                break
            got = [m for m in self._tick() if m[:7] == FILE]
        self.end()
        return ("ack", None), entries

    def read(self, kind, pack, slot):
        state = self.begin()
        if state[0] != "ack":
            return state, None
        got = self._io([1, 0, 0, 0, 0, 0, 0, 0, 0, kind, pack, slot, 2])
        chunks, declared, done = [], None, None
        for _ in range(4000):
            for m in got:
                if len(m) < 19 or m[16:19] != [kind, pack, slot]:
                    continue
                if m[7] == 1 and declared is None:
                    declared = nibbles(m[20:-1])
                elif m[7] == 2:
                    chunks.append(unpack(bytes(m[19:-1])))
                elif m[7] == 3:
                    done = nibbles(m[19:-1])
                elif m[7] == 5:
                    self.end()
                    return ("refused", m[19] if len(m) > 19 else None), None
            if done is not None:
                break
            got = [m for m in self._tick() if m[:7] == FILE]
        self.end()
        data = b"".join(chunks)
        if declared is None or done is None or len(data) != declared or (zlib.crc32(data) & 0xFFFFFFFF) != done:
            return ("incomplete", {"declared": declared, "got": len(data)}), None
        return ("ack", None), data

    def write(self, kind, pack, slot, payload, filename):
        """saveRhythmFile's sequence, but to any slot. Returns each step's answer."""
        file = [kind, pack, slot]
        steps = {"begin": self.begin()[0]}
        if steps["begin"] != "ack":
            return steps
        try:
            start = hex_digits(0)
            steps["header"] = self.command([1, *start, *file, 1, *hex_digits(len(payload))], start, file)
            if steps["header"][0] != "ack":
                return steps
            block, crc = 1, 0
            for i in range(0, len(payload), 8192):
                part = payload[i:i + 8192]
                crc = zlib.crc32(part, crc)
                address = hex_digits(block)
                block += 1
                steps[f"block{block - 1}"] = self.command([2, *address, *file, *encode_block(part)], address, file)
                if steps[f"block{block - 1}"][0] != "ack":
                    return steps
            end = hex_digits(block)
            steps["crc"] = self.command([3, *end, *file, *hex_digits(crc & 0xFFFFFFFF)], end, file)
            if steps["crc"][0] == "ack":
                steps["name"] = self.command([7, *file, *filename.encode()])
            return steps
        finally:
            self.end()
            for k, v in steps.items():
                if isinstance(v, tuple):
                    steps[k] = v[0] if v[0] != "refused" else f"refused {v[1]}"


def probe(files):
    ev = {}
    state, packs = files.directory()
    ev["session"] = state[0] if state[0] != "refused" else f"refused {state[1]}"
    ev["packs"] = packs
    if state[0] != "ack":
        return ev
    pack = next((i for i, n in packs.items() if "CB Probe" in n), None)
    ev["pack"] = pack
    if pack is None:
        return ev
    ev["samples_before"] = files.directory(WAV, pack)[1]
    first = wav(480, b"CBK1" + bytes(range(32)))
    ev["new_slot"] = files.write(WAV, pack, 1, first, "01_CB Knobs.wav")
    ev["samples_after_new"] = files.directory(WAV, pack)[1]
    ev["new_reads_back"] = files.read(WAV, pack, 1)[1] == first

    same = wav(480, b"CBK2" + bytes(range(32, 64)))
    ev["overwrite_same_length"] = files.write(WAV, pack, 1, same, "01_CB Knobs.wav")
    back = files.read(WAV, pack, 1)[1]
    ev["after_same_length"] = "new" if back == same else "old" if back == first else ("other" if back else "unreadable")

    longer = wav(960, b"CBK3" + bytes(range(64, 96)))
    ev["overwrite_longer"] = files.write(WAV, pack, 1, longer, "01_CB Knobs.wav")
    back2 = files.read(WAV, pack, 1)[1]
    ev["after_longer"] = ("new" if back2 == longer else "same-length" if back2 == same else
                          "old" if back2 == first else ("other" if back2 else "unreadable"))

    files.begin()
    renamed = files.command([7, WAV, pack, 1, *b"01_CB Knobs 2.wav"])
    files.end()
    ev["rename"] = renamed[0] if renamed[0] != "refused" else f"refused {renamed[1]}"
    ev["samples_end"] = files.directory(WAV, pack)[1]
    ev["seed_intact"] = files.read(WAV, pack, 0)[1] == wav(4800)
    return ev


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "build/file-replace/probe.json")
    parser.add_argument("--stage", type=Path, default=None, help="staged 7474 guest (default: the bridge's)")
    parser.add_argument("--renode", default=None)
    parser.add_argument("--boot-ms", type=int, default=4000, help="guest time to let the card mount first")
    args = parser.parse_args()
    from go_cr_renode import packets_to_messages
    from live_usb_bridge import encode_midi_bytes_to_usb_packets
    from rhythm_panel_transport import make_guest
    kwargs = {k: v for k, v in (("stage_dir", args.stage), ("renode_bin", args.renode)) if v}
    card = build_card()
    with make_guest(sd_image=card, itcm=True, **kwargs) as guest:
        boot = packets_to_messages(guest.tick(args.boot_ms))
        files = Files(lambda m: packets_to_messages(guest.send_usb_midi(encode_midi_bytes_to_usb_packets(m), tick_ms=TICK)),
                      lambda: packets_to_messages(guest.tick(TICK)))
        evidence = {"boot_messages": len(boot), **probe(files)}
    evidence["recorded"] = time.strftime("%Y-%m-%d")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
