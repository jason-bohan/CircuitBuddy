"""Local ABI-4 rehearsal host for the single shipped Buddy Grid Thumb module."""
import hashlib
import struct
import time
import zlib
from pathlib import Path

IMAGE = Path(__file__).resolve().parents[1] / "rhythm-companion/02cbgrid.mod"
IMAGE_SHA256 = "05bc614495876bd868e57d2fe9950cc72438a6cd610e21b8864b9699c009737e"
REGION = 0x400
LEDS = 0x8000


def valid_wts_notes(notes, length, track7_has_steps):
    """Simulator-only phrase, constrained by the pinned guest's roll storage."""
    def integer(value, lo, hi):
        return type(value) is int and lo <= value <= hi
    if not isinstance(notes, list) or len(notes) > 64:
        return False
    if notes and (length != 16 or track7_has_steps):
        return False
    counts = [0]*16
    keys = set()
    for note in notes:
        if (not isinstance(note, list) or len(note) not in (4, 5)
                or not all(integer(v, lo, hi) for v, (lo, hi) in
                           zip(note, ((0,15),(29,103),(1,127),(1,96),(0,127))))):
            return False
        step, pitch = note[:2]
        counts[step] += 1
        if counts[step] > 4 or (step,pitch) in keys:
            return False
        keys.add((step,pitch))
    return True


def draft_song(draft):
    """Validate the disposable browser draft before constructing a fresh guest."""
    if not isinstance(draft, dict) or set(draft) != {"length", "bpm", "rows", "wts"}:
        raise ValueError("Invalid native draft")
    length, bpm, rows, wts = (draft[k] for k in ("length", "bpm", "rows", "wts"))
    def integer(value, lo, hi):
        return type(value) is int and lo <= value <= hi
    if (type(length) is not int or length not in (8, 16, 24, 32) or not integer(bpm, 40, 240)
            or not isinstance(rows, list) or len(rows) != 8
            or not all(isinstance(row, list) and len(row) == length
                       and all(integer(v, 0, 127) for v in row) for row in rows)
            or not isinstance(wts, list) or len(wts) > 64):
        raise ValueError("Invalid native draft rows")
    if not valid_wts_notes(wts, length, any(rows[6])):
        raise ValueError("Invalid native draft WTS notes or conflicting Track 7")
    steps = [{"on":False,"velocity":96} for _ in range(8*64)]
    for track,row in enumerate(rows):
        for step,v in enumerate(row):
            if v:
                steps[track*64+step]={"on":True,"velocity":v}
    return {"patternLength":length,"bpm":bpm,"steps":steps,"_draftWts":wts}


class NativeGrid:
    def __init__(self, song, revision):
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
        from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                                       UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)
        image = IMAGE.read_bytes()
        if hashlib.sha256(image).hexdigest() != IMAGE_SHA256:
            raise ValueError("Unexpected Buddy Grid image; verify its ABI before updating the host")
        if song["patternLength"] > 32:
            raise ValueError("This rehearsal supports one native 32-step pattern per drum lane")
        self.args = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]
        self.sp, self.lr, self.pc = UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
        self.cpu = cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.init, self.frame, self.event, self.clock = struct.unpack_from("<4I", image, 12)
        # The pinned image contains the pad RGB channel table followed by the
        # eight number-key channels. These are LED addresses, not a palette.
        offset = image.index(bytes.fromhex("25262718"))
        self.channels = image[offset:offset+104]
        cpu.mem_map(0, 0x10000)
        cpu.mem_map(0x0806a000, 0x1000)
        cpu.mem_map(0x08070000, 0x1000)
        cpu.mem_map(0x20000000, 0x50000)   # stock SRAM, empty: Buddy Grid names no project
        cpu.mem_write(REGION, image)
        self.image, self.running, self.restarts = image, True, 0
        # ABI entry 4: note_port. Entry 7: outgoing MIDI. The remaining optional
        # services stay absent and are checked by the module.
        cpu.mem_write(0x0806a570, struct.pack("<8I", 0x31485243, 4, 0, 0, 0x08070001, 0, 0, 0x08070005))
        cpu.mem_write(0x08070000, bytes.fromhex("0120704701207047"))
        self.midi, self.notes, self.edits = [], [], []
        def output(arm, address, size, user_data):
            if address == 0x08070004:
                self.midi.append(arm.reg_read(self.args[0]))
            elif address == 0x08070000:
                self.notes.append([arm.reg_read(r) for r in self.args[:3]])
        cpu.hook_add(UC_HOOK_CODE, output, begin=0x08070000, end=0x08070007)
        self.mail = REGION + len(image)
        self.rows = [bytearray(160) for _ in range(8)]
        self.length, self.bpm, self.revision = song["patternLength"], song["bpm"], revision
        for track, row in enumerate(self.rows):
            for step in range(self.length):
                hit = song["steps"][64*track+step]
                if hit["on"] and not hit.get("muted"):
                    row[5*step:5*step+5] = bytes([72, 1, hit["velocity"], 7, 0])
        wts = song.get("_draftWts", song.get("simNativeWts", []))
        if not valid_wts_notes(wts, self.length,
                               any(hit["on"] for hit in song["steps"][6*64:7*64])):
            raise ValueError("Invalid saved native WTS phrase or conflicting Track 7")
        if wts:
            self._seed_wts(wts)
        self.frame_no = 0
        self.exited = False
        self._call(self.init)
        for _ in range(16):
            self._frame()
        self.last_time = time.monotonic()

    def _seed_wts(self, notes):
        # Seed only the disposable rehearsal's ABI pattern row and the pinned
        # module's documented mutable config. Mode 5 loads the chord/gate
        # tables without selecting an engine or importing/writing a project.
        row = self.rows[6]
        for i, marker in enumerate((74,81,55,49)):
            row[(16+i)*5] = marker
        image = bytearray(self.image)
        struct.pack_into("<I",image,0x28,self.revision)
        image[0x2c:0x30] = bytes([0,5,60,0])
        counts = [0]*16
        for note in notes:
            step,pitch,velocity,gate = note[:4]
            index = counts[step]
            counts[step] += 1
            if index == 0:
                row[5*step:5*step+5] = bytes([pitch+12,1,velocity,7,0])
                row[(16+step)*5+2] = gate
            else:
                offset = step*3+index-1
                image[0x68+offset] = pitch
                image[0xa0+offset] = gate
        image[8:12] = bytes(4)
        struct.pack_into("<I",image,8,zlib.crc32(image))
        self.cpu.mem_write(REGION,bytes(image))

    def _call(self, entry, *args):
        cpu = self.cpu
        cpu.reg_write(self.sp, 0xf000)
        cpu.reg_write(self.lr, 0x9001)
        for reg, value in zip(self.args, (LEDS, *args)):
            cpu.reg_write(reg, value)
        cpu.emu_start(REGION + entry, 0x9000, count=80000)
        if cpu.reg_read(self.pc) != 0x9000:
            raise ValueError("Buddy Grid did not return from its callback")
        return cpu.reg_read(self.args[0])

    def start(self):
        """The host's restart after an SDK upload: the module's own init, from
        the entry points in its memory (tools/rhythm_standin.sdk_answer)."""
        header = bytes(self.cpu.mem_read(REGION, 28))
        self.init, self.frame, self.event, self.clock = struct.unpack_from("<4I", header, 12)
        self.exited, self.running = False, True
        self._call(self.init)

    def _frame(self):
        if self.exited or not self.running:
            return
        self.exited = self._call(self.frame, self.frame_no) == 0
        self.frame_no += 1
        cpu, q = self.cpu, self.mail
        word, = struct.unpack("<I", cpu.mem_read(0x3f4, 4))
        if word >> 24 != 0x50:
            return
        op, count, seq = cpu.mem_read(q+4, 3)
        if seq != (word >> 16) & 255 or count not in range(1, 5):
            raise ValueError("Invalid pattern mailbox")
        ok = op in (1, 2)
        writes = []
        for i in range(count):
            e = q+16+i*328
            track = cpu.mem_read(e, 1)[0]
            if track >= len(self.rows):
                raise ValueError("Invalid pattern mailbox track")
            row = self.rows[track]
            if op == 1:
                cpu.mem_write(q+8, struct.pack("<I", self.revision))
                cpu.mem_write(e+4, struct.pack("<HH", self.length-1, self.length-1))
                cpu.mem_write(e+8, bytes(row)*2)
            elif op == 2:
                ok &= cpu.mem_read(e+8, 160) == row
                writes.append((track, cpu.mem_read(e+168, 160)))
        if ok:
            for track, new in writes:
                old = self.rows[track]
                # grid.c stores the WTS primary phrase in physical track 7's
                # pattern mailbox, with a four-byte marker in the unused
                # second page. Keep that exact guest storage for its next
                # read, but never publish its note/gate edits as drum hits.
                # Unmarked Track 7 patterns remain ordinary drum patterns.
                if not (track == 6 and self.length == 16 and
                        (self._wts_row(old) or self._wts_row(new))):
                    for step in range(self.length):
                        start = step*5
                        if old[start:start+5] != new[start:start+5]:
                            self.edits.append([track, step, bool(new[start+1]), new[start+2]])
                self.rows[track] = new
        cpu.mem_write(0x3f4, struct.pack("<I", 0x44000000 | seq << 16 | (1 if ok else 2)))

    @staticmethod
    def _wts_row(row):
        # Same marker and unused-tail test as the pinned guest's take_snapshot.
        return (tuple(row[16*5:20*5:5]) == (74, 81, 55, 49)
                and not any(row[16*5+1:32*5:5]))

    def _wts_held_pads(self, mature=False):
        # This memory layout belongs strictly to IMAGE_SHA256 above: SDK
        # MC_RAM=0x100, grid.c struct grid's 32-byte header and packed
        # three-byte press records after the LED/table storage at offset 200.
        header = self.cpu.mem_read(0x100, 32)
        if (self.exited or not self.running or (header[0], header[1], header[5]) != (1, 1, 1)
                or any(header[i] for i in (8, 13, 15, 18, 19, 20, 30))):
            return []
        records = self.cpu.mem_read(0x1c8, 32 * 3)
        active = [i for i in range(32) if records[3 * i] & 1]
        if len(active) != 1 or (records[3 * active[0] + 1] >> 6) < 2:
            return []
        # The native guest toggles a note on a short tap's release. Wait for
        # its own HOLD_FRAMES counter (or a guest macro edit) before a remote
        # FM-1 lock, so letting the pad go cannot erase the note we just set.
        press = records[3 * active[0] + 1]
        if mature and press >> 6 != 3 and (press & 63) < 33:
            return []
        return active

    def apply(self, cmd):
        kind = cmd.get("kind")
        if kind == "panel":
            group, index, value = (cmd.get(k) for k in ("group", "index", "value"))
            if not all(type(x) is int for x in (group, index, value)):
                raise ValueError("Expected integer panel input")
            if not ((group == 2 and index in (*range(10), 13, 14, 16, 17, 19, 20, 25, 26) and value in (0, 1))
                    or (group == 1 and 0 <= index < 32 and (value == 0 or 257 <= value <= 511))
                    or (group == 5 and index in (0, 1, 3, 4, 6) and 0 < abs(value) <= 16)):
                raise ValueError("Unknown panel input")
            if group == 5:
                # Relative Pitch, Start/Velocity, Length and kit shape turns use signed low 16 bits.
                value &= 0xffff
        elif kind == "step":
            pos = cmd.get("step")
            if type(pos) is not int or not 0 <= pos < 16:
                raise ValueError("Invalid transport position")
        elif kind == "sdk":
            # The bridge's SysEx to the Rhythm (#541): the same SDK service as the
            # linked-route stand-in, against this module's memory.
            data = cmd.get("data")
            if (not isinstance(data, list) or not 3 <= len(data) <= 600 or data[0] != 0xF0 or data[-1] != 0xF7
                    or not all(type(x) is int and 0 <= x < 128 for x in data[1:-1])):
                raise ValueError("Invalid SysEx")
        elif kind not in ("start", "stop", "frame"):
            raise ValueError("Unknown rehearsal command")
        # Age holds at the host panel's 94 Hz before delivering the next edge.
        now = time.monotonic()
        for _ in range(min(94, int((now-self.last_time)*94))):
            self._frame()
        self.last_time = now
        if kind == "sdk":
            from rhythm_standin import sdk_answer
            replies = sdk_answer(self, data, tuple(range(8)), 7)
            self._frame()
            return dict(self.snapshot(), sdk=replies)
        # Macro zero otherwise becomes a generic Tune/mixer message. Permit it
        # only when the real module confirms the single held WTS note editor.
        if kind == "panel" and group == 5 and index == 0 and not self._wts_held_pads():
            raise ValueError("Unknown panel input")
        if kind == "panel" and group == 5 and index in (4, 6):
            # Pinned GRID header: non-editing, drum slot, no Mixer/layout/
            # engine context. These two inputs are supported only for Kit Sample.
            header = self.cpu.mem_read(0x100, 32)
            if (tuple(header[i] for i in (0,1,5)) != (0,0,0)
                    or any(header[i] for i in (8,15,17,18,30))):
                raise ValueError("Unknown panel input")
        if self.exited or not self.running:
            return self.snapshot()
        if kind == "panel":
            self._call(self.event, group, index, value)
        elif kind in ("start", "stop"):
            self._call(self.clock, 1 if kind == "start" else 3, 0, self.bpm)
        elif kind == "step":
            for tick in range(pos*6, pos*6+6):
                self._call(self.clock, 2, tick, self.bpm)
        self._frame()
        return self.snapshot()

    def snapshot(self):
        # Pinned grid.c's cue_next (header byte 24) and cue_live (byte
        # 554). They are guest-owned; a queued switch is not a live one.
        live = self.cpu.mem_read(0x32a, 1)[0]
        pending = self.cpu.mem_read(0x118, 1)[0]
        follow = self.cpu.mem_read(0x107, 1)[0]
        view_page = self.cpu.mem_read(0x102, 1)[0]
        if live not in (0, 1) or pending not in (0, 1) or follow not in (0, 1) or view_page >= 8:
            raise ValueError("Invalid Buddy Grid section state")
        sections = ("Verse", "Fill")
        cue = {"live": sections[live], "pending": sections[1-live] if pending else None}
        leds = self.cpu.mem_read(LEDS, 224)
        status = self.cpu.mem_read(0x3d0, 16)
        result = dict(image=IMAGE_SHA256, revision=self.revision, frame=self.frame_no,
                      exited=self.exited, running=bool(status[14]), page=status[12], pulse=status[15],
                      base=status[11], safe=status[13], module=self.running, restarts=self.restarts,
                      pads=[[leds[k] for k in self.channels[i:i+3]] for i in range(0, 96, 3)],
                      numbers=[leds[k] for k in self.channels[96:104]],
                      wtsHeldPads=self._wts_held_pads(), wtsLockPads=self._wts_held_pads(mature=True), cue=cue,
                      viewFollow=bool(follow), viewPage=view_page, patternsLed=list(leds[200:202]),
                      midi=self.midi, notes=self.notes, edits=self.edits)
        self.midi, self.notes, self.edits = [], [], []
        return result
