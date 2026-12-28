"""A Circuit Rhythm stand-in for linked route tests (docs/LINKED_ROUTE_TESTS.md).

The shipped Buddy Grid module (rhythm-companion/02cbgrid.mod) runs in Unicorn as
the Arrhythmia ABI-4 host would run it. Around it, a thin model of the host
answers what the bridge asks over MIDI:

- Novation settings query (F0 00 20 29 01 63 49): track channels and the pack
- Arrhythmia SDK (F0 00 20 29 00 60 ..): 7F status, 7D memory read (module
  ITCM 0x100..0x3FFF only), 00 stop, 04 image write (stops the module), 05
  restart (checks the image CRC, then re-runs the module's init from its own
  memory), 06 picker (00 open with no module running, 01 p pad, 02 cancel, 7F
  status; each replies with the picker status). The 00, 06, 7D and 7F replies
  follow the firmware's patches/src/devkit_abi3.c at SDK 9f4a5e2
- the pattern mailbox: reads answer with an empty project; writes are recorded
- the stock project state Buddy Grid reads for the applied-project beacon (AF 67):
  apply_project() lays out the 7474 RAM chain found on the Renode bench (#520)
- card files (F0 00 20 29 01 63 03 ..) are answered by tools/rhythm_card.py's
  synthetic card, which tests/linked/chain.py puts in front of this model

The SDK model follows web/jacquard-record.js and the pinned SDK's loader, not
the real 7474 host: only the Renode bench (#542) checks that.
"""
import struct
import zlib

try:
    from tools.unicorn_grid_host import HOST_TABLE as HOST, IMAGE, LEDS, REGION, ModuleCpu  # noqa: F401
except ImportError:
    from unicorn_grid_host import HOST_TABLE as HOST, IMAGE, LEDS, REGION, ModuleCpu  # noqa: F401

SDK = (0x00, 0x20, 0x29, 0x00, 0x60)
FILES = (0x00, 0x20, 0x29, 0x01, 0x63)
ITCM_END = 0x4000   # module RAM and code: 7D reads only 0x100..ITCM_END
STATUS = 0x3D0
STUBS = 0x08070000
DISP_PTR = 0x20006EEC         # stock 7474: the note router root Arrhythmia's tm_attach starts from
TM_BLOCK = 0x2004F440         # Arrhythmia 0.3.3 track-modes runtime block ('TMRT')
LIT = (55, 150, 215)  # a drawn note in a synth slot's Note view


def pad_map(image):
    """Where each pad's R, G and B sit in the host's LED buffer: the table a module carries.
    It is the panel's layout, the same for every module, so one without it in its image
    (08blunt.mod builds its own in RAM) uses Buddy Grid's."""
    at = image.find(bytes.fromhex("25262718"))
    return image[at:at + 96] if at >= 0 else pad_map(IMAGE.read_bytes())


class RhythmStandin:
    def __init__(self, image=None, pack=7, channels=tuple(range(8)), track8_module=None):
        from unicorn import UC_HOOK_CODE
        self.host = ModuleCpu()
        self.regs = self.host.args
        self.image = bytes(image or IMAGE.read_bytes())
        self.pack, self.channels = pack, channels
        # An Arrhythmia engine the pack publishes on Track 8 ("formant"), as the card's
        # engine status reports it; None for a pack without one.
        self.track8_module = track8_module
        self.cpu = cpu = self.host.cpu
        cpu.mem_map(HOST & ~0xFFF, 0x1000)
        cpu.mem_map(STUBS, 0x1000)
        self.applies = 0
        # ABI-4 host words: 4 note_port, 5 param, 6 ui (0: native panel elsewhere), 7 MIDI out.
        cpu.mem_write(HOST, struct.pack("<8I", 0x31485243, 4, 0, 0, STUBS + 0x101, STUBS + 0x201,
                                        STUBS + 0x301, STUBS + 1))
        for at in (0, 0x100, 0x200):
            cpu.mem_write(STUBS + at, bytes.fromhex("01207047"))  # return 1 (queued)
        cpu.mem_write(STUBS + 0x300, bytes.fromhex("00207047"))   # return 0
        self.out, self.notes, self.params = [], [], []
        cpu.hook_add(UC_HOOK_CODE, lambda arm, *_: self.out.append(arm.reg_read(self.regs[0])),
                     begin=STUBS, end=STUBS)
        cpu.hook_add(UC_HOOK_CODE, lambda arm, *_: self.notes.append(tuple(arm.reg_read(r) for r in self.regs[:3])),
                     begin=STUBS + 0x100, end=STUBS + 0x100)
        cpu.hook_add(UC_HOOK_CODE, lambda arm, *_: self.params.append(tuple(arm.reg_read(r) for r in self.regs[:3])),
                     begin=STUBS + 0x200, end=STUBS + 0x200)
        cpu.mem_write(REGION, self.image)
        self.header = struct.unpack_from("<7I", self.image)
        self.pad_map = pad_map(self.image)
        self.queue = REGION + len(self.image)
        self.frame_no = 0
        self.running = False
        self.restarts = 0
        self.pattern_writes = []
        self.rows = {}               # native pattern rows by track, as last written
        self.ends = {}               # native pattern end step by track (31: two bars); 15 if unset
        self.received = []          # channel messages the bridge sent the Rhythm
        # Stock Program Change Rx (Setup pad 29, on by default): channel 16 Program
        # Change 0-63 loads that project at once (Novation's programmer's reference).
        # program_change_echo: also send it back, as Program Change Tx might.
        self.program_change_rx, self.program_change_echo = True, False
        # The Renode 7474 bench (2026-12-25): every Program Change moves the load count,
        # but a load the Rhythm rejects leaves the slot word (and the project) as it was.
        # False models a rejected load.
        self.load_accepted = True
        self.slot = None
        self.slot_buffers = [0, 0]
        self.start()

    def apply_project(self, slot):
        """The Rhythm finishes loading project slot (0-63): what Buddy Grid reads on 7474
        (docs/LINKED_ROUTE_TESTS.md). A same-slot reload counts as a new load."""
        a, b, c, ctrl, obj = 0x20010000, 0x20010040, 0x20010080, 0x20010100, 0x20010200
        self.applies += 1
        self.slot = slot
        # Model the two observer halves separately, including an inactive
        # slot word that can remain stale (stock 7474 receipt, #1269).
        selected = (self.applies - 1) & 1
        self.slot_buffers[selected] = slot
        w = lambda at, *words: self.cpu.mem_write(at, struct.pack(f"<{len(words)}I", *words))
        w(DISP_PTR, a)
        w(a, b)
        w(b + 0x38, c)
        w(c, ctrl + 4)
        w(ctrl, 0x08066F64)                     # the project controller's vtable
        w(ctrl + 0x44, obj)
        first, second = 0x20010400, 0x20010500
        w(obj + 4, 5 | (selected << 11))
        w(obj + 12, first, second)
        w(first + 44, self.slot_buffers[0])
        w(second + 44, self.slot_buffers[1])
        w(obj + 0x44, self.slot_buffers[0])   # old fixed observer word
        w(TM_BLOCK, 0x54524D54, ctrl, 0, self.applies)

    # --- the module -------------------------------------------------------------
    def call(self, entry, *args):
        return self.host.call(entry, *args, count=200000)

    def start(self):
        self.header = struct.unpack_from("<7I", bytes(self.cpu.mem_read(REGION, 28)))
        self.call(self.header[3])
        self.running = True

    def frame(self):
        """One host frame (about 10.6 ms at 94 Hz): the module's MIDI out, as messages."""
        if self.running:
            # The real host stops invoking the module when Frame returns zero.
            # Save/Projects exits otherwise repeat every simulated frame.
            self.running = bool(self.call(self.header[4], self.frame_no))
            self.frame_no += 1
            if self.running:
                self.serve_mailbox()
        return self.take_midi()

    def clock(self, event, pos=0, bpm=120):
        """event 1 Start, 2 pulse at pos (0-95 in a bar), 3 Stop."""
        if self.running:
            self.call(self.header[6], event, pos, bpm)
        return self.take_midi()

    def button(self, index, down=True):
        """A Rhythm button (8 Sample, 9 Note, 13 Patterns, 19 Down, 20 Up, 0-7 numbers)."""
        if self.running:
            self.call(self.header[5], 2, index, int(down))
        return self.take_midi()

    def pad(self, index, velocity=96):
        """Press (velocity > 0) or release a pad, 0-31 from the top left."""
        if self.running:
            self.call(self.header[5], 1, index, 256 + 2 * velocity if velocity else 0)
        return self.take_midi()

    def knob(self, index, delta):
        """A relative turn of a Rhythm macro knob (1 Start, 3 Length), as the host
        reports it: the module reads the low 16 bits as signed."""
        if self.running:
            self.call(self.header[5], 5, index, delta & 0xFFFF)
        return self.take_midi()

    def tap(self, index):
        return self.button(index, True) + self.button(index, False)

    def take_midi(self):
        words, self.out = self.out, []
        return [[w & 0xFF, (w >> 8) & 0x7F, (w >> 16) & 0x7F] for w in words]

    def serve_mailbox(self):
        word, = struct.unpack("<I", self.cpu.mem_read(0x3F4, 4))
        if word >> 24 != 0x50:
            return
        op, n, seq = self.cpu.mem_read(self.queue + 4, 3)
        for i in range(n):
            entry = self.queue + 16 + i * 328
            track = self.cpu.mem_read(entry, 1)[0]
            if op == 1:   # read: the track's native pattern, steps 1-16; empty until written
                row = self.rows.get(track, bytes(160))
                self.cpu.mem_write(self.queue + 8, struct.pack("<I", 19))
                end = self.ends.get(track, 15)                # start step 0 in the high byte
                self.cpu.mem_write(entry + 4, struct.pack("<HH", end, end))
                self.cpu.mem_write(entry + 8, row + row)      # old and new steps, as the host fills both
            elif op == 2:
                row = bytes(self.cpu.mem_read(entry + 168, 160))
                self.rows[track] = row
                self.pattern_writes.append((track, row))
        self.cpu.mem_write(0x3F4, struct.pack("<I", (0x44 << 24) | (seq << 16) | 1))

    # --- what the bridge sees ----------------------------------------------------
    def status(self):
        tag, gen, pattern, capture, result, base, page, safe, running, pulse = struct.unpack(
            "<2I8B", bytes(self.cpu.mem_read(STATUS, 16)))
        return {"tag": tag, "gen": gen, "pattern": pattern, "capture": capture, "result": result,
                "base": base, "page": page, "safe": safe, "running": running, "pulse": pulse}

    def led(self, p):
        """A pad's RGB light."""
        leds = self.cpu.mem_read(LEDS, 224)
        return tuple(leds[self.pad_map[3 * p + k]] for k in range(3))

    def receive(self, msg):
        """A message from the bridge. Returns the Rhythm's replies, as messages."""
        msg = list(msg)
        if msg[0] != 0xF0:
            self.received.append(msg)
            if msg[0] == 0xCF and len(msg) > 1 and msg[1] < 64 and self.program_change_rx:
                self.apply_project(msg[1] if self.load_accepted or self.slot is None else self.slot)
                return [[0xCF, msg[1]]] if self.program_change_echo else []
            return []
        return sdk_answer(self, msg, self.channels, self.pack)



def sdk_answer(model, msg, channels, pack):
    """The host's SysEx replies to one bridge message, for any model of the host
    that runs the module in Unicorn: this stand-in, and the song simulator's
    rehearsal module (tools/native_grid.py). The model provides cpu, image (the
    pinned bytes), running (the module is in front), restarts and start() (run
    the module's init from its own memory)."""
    body = list(msg)[1:-1]
    if tuple(body[:5]) == FILES and body[5:6] == [0x49]:
        reply = [0xF0, *FILES, 0x09, *channels] + [0] * 10
        reply[25:] = [pack, 0xF7]
        return [reply]
    if tuple(body[:5]) != SDK or len(body) < 6:
        return []
    cmd, rest = body[5], body[6:]
    if cmd == 0x7F:
        return [sdk_reply(0x7F, active(model))]
    if cmd == 0x10 and rest == [0x0B]:   # card engine status
        engine = getattr(model, "track8_module", None)
        return [engine_status(engine, pack)] if engine else []
    if cmd == 0x7D and len(rest) == 5:   # read 32 bytes at a 5x7-bit address
        address = 0
        for digit in rest:
            address = address << 7 | digit
        if not 0x100 <= address <= ITCM_END - 32:   # the firmware's allow-list: module ITCM only
            return [sdk_reply(0x7D, rest)]          # refused: the address back, no data
        data = bytes(model.cpu.mem_read(address, 32))
        return [sdk_reply(0x7D, [*rest, *[n for b in data for n in (b >> 4, b & 15)]])]
    if cmd == 0x00:   # stop the module; the firmware sends no reply
        model.running = False
        return []
    if cmd == 0x04 and len(rest) >= 3:   # write into the module image; the uploader stops the module first
        model.running = False
        offset, nibbles = rest[1] << 7 | rest[2], rest[3:]
        data = bytes(nibbles[i] << 4 | nibbles[i + 1] for i in range(0, len(nibbles) - 1, 2))
        if offset + len(data) > len(model.image):
            return []
        model.cpu.mem_write(REGION + offset, data)
        return []
    if cmd == 0x05:   # restart: the loader's checks, then the module's own init
        image = bytearray(model.cpu.mem_read(REGION, len(model.image)))
        magic, size, crc = struct.unpack_from("<3I", image)
        image[8:12] = bytes(4)
        if magic == 0x324D5243 and size == len(model.image) and zlib.crc32(image) == crc:
            model.restarts += 1
            model.start()
        return [sdk_reply(0x7F, active(model))]
    if cmd == 0x06:   # the module picker, driven like the gesture and its pads
        if rest not in ([0], [2], [0x7F]) and not (len(rest) == 2 and rest[0] == 1):
            return []
        if rest == [0] and not model.running:
            model.picker = True                     # 06 00 opens it, only with no module running
        elif rest[0] == 1 and getattr(model, "picker", False):
            model.picker = False                    # 06 01 p: a pad loads the card's module
            model.cpu.mem_write(REGION, model.image)
            model.start()
        elif rest == [2]:
            model.picker = False
        picking = getattr(model, "picker", False)
        # 06 <phase> <mode> <fresh> <count> <pick> <result> <bad>: phase 2 choosing, mode 4 the picker.
        return [sdk_reply(0x06, [2 if picking else 0, 4 if picking else active(model)[0], 0, int(picking), 0, int(picking), 0])]
    return []


def engine_status(name, pack):
    """The card's engine status, SDK layout 5 (as tests/engines/formant-live.mjs
    builds it): a loaded, stable engine NAME for PACK, with matching candidate and
    resident CRCs. Struct words travel as five big-endian 7-bit digits."""
    reply = [0] * 253
    reply[:11] = [0xF0, *SDK, 0x10, 0x0B, 69, 5, 29]
    kind, crc = {"formant": (6, 0xE5973C87), "rings": (5, 0x763198EF),
                 "303": (3, 0x1441440D), "fm": (1, 0xC1AEC46D), "samples": (0, 0)}[name]
    reply[151], reply[154], reply[241], reply[252] = kind, 3 if kind else 0, 1, 0xF7
    b = bytearray(48)
    b[0:4] = b"EOP1"
    b[8], b[9], b[16], b[17] = int(bool(kind)), kind, pack, kind
    b[12:16] = b[20:24] = struct.pack("<I", crc)
    if kind:
        b[40:40 + len(name)] = name.encode()
    for i in range(12):
        w, = struct.unpack_from("<I", b, 4 * i)
        for j in range(5):
            reply[11 + 5 * i + j] = (w >> (28 - 7 * j)) & 127
    return reply


def active(model):
    """The 7F status data: mode, 1 | owned << 1, cursor (5 digits), frames (4
    digits), mod_check (send_status in the firmware's devkit_abi3.c)."""
    a = [0, 1] + [0] * 10
    if model.running:
        a[0], a[1], a[11] = 3, 3, 1   # a module in front that owns the controls, and its image checks out
    return a


def sdk_reply(cmd, data):
    return [0xF0, *SDK, cmd, *data, 0xF7]
