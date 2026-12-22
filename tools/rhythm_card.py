"""A synthetic Circuit Rhythm card behind Novation's file SysEx, for the linked
route tests (docs/LINKED_ROUTE_TESTS.md).

The bridge reads the followed project and its samples with the requests in
web/rhythm-sample.js (layout after github.com/ZuluPro/companion). This model
answers them from memory, never from a real card:

- 40 begin a file session (answer 04), 41 end it
- 0B directory: 0B header with the entry count, then a 0C row per entry
  (type 2 packs, 3 projects, 5 samples in a pack)
- 01 read one file: 01 size, 02 data packets (7-bit packed, counted from one),
  03 the CRC-32 of the whole file

A read of a missing file answers with size 0, which the bridge refuses.
Every request that would change the card is recorded in `writes` and not
answered, so a test can assert that nothing tried to write. With
`accept_writes` set, a sample write is acknowledged step by step as the real
file service does (firmware/resample-card-save.h): 01 header (flag 1, the size),
02 data packets, 03 the CRC, 07 the name; each answered 04 with its counter and
file. A bad size or CRC refuses the transfer rather than committing it.
The fixture commits only verified bytes at rename (`written` keeps
(slot, name, ok)); physical in-place interruption behavior is unverified.
"""
import struct
import zlib

FILE = (0x00, 0x20, 0x29, 0x01, 0x63, 0x03)
PROJECT_SIZE = 0x29484
SLOTS_AT, VOLUME_AT, TRACK_STRIDE = 0x28CEC, 0x28D30, 41
TUNE_AT = 0x28D20                  # each track's Tune, then Start (web/rhythm-kit.js)
CHUNK = 7 * 16      # file bytes per data packet


def wav(pcm, rate=44100):
    """A mono 16-bit WAV, as tests/linked/bridge-harness.mjs used to build it."""
    data = struct.pack(f"<{len(pcm)}h", *pcm)
    return (b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
            + b"data" + struct.pack("<I", len(data)) + data)


def project(name="", slots=(), volumes=(), tunes=(), starts=()):
    """A native user project file: the RUSE header, its name, eight sample
    slots and each track's saved level, Tune and Start."""
    image = bytearray(PROJECT_SIZE)
    image[0:4] = b"RUSE"
    image[4:8] = struct.pack("<I", PROJECT_SIZE)   # the file's own length, which the FM-1's direct read checks
    raw = name.encode()[:31]
    image[16:16 + len(raw)] = raw
    for i, slot in enumerate(slots):
        image[SLOTS_AT + i] = slot
    # Omitted synthetic levels use the default; explicitly supplied zero stays zero.
    for i in range(8):
        image[VOLUME_AT + TRACK_STRIDE * i] = 100
    for i, level in enumerate(volumes):
        image[VOLUME_AT + TRACK_STRIDE * i] = level
    for i, tune in enumerate(tunes):
        image[TUNE_AT + TRACK_STRIDE * i] = tune
    for i, start in enumerate(starts):
        image[TUNE_AT + 1 + TRACK_STRIDE * i] = start
    return bytes(image)


class SyntheticCard:
    """One pack's files. fixture: {name, slots, volumes, samples: [{id, name,
    rate, pcm}]}, the format the linked tests already use; it becomes project
    slot `project` of pack `pack`."""

    def __init__(self, fixture=None, pack=7, project_slot=5, pack_name="Linked Pack"):
        fixture = fixture or {}
        self.pack = pack
        self.packs = {pack: pack_name}
        self.projects = {project_slot: (fixture.get("name") or "Project",
                                        project(fixture.get("name", ""), fixture.get("slots", ()),
                                                fixture.get("volumes", ()), fixture.get("tunes", ()),
                                                fixture.get("starts", ())))}
        self.samples = {s["id"]: (s["name"], wav(s["pcm"], s.get("rate", 44100)))
                        for s in fixture.get("samples", ())}
        self.reads, self.writes = [], []
        self.bad_crc = set()     # (kind, pack, slot) whose read ends with a wrong CRC
        self.session = False
        self.accept_writes = False
        self.written = []        # (slot, name, size and CRC matched) for each write this card took
        self._upload = None

    @staticmethod
    def _valid_upload(up):
        return len(up["data"]) == up["size"] and up["crc"] == zlib.crc32(up["data"])

    def _write(self, cmd, body):
        """A write step, when writes are accepted: its 04 answer, or None if it isn't one."""
        if cmd == 0x01 and len(body) >= 20 and body[11] == 1:
            ident = body[8:11]
            size = sum(d << (28 - 4 * i) for i, d in enumerate(body[12:20]))
            self._upload = {"ident": ident, "size": size, "data": bytearray(), "crc": None}
            return [reply(0x04, digits(0) + ident)]
        up = self._upload
        if up and cmd == 0x02 and body[8:11] == up["ident"]:
            up["data"] += unpack7(body[11:])
            return [reply(0x04, body[:8] + up["ident"])]
        if up and cmd == 0x03 and body[8:11] == up["ident"]:
            up["crc"] = sum(d << (28 - 4 * i) for i, d in enumerate(body[11:19]))
            if not self._valid_upload(up):
                self._upload = None
                return [reply(0x05, body[:8] + up["ident"] + [9])]
            return [reply(0x04, body[:8] + up["ident"])]
        if up and cmd == 0x07 and body[:3] == up["ident"]:
            kind, pack, slot = up["ident"]
            name = bytes(body[3:]).decode(errors="replace")
            self._upload = None
            if kind != 5 or pack != self.pack or not self._valid_upload(up):
                return [reply(0x05, digits(0) + up["ident"] + [9])]
            self.samples[slot] = (name, bytes(up["data"]))
            self.written.append((slot, name, True))
            return [reply(0x04, [])]
        return None

    def entries(self, kind, pack):
        if kind == 2:
            return sorted(self.packs.items())
        if pack != self.pack:
            return []
        if kind == 3:
            return sorted((slot, name) for slot, (name, _) in self.projects.items())
        if kind == 5:
            return sorted((slot, name) for slot, (name, _) in self.samples.items())
        return []

    def file(self, kind, pack, slot):
        if pack != self.pack:
            return None
        table = self.projects if kind == 3 else self.samples if kind == 5 else {}
        return table.get(slot, (None, None))[1]

    def answer(self, msg):
        """The Rhythm's replies to one message, or None if it isn't a file request."""
        msg = list(msg)
        if tuple(msg[1:7]) != FILE or msg[-1] != 0xF7 or len(msg) < 9:
            return None
        cmd, body = msg[7], msg[8:-1]
        if cmd == 0x40:
            self._upload = None
            self.session = True
            return [reply(0x04, [0] * 12)]
        if cmd == 0x41:
            self._upload = None
            self.session = False
            return []
        if not self.session:
            return []
        if cmd == 0x0B and body:
            kind = body[0]
            pack = body[1] if kind != 2 and len(body) > 1 else None
            rows = self.entries(kind, pack)
            if kind == 2:
                out = [reply(0x0B, [kind, len(rows)])]
                out += [reply(0x0C, [kind, slot, *name.encode()]) for slot, name in rows]
            else:
                out = [reply(0x0B, [kind, pack, len(rows) & 127, len(rows) >> 7])]
                out += [reply(0x0C, [kind, pack, slot, *name.encode()]) for slot, name in rows]
            return out
        if cmd == 0x01 and len(body) >= 12 and not (len(body) >= 20 and body[11] == 1):   # (flag 1: a write)
            kind, pack, slot = body[8:11]
            self.reads.append((kind, pack, slot))
            data = self.file(kind, pack, slot) or b""
            ident = [kind, pack, slot]
            out = [reply(0x01, [0] * 8 + ident + [1] + digits(len(data)))]
            if not data:
                return out
            count = 0
            for at in range(0, len(data), CHUNK):
                count += 1
                out.append(reply(0x02, digits(count) + ident + pack7(data[at:at + CHUNK])))
            crc = zlib.crc32(data) ^ (1 if tuple(ident) in self.bad_crc else 0)
            out.append(reply(0x03, digits(count + 1) + ident + digits(crc)))
            return out
        self.writes.append(msg)
        if self.accept_writes:
            return self._write(cmd, body) or []
        return []


def reply(cmd, data):
    return [0xF0, *FILE, cmd, *data, 0xF7]


def digits(n):
    """Eight big-endian nibbles."""
    return [(n >> (28 - 4 * i)) & 15 for i in range(8)]


def unpack7(data):
    """pack7 undone: each group's top-bits byte, then up to seven low-7-bit bytes."""
    out = bytearray()
    for at in range(0, len(data), 8):
        group = data[at:at + 8]
        out.extend(b | (((group[0] >> j) & 1) << 7) for j, b in enumerate(group[1:]))
    return bytes(out)


def pack7(data):
    """Each 7 bytes as a byte of their top bits, then their low 7 bits."""
    out = []
    for at in range(0, len(data), 7):
        group = data[at:at + 7]
        out.append(sum((b >> 7) << j for j, b in enumerate(group)))
        out.extend(b & 127 for b in group)
    return out
