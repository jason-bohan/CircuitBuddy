"""Read and decode the Rhythm-side dock diagnostics ring (#1274, rhythm-companion/dock-log.h).

The CircuitBuddy Rhythm modules (Buddy Grid, Blunt) keep a 32-entry event ring at ITCM
0x3E00. This tool reads it with Arrhythmia SysEx 7D (read-only, 32 bytes a request,
served by the Rhythm's Main task) and turns it into named events that line up with the
FM-1 side of #1273: MOD_START, TRANSPORT, PROJECT, BP_MASK, SAVE, EXIT, DROP, RING_RESET.

Reading is refused while the caller says a file session or native SAVE is in progress:
7D shares the USB MIDI port with the Novation file service. Nothing here writes to the
Rhythm, its card or its memory.

    python3 tools/rhythm_dock_log.py --decode dump.bin       # 272 bytes read from 0x3E00
    python3 tools/rhythm_dock_log.py --port "Circuit Rhythm"  # live, needs: pip install mido python-rtmidi

Only use --port with the Rhythm idle on USB: no file session, no SAVE, no other app on the port.
"""
import argparse
import json
import struct
import sys

BASE = 0x3E00
MAGIC = BASE + 1
SLOTS = 32
SIZE = 16 + SLOTS * 8            # header + entries
FRAME_HZ = 94.0                  # the host's LED frame rate (grid.c HOLD_FRAMES)
PREFIX = [0xF0, 0x00, 0x20, 0x29, 0x00, 0x60, 0x7D]
MODULES = {2: "Buddy Grid", 8: "Blunt"}
# The FM-1 trace (#1273, web/dock-diagnostics.js) numbers its kinds; these are the matching ones.
FM1_KIND = {"PROJECT": 4, "BP_MASK": 5, "TRANSPORT": 6}


def read_request(address):
    """SysEx 7D request for the 32 bytes at address (32-byte aligned, ITCM 0x100..0x3FFF)."""
    if address % 32 or not 0x100 <= address < 0x4000:
        raise ValueError("7D serves 32-byte aligned ITCM 0x100..0x3FFF only")
    return bytes(PREFIX + [(address >> s) & 0x7F for s in (28, 21, 14, 7, 0)] + [0xF7])


def parse_reply(frame, address):
    """The 32 bytes of a 7D reply for address; ValueError on a refusal or a malformed reply."""
    frame = bytes(frame)
    head = bytes(PREFIX + [(address >> s) & 0x7F for s in (28, 21, 14, 7, 0)])
    if frame[:12] != head or frame[-1:] != b"\xF7":
        raise ValueError("not the 7D reply for this address")
    if len(frame) == 13:
        raise ValueError("7D refused (ITCM unavailable or address outside the module area)")
    nib = frame[12:-1]
    if len(nib) != 64 or max(nib) > 15:
        raise ValueError("malformed 7D reply")
    return bytes(nib[i] << 4 | nib[i + 1] for i in range(0, 64, 2))


def header(blob):
    magic, seq, last, frame = struct.unpack_from("<4I", blob)
    return {"valid": magic == MAGIC, "seq": seq, "last": last, "frame": frame}


def entries(blob):
    """Entries still in the ring, oldest first: (seq, frame, started, state)."""
    h = header(blob)
    if not h["valid"]:
        return []
    out = []
    for n in range(max(0, h["seq"] - SLOTS), h["seq"]):
        frame, state = struct.unpack_from("<2I", blob, 16 + 8 * (n % SLOTS))
        out.append((n, frame & 0x7FFFFFFF, bool(frame >> 31), state))
    return out


def project(byte):
    return None if not byte & 128 else {"slot": byte & 63, "parity": byte >> 6 & 1}


def decode(blob, since=None, previous_state=None):
    """Named events from a ring image. since: the seq after the last entry already
    decoded (events before it are skipped; a gap past the ring's reach becomes DROP).
    previous_state: the state word of the entry before `since`, for diffs."""
    h = header(blob)
    events = []
    if not h["valid"]:
        return events, {"seq": since, "state": previous_state}
    if since is not None and h["seq"] < since:
        events.append({"event": "RING_RESET", "seq": 0})
        since, previous_state = None, None
    rows = entries(blob)
    first = rows[0][0] if rows else h["seq"]
    if since is not None and first > since:
        events.append({"event": "DROP", "lost": first - since, "seq": since})
    elif since is None and first > 0:
        events.append({"event": "DROP", "lost": first, "seq": 0})
    # A state is only an edge when the entry before it is known and adjacent: after a DROP,
    # a reset or on a first read, the first retained entry is a baseline observation.
    prev = None if (since is not None and first > since) else previous_state
    for n, frame, started, state in rows:
        if since is not None and n < since:
            prev = state
            continue
        t = {"seq": n, "frame": frame, "t": round(frame / FRAME_HZ, 3), "baseline": prev is None}
        b = [state >> 8 * k & 255 for k in range(4)]
        p = None if prev is None else [prev >> 8 * k & 255 for k in range(4)]
        if n == 0:
            events.append(dict(t, event="RING_RESET"))
        if started or p is None or b[0] != p[0]:
            events.append(dict(t, event="MOD_START", module=b[0], name=MODULES.get(b[0], "unknown")))
        flags = 0 if p is None else p[1]
        if p is None or (b[1] ^ flags) & 1:
            events.append(dict(t, event="TRANSPORT", running=bool(b[1] & 1)))
        if (b[1] ^ flags) & 4:
            # Buddy Grid's exit request, sampled before queued edits drain and AF 4B 01 is sent.
            # Cleared also means cancelled, failed or a module restart: never a native SAVE result.
            events.append(dict(t, event="SAVE", phase="exit request set" if b[1] & 4 else "exit request cleared"))
        if (b[1] ^ flags) & 2:
            events.append(dict(t, event="EXIT", phase="exit request set" if b[1] & 2 else "exit request cleared"))
        if p is None or b[2] != p[2]:
            events.append(dict(t, event="PROJECT", project=project(b[2])))
        if p is None or b[3] != p[3]:
            events.append(dict(t, event="BP_MASK", mask=b[3], tracks=[i + 1 for i in range(8) if b[3] >> i & 1]))
        prev = state
    for e in events:
        if e["event"] in FM1_KIND:
            e["fm1_kind"] = FM1_KIND[e["event"]]
    return events, {"seq": h["seq"], "state": prev}


class Reader:
    """Polls the ring over a SysEx link. send(bytes) -> list of SysEx frames received.
    busy() -> True while a file session or native SAVE is in progress: no read then."""

    def __init__(self, send, busy=lambda: False):
        self.send, self.busy = send, busy
        self.cursor = {"seq": None, "state": None}

    def chunk(self, address):
        replies = [f for f in self.send(read_request(address)) if bytes(f[:7]) == bytes(PREFIX)]
        if len(replies) != 1:
            raise ValueError("missing or ambiguous 7D reply")
        return parse_reply(replies[0], address)

    def image(self, tries=3):
        """A consistent ring image: the header is read again after the entries and must match."""
        for _ in range(tries):
            if self.busy():
                raise RuntimeError("file session or SAVE in progress: not reading the dock log")
            blob = b"".join(self.chunk(BASE + 32 * i) for i in range((SIZE + 31) // 32))[:SIZE]
            again = self.chunk(BASE)
            if header(again)["seq"] == header(blob)["seq"]:
                return blob
        raise ValueError("dock log kept changing while being read")

    def poll(self):
        events, self.cursor = decode(self.image(), self.cursor["seq"], self.cursor["state"])
        return events


def port_link(name, timeout=1.0):
    """send() over a MIDI port pair whose names contain `name` (mido + python-rtmidi)."""
    import time
    import mido
    out = mido.open_output(next(n for n in mido.get_output_names() if name in n))
    inp = mido.open_input(next(n for n in mido.get_input_names() if name in n))

    def send(request):
        for _ in inp.iter_pending():
            pass
        out.send(mido.Message("sysex", data=list(request[1:-1])))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for m in inp.iter_pending():
                if m.type == "sysex" and list(m.data[:6]) == PREFIX[1:]:
                    return [[0xF0, *m.data, 0xF7]]
            time.sleep(0.005)
        return []
    return send


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--decode", help="raw 272-byte image of ITCM 0x3E00")
    src.add_argument("--port", help="read live over the MIDI port whose name contains this")
    ap.add_argument("--save", help="with --port, also write the raw image here")
    args = ap.parse_args()
    if args.port:
        blob = Reader(port_link(args.port)).image()
        if args.save:
            open(args.save, "wb").write(blob)
    else:
        blob = open(args.decode, "rb").read()
    if len(blob) < SIZE:
        sys.exit(f"need {SIZE} bytes")
    if not header(blob)["valid"]:
        sys.exit("no dock log: Buddy Grid or Blunt hasn't run since the last boot or card install")
    events, _ = decode(blob)
    for e in events:
        print(json.dumps(e))


if __name__ == "__main__":
    main()
