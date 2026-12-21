"""Go CR rehearsal on the Renode 7474 guest (#542, step 3 of docs/LINKED_ROUTE_TESTS.md).

The linked chain checks Go CR against a model of the Arrhythmia host
(tools/rhythm_standin.py). This rehearsal asks the real host what that model
assumes:

1. Does the host accept the bridge's 04 image writes and 05 restart while the
   transport runs?
2. How long is Buddy Grid out of front? The guest's LED buffer is not on USB, so
   this records three times from the first 04 write: the 05 acknowledgement, the
   module's first MIDI word afterwards, and the first status read that shows the
   module running again.
3. Does the host send Start again after the restart, does its clock keep going,
   and does the module's running bit line up with the transport?
4. Does the real loader's CRC check pass? (The 05 reply's mod_check byte.) With
   --bad-crc it also writes a wrong checksum and records the host's answer.

The card is a synthetic FAT32 image with Modules/02cbgrid.mod, built under the
ignored build/ folder; the guest opens it read-only (persistent: false). Never
the owner's card. The Go CR conversation is the bridge's own uploader
(jacquardPort().view in web/jacquard-record.js), run under Node by
go_cr_view.mjs; this script only carries its MIDI to and from the guest.

Run on the bench PC (Renode 1.17.1 and the staged 7474 guest):
  python tools/emulation_dashboard/go_cr_renode.py --out docs/evidence/go-cr-renode-7474.json
The gated test tests/bench/test_go_cr_renode.py runs it with CB_LIVE_RHYTHM_PANEL=1.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/rhythm-renode"))
from live_usb_bridge import encode_midi_bytes_to_usb_packets, to_wsl_path  # noqa: E402

MODULE = ROOT / "rhythm-companion/02cbgrid.mod"
CARD = ROOT / "build/go-cr-renode/card.img"
HARNESS = Path(__file__).resolve().with_name("go_cr_view.mjs")
SDK = [0xF0, 0x00, 0x20, 0x29, 0x00, 0x60]
GRID_TAG = 0x3153514A            # "JQS1" at 0x3d0: Buddy Grid's published status
VIEW = {"slot": 2, "base": 63, "page": 1,                 # Track 3, steps 9-16, MIDI 63 up
        "notes": [None, None, {"pitch": 64, "velocity": 96, "gate": 18}]}
TICK = 20                        # guest milliseconds per pump while waiting


def packets_to_messages(packets):
    """4-byte USB-MIDI packets (hex) to MIDI messages, SysEx joined."""
    out, partial = [], []
    for hp in packets:
        pkt = bytes.fromhex(hp)
        if len(pkt) != 4 or pkt[0] >> 4:
            continue
        cin = pkt[0] & 15
        if cin == 4:
            partial.extend(pkt[1:4])
        elif cin in (5, 6, 7):
            body = list(pkt[1:1 + cin - 4])
            if partial or body[:1] == [0xF0]:
                out.append(partial + body)
                partial = []
            else:
                out.append(body)                 # a single-byte system message
        elif cin == 15:
            out.append([pkt[1]])
        elif cin in (8, 9, 10, 11, 14):
            out.append(list(pkt[1:4]))
        elif cin in (12, 13):
            out.append(list(pkt[1:3]))
    return out


def build_card(path=CARD, module=MODULE):
    """A FAT32 image holding only Modules/02cbgrid.mod (and an empty Rhythm folder)."""
    path = Path(path)
    if path.exists():
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    wsl = ["wsl"] if os.name == "nt" else []
    conv = to_wsl_path if wsl else str
    for tool in ("mkfs.fat", "mcopy", "mmd"):
        if not wsl and not shutil.which(tool):
            raise RuntimeError(f"{tool} is required (dosfstools and mtools).")
    with path.open("xb") as disk:
        disk.truncate(64 << 20)
    run = lambda *cmd: subprocess.run([*wsl, *cmd], check=True, capture_output=True)  # noqa: E731
    run("mkfs.fat", "-F", "32", "-n", "GOCR", conv(path))
    run("mmd", "-i", conv(path), "::/Modules", "::/Rhythm")
    run("mcopy", "-i", conv(path), conv(module), "::/Modules/02cbgrid.mod")
    return path


class Rehearsal:
    """Drives a guest (LiveRhythmBridge-like: tick, send_usb_midi, panel Play) and keeps
    every message it sends, stamped with the guest time this script has run it for."""

    def __init__(self, guest, press_play):
        self.guest, self.press_play = guest, press_play
        self.ms = 0
        self.heard = []                          # (ms, message)

    def _take(self, packets, ms):
        self.ms += ms
        got = packets_to_messages(packets)
        self.heard += [(self.ms, m) for m in got]
        return got

    def tick(self, ms=TICK):
        return self._take(self.guest.tick(ms), ms)

    def send(self, msg, ms=TICK):
        return self._take(self.guest.send_usb_midi(encode_midi_bytes_to_usb_packets(msg), tick_ms=ms), ms)

    def play(self):
        return self._take(self.press_play(self.guest), 460)

    def ask(self, msg, cmd, tries=25):
        """Send an SDK message and wait for the reply with this command byte."""
        got = self.send(msg)
        for _ in range(tries):
            for m in got:
                if m[:6] == SDK and len(m) > 6 and m[6] == cmd:
                    return m
            got = self.tick()
        return None

    def status7f(self):
        r = self.ask(SDK + [0x7F, 0xF7], 0x7F)
        if not r or len(r) < 20:
            return None
        return {"mode": r[7], "owned": r[8] >> 1 & 1, "mod_check": r[18], "frames": r[14:18]}

    def grid_status(self):
        """Buddy Grid's published status at 0x3d0, read like the bridge does (7D at 0x3c0)."""
        r = self.ask(SDK + [0x7D, 0, 0, 0, 0x3C0 >> 7, 0x3C0 & 127, 0xF7], 0x7D)
        if not r or len(r) != 77:
            return None
        b = bytes(r[12 + 2 * i] * 16 + r[13 + 2 * i] for i in range(32))[16:]
        tag, gen = int.from_bytes(b[:4], "little"), int.from_bytes(b[4:8], "little")
        if tag != GRID_TAG:
            return {"tag": hex(tag)}
        return {"tag": hex(tag), "gen": gen, "pattern": b[8], "armed": b[9], "result": b[10], "base": b[11],
                "page": b[12], "safe": b[13], "running": b[14], "pulse": b[15]}

    def open_grid(self, pads=(1, 2, 0, 3)):
        """Open Buddy Grid from the card with the picker (06 00, then 06 01 pad)."""
        tried = []
        for pad in pads:
            self.send(SDK + [0x06, 0x00, 0xF7])
            for _ in range(15):
                self.tick()
            self.send(SDK + [0x06, 0x01, pad, 0xF7])
            for _ in range(50):
                self.tick()
            status = self.grid_status()
            tried.append({"pad": pad, "status7f": self.status7f(), "grid": status})
            if status and status.get("tag") == hex(GRID_TAG):
                return pad, tried
        return None, tried

    def upload_grid(self, chunk=32):
        """Load Buddy Grid without the picker: the SDK image writes (04) of the whole
        module, as the bridge stages a Go CR, then a restart (05)."""
        image = MODULE.read_bytes()
        for offset in range(0, len(image), chunk):
            part = image[offset:offset + chunk]
            self.send(SDK + [0x04, 0, offset >> 7, offset & 127, *[n for v in part for n in (v >> 4, v & 15)], 0xF7],
                      ms=10)
        ack = self.ask(SDK + [0x05, 0xF7], 0x7F)
        for _ in range(50):
            self.tick()
        return {"bytes": len(image), "writes": -(-len(image) // chunk),
                "ack": {"mode": ack[7], "owned": ack[8] >> 1 & 1, "mod_check": ack[18]}
                if ack and len(ack) >= 20 else ack,
                "status7f": self.status7f(), "grid": self.grid_status()}

    def go_cr(self, view=VIEW, node="node", timeout=120, assume_safe=True):
        """Run the bridge's uploader; return its outcome and the guest times of its steps."""
        proc = subprocess.Popen([node, str(HARNESS), json.dumps(view)], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True, bufsize=1)
        lines = queue.Queue()
        threading.Thread(target=lambda: [lines.put(json.loads(x)) for x in proc.stdout if x.strip()],
                         daemon=True).start()
        marks, sent, outcome = {}, [], None
        deadline = time.monotonic() + timeout
        try:
            while outcome is None and time.monotonic() < deadline:
                try:
                    line = lines.get(timeout=0.05)
                except queue.Empty:
                    got = self.tick()
                else:
                    if "send" in line:
                        msg = line["send"]
                        if msg[:7] == SDK + [0x04]:
                            marks.setdefault("first_write_ms", self.ms)
                        if msg[:7] == SDK + [0x05]:
                            marks["restart_ms"] = self.ms
                        sent.append(msg[:7])
                        got = self.send(msg)
                    else:
                        outcome = line
                        continue
                for m in got:
                    if assume_safe and is_status_block(m) and m[70:72] == [0, 0]:
                        # The guest's panel has only Play, so no Rhythm gesture can select a
                        # synth Note view. Tell the uploader the pads are released (safe 1);
                        # the bridge only checks this flag, and every other byte is the host's.
                        m = m[:70] + [0, 1] + m[72:]
                        marks["safe_assumed"] = True
                    proc.stdin.write(json.dumps({"midi": m}) + "\n")
                    if "restart_ms" in marks and m[:6] == SDK and m[6:7] == [0x7F]:
                        marks.setdefault("ack_ms", self.ms)
                        marks.setdefault("ack", {"mode": m[7], "owned": m[8] >> 1 & 1, "mod_check": m[18]}
                                         if len(m) >= 20 else m)
                proc.stdin.flush()
        finally:
            proc.kill()
        return outcome or {"error": "timeout"}, marks, sent


def is_status_block(m):
    """A 7D reply for the 32 bytes at 0x3c0, which hold Buddy Grid's status at 0x3d0."""
    return len(m) == 77 and m[:7] == SDK + [0x7D] and m[7:12] == [0, 0, 0, 0x3C0 >> 7, 0x3C0 & 127]


def summarize_clock(heard, since, until):
    clocks = [ms for ms, m in heard if m == [0xF8] and since <= ms <= until]
    gaps = [b - a for a, b in zip(clocks, clocks[1:])]
    return {"clocks": len(clocks), "max_gap_ms": max(gaps) if gaps else None}


def rehearse(guest, press_play, bad_crc=False, node="node", upload=True):
    r = Rehearsal(guest, press_play)
    evidence = {"module_sha256": hashlib.sha256(MODULE.read_bytes()).hexdigest(), "view": VIEW,
                "enum": getattr(guest, "enum_info", None)}
    for _ in range(25):
        r.tick()
    evidence["before"] = {"status7f": r.status7f()}
    pad, tried = r.open_grid()
    evidence["picker"] = {"pad": pad, "tries": tried}
    if pad is None and upload:
        evidence["upload"] = r.upload_grid()
        grid = evidence["upload"]["grid"]
        loaded = bool(grid) and grid.get("tag") == hex(GRID_TAG)
    else:
        loaded = pad is not None
    if not loaded:
        evidence["result"] = "Buddy Grid did not open from the synthetic card" + (" or by upload" if upload else "")
        return evidence

    play_from = r.ms
    starts = [m for m in r.play() if m in ([0xFA], [0xFB])]
    for _ in range(50):
        r.tick()
    before = r.grid_status()
    evidence["transport"] = {"start_sent": bool(starts), "grid_before": before,
                             **summarize_clock(r.heard, play_from, r.ms)}

    outcome, marks, sent = r.go_cr(node=node)
    after_restart = marks.get("restart_ms", r.ms)
    first_word = next((ms for ms, m in r.heard if ms > after_restart and m[:1] in ([0xAF], [0xAD])), None)
    running_ms, grid_after = None, None
    for _ in range(40):
        grid_after = r.grid_status()
        if grid_after and grid_after.get("running") and running_ms is None:
            running_ms = r.ms
            break
        for _ in range(5):
            r.tick()
    for _ in range(50):
        r.tick()
    write0 = marks.get("first_write_ms")
    rel = lambda ms: None if ms is None or write0 is None else ms - write0  # noqa: E731
    evidence["go_cr"] = {
        "outcome": outcome,
        "safe_assumed": bool(marks.get("safe_assumed")),
        "sdk_commands_sent": sorted({m[6] for m in sent}),
        "accepted_while_running": bool(outcome.get("done")) and bool(before and before.get("running")),
        "ack": marks.get("ack"),
        "loader_crc_ok": (marks.get("ack") or {}).get("mod_check") == 1,
        "out_of_front_ms": {"to_ack": rel(marks.get("ack_ms")), "to_first_module_word": rel(first_word),
                            "to_status_running": rel(running_ms)},
        "start_resent": any(m in ([0xFA], [0xFB]) for ms, m in r.heard if ms > after_restart),
        "clock_across_restart": summarize_clock(r.heard, (write0 or r.ms) - 500, r.ms),
        "grid_after": grid_after,
        "view_applied": bool(grid_after) and (grid_after.get("base"), grid_after.get("page")) == (63, 1),
    }
    if bad_crc:
        evidence["bad_crc"] = bad_crc_probe(r)
    evidence["result"] = "done"
    return evidence


def bad_crc_probe(r):
    """Write a wrong image checksum (header word at 0x408) and ask for a restart."""
    head = r.ask(SDK + [0x7D, 0, 0, 0, 0x400 >> 7, 0x400 & 127, 0xF7], 0x7D)
    if not head or len(head) != 77:
        return {"error": "no header read"}
    crc = [head[12 + 2 * i] * 16 + head[13 + 2 * i] for i in range(8, 12)]
    wrong = [crc[0] ^ 1, *crc[1:]]
    r.send(SDK + [0x04, 0, 0, 8, *[n for v in wrong for n in (v >> 4, v & 15)], 0xF7])
    ack = r.ask(SDK + [0x05, 0xF7], 0x7F)
    result = {"ack": {"mode": ack[7], "owned": ack[8] >> 1 & 1, "mod_check": ack[18]} if ack and len(ack) >= 20 else ack,
              "status7f_after": r.status7f()}
    pad, _ = r.open_grid()               # put the card's module back, as the bridge's own fallback does
    result["reopened_pad"] = pad
    if pad is None:
        result["reuploaded"] = r.upload_grid()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "docs/evidence/go-cr-renode-7474.json")
    parser.add_argument("--stage", type=Path, default=None, help="staged 7474 guest (default: the bridge's)")
    parser.add_argument("--renode", default=None)
    parser.add_argument("--node", default="node")
    parser.add_argument("--bad-crc", action="store_true")
    args = parser.parse_args()
    from rhythm_panel_transport import make_guest, press_transport
    kwargs = {k: v for k, v in (("stage_dir", args.stage), ("renode_bin", args.renode)) if v}
    card = build_card()
    with make_guest(sd_image=card, itcm=True, **kwargs) as guest:
        evidence = rehearse(guest, lambda g: press_transport(g, "play"), bad_crc=args.bad_crc, node=args.node)
    evidence["recorded"] = time.strftime("%Y-%m-%d")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps(evidence.get("go_cr", evidence), indent=2))


if __name__ == "__main__":
    main()
