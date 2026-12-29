"""Rhythm-side dock diagnostics ring (#1274): the shipped Buddy Grid and Blunt images run
in an ARM emulator as the Arrhythmia host does, and the ring they leave at ITCM 0x3E00 is
read back through the SysEx 7D codec in tools/rhythm_dock_log.py."""
import json
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import rhythm_dock_log as dock  # noqa: E402

GRID = "rhythm-companion/02cbgrid.mod"
BLUNT = "rhythm-companion/blunt/08blunt.mod"
HOST_TABLE, SERVICES = 0x0806A570, 0x08070000
START, PULSE, STOP = 1, 2, 3


class Rhythm:
    """One ITCM shared by every module start, as on the unit: a module start zeroes only
    module RAM (0x100..0x3FF) and writes the image at 0x400; the host frame counter runs on."""

    def __init__(self):
        try:
            from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_MODE_THUMB, Uc
        except ModuleNotFoundError as exc:
            raise unittest.SkipTest("Rhythm modules need Unicorn") from exc
        from unicorn import arm_const as r
        self.r = r
        self.cpu = cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        cpu.mem_map(0, 0x10000)
        cpu.mem_map(0x20000000, 0x50000)
        cpu.mem_map(HOST_TABLE & ~0xFFF, 0x1000)
        cpu.mem_map(SERVICES, 0x1000)
        cpu.mem_write(HOST_TABLE, struct.pack("<8I", 0x31485243, 4, 0, 0, SERVICES + 1, 0, 0, SERVICES + 5))
        cpu.mem_write(SERVICES, bytes.fromhex("0120704701207047"))
        self.out, self.writes, self.frame_no, self.image = [], [], 1000, None

        def service(arm, address, size, user):
            if address == SERVICES:          # note_port(track, note, velocity)
                self.out.append(("note", *(arm.reg_read(x) for x in (r.UC_ARM_REG_R0, r.UC_ARM_REG_R1, r.UC_ARM_REG_R2))))
            elif address == SERVICES + 4:    # midi(word)
                self.out.append(("midi", arm.reg_read(r.UC_ARM_REG_R0)))

        def write(arm, access, address, size, value, user):
            if address < 0x8000:
                self.writes.append(address)
        cpu.hook_add(UC_HOOK_CODE, service, begin=SERVICES, end=SERVICES + 7)
        cpu.hook_add(UC_HOOK_MEM_WRITE, write)

    def load(self, path, image=None):
        image = image or (ROOT / path).read_bytes()
        self.cpu.mem_write(0x100, bytes(0x300))
        self.cpu.mem_write(0x400, image)
        self.image = image
        self.entry = dict(zip(("init", "frame", "input", "clock"), struct.unpack_from("<4I", image, 12)))
        if image[:4] != b"CRM2":
            self.entry["clock"] = 0
        self.frame_no += 40          # the picker ran some frames in between
        self.call("init")

    def call(self, name, *args):
        r = self.r
        self.cpu.reg_write(r.UC_ARM_REG_SP, 0xF000)
        self.cpu.reg_write(r.UC_ARM_REG_LR, 0x9001)
        for reg, v in zip((r.UC_ARM_REG_R0, r.UC_ARM_REG_R1, r.UC_ARM_REG_R2, r.UC_ARM_REG_R3), (0x8000, *args)):
            self.cpu.reg_write(reg, v & 0xFFFFFFFF)
        self.cpu.emu_start(0x400 + self.entry[name], 0x9000, count=200000)
        assert self.cpu.reg_read(r.UC_ARM_REG_PC) == 0x9000, name
        return self.cpu.reg_read(r.UC_ARM_REG_R0)

    def frames(self, n=1):
        for _ in range(n):
            self.call("frame", self.frame_no)
            self.frame_no += 1

    def ring(self):
        return bytes(self.cpu.mem_read(dock.BASE, dock.SIZE))

    def sysex(self, request):
        """Arrhythmia's 7D as specified: 32 bytes of ITCM 0x100..0x3FFF, or the 13-byte refusal."""
        request = list(request)
        assert request[:7] == dock.PREFIX and request[-1] == 0xF7 and len(request) == 13
        a = 0
        for b in request[7:12]:
            a = a << 7 | b
        if a % 32 or not 0x100 <= a < 0x4000:
            return [request[:12] + [0xF7]]
        data = self.cpu.mem_read(a, 32)
        return [request[:12] + [n for b in data for n in (b >> 4, b & 15)] + [0xF7]]


def names(events):
    return [e["event"] for e in events]


def ring(rows, seq=None):
    """A synthetic ring image: rows of (frame, started, state), the last one newest."""
    seq = len(rows) if seq is None else seq
    blob = bytearray(dock.SIZE)
    struct.pack_into("<4I", blob, 0, dock.MAGIC, seq, rows[-1][2] if rows else 0, rows[-1][0] if rows else 0)
    for i, (frame, started, state) in enumerate(rows):
        n = seq - len(rows) + i
        struct.pack_into("<2I", blob, 16 + 8 * (n % dock.SLOTS), frame | started << 31, state)
    return bytes(blob)


class SyntheticDecode(unittest.TestCase):
    """Decoder-only fixtures (no emulator): what an edge may and may not claim."""

    def test_save_flag_edges_are_exit_requests_not_save_results(self):
        grid = 2 | 0x80 << 16                              # Buddy Grid, project slot 0
        events, _ = dock.decode(ring([(10, 1, grid), (20, 0, grid | 4 << 8), (30, 0, grid)]))
        save = [(e["phase"], e["baseline"]) for e in events if e["event"] == "SAVE"]
        self.assertEqual(save, [("exit request set", False), ("exit request cleared", False)])
        self.assertFalse(any("done" in json.dumps(e) or "native" in json.dumps(e) for e in events))

    def test_restart_after_an_exit_request_is_a_clear_not_a_save(self):
        grid = 2 | 0x80 << 16
        events, _ = dock.decode(ring([(10, 1, grid), (20, 0, grid | 4 << 8), (90, 1, grid)]))
        tail = [(e["event"], e.get("phase")) for e in events if e["seq"] == 2]
        self.assertEqual(tail, [("MOD_START", None), ("SAVE", "exit request cleared")])

    def test_first_entry_after_drop_or_reset_is_a_baseline(self):
        rows = [(100 + i, 0, 2 | (i & 1) << 8) for i in range(40)]      # transport toggles 40 times
        blob = ring(rows[-dock.SLOTS:], seq=40)
        events, _ = dock.decode(blob, since=3, previous_state=rows[2][2])
        self.assertEqual(events[0]["event"], "DROP")
        first = [e for e in events if e.get("seq") == 8]
        self.assertTrue(first and all(e["baseline"] for e in first))
        self.assertEqual({e["event"] for e in first}, {"MOD_START", "TRANSPORT", "PROJECT", "BP_MASK"})
        later = [e for e in events if e.get("seq") == 9]
        self.assertEqual([(e["event"], e["baseline"]) for e in later], [("TRANSPORT", False)])
        events, _ = dock.decode(ring([(5, 1, 2)]))                     # a fresh ring
        self.assertTrue(all(e["baseline"] for e in events if "baseline" in e))


class DockLog(unittest.TestCase):
    def test_images_fit_and_ring_sits_above_the_request_block(self):
        for path in (GRID, BLUNT):
            size = len((ROOT / path).read_bytes())
            self.assertLessEqual(0x400 + size + 1328, dock.BASE, path)   # pwrite.c request block
        self.assertLessEqual(dock.BASE + dock.SIZE, 0x4000)

    def test_grid_logs_start_transport_and_project_then_blunt_keeps_the_ring(self):
        rh = Rhythm()
        rh.cpu.mem_write(dock.BASE, b"\xa5" * dock.SIZE)     # cold ITCM: garbage, no magic
        rh.load(GRID)
        rh.frames(5)
        events, cursor = dock.decode(rh.ring())
        self.assertEqual(names(events), ["RING_RESET", "MOD_START", "TRANSPORT", "PROJECT", "BP_MASK"])
        self.assertEqual(events[1]["name"], "Buddy Grid")
        self.assertFalse(events[2]["running"])
        self.assertIsNone(events[3]["project"])
        rh.call("clock", START, 0, 120)
        rh.frames(3)
        rh.call("clock", STOP, 0, 120)
        rh.frames(3)
        more, cursor = dock.decode(rh.ring(), cursor["seq"], cursor["state"])
        self.assertEqual([(e["event"], e["running"]) for e in more], [("TRANSPORT", True), ("TRANSPORT", False)])
        self.assertEqual(more[1]["frame"] - more[0]["frame"], 3)
        # Switch to Blunt: the ring survives, Blunt's start and its transport follow on.
        rh.load(BLUNT)
        rh.frames(2)
        rh.call("clock", START, 0, 120)
        rh.frames(2)
        more, cursor = dock.decode(rh.ring(), cursor["seq"], cursor["state"])
        self.assertEqual(names(more), ["MOD_START", "TRANSPORT"])
        self.assertEqual(more[0]["name"], "Blunt")
        # Restarting the same module after a picker gap logs its start again.
        rh.load(BLUNT)
        rh.frames(2)
        more, cursor = dock.decode(rh.ring(), cursor["seq"], cursor["state"])
        self.assertEqual(names(more), ["MOD_START", "TRANSPORT"])

    def test_blunt_logs_the_chosen_buddy_play_tracks(self):
        rh = Rhythm()
        rh.load(BLUNT)
        rh.frames(2)
        events, cursor = dock.decode(rh.ring())
        for pad in (0, 2):
            rh.call("input", 1, pad, 356); rh.frames(1); rh.call("input", 1, pad, 0); rh.frames(1)
        more, _ = dock.decode(rh.ring(), cursor["seq"], cursor["state"])
        masks = [e["tracks"] for e in more if e["event"] == "BP_MASK"]
        self.assertEqual(masks[-1], [1, 3], more)

    def test_steady_frames_write_only_the_header_frame_word(self):
        rh = Rhythm()
        rh.load(GRID)
        rh.frames(4)
        seq = dock.header(rh.ring())["seq"]
        rh.writes.clear()
        rh.frames(50)
        self.assertEqual(dock.header(rh.ring())["seq"], seq)
        ring = {a for a in rh.writes if a >= dock.BASE}
        self.assertEqual(ring, {dock.BASE + 12})            # the frame word only
        self.assertTrue(all(a < 0x3E00 for a in rh.writes if a not in ring))

    def test_overflow_is_reported_as_drop(self):
        rh = Rhythm()
        rh.load(GRID)
        rh.frames(2)
        events, cursor = dock.decode(rh.ring())
        for _ in range(25):                                  # 50 entries > 32 slots
            rh.call("clock", START, 0, 120); rh.frames(1)
            rh.call("clock", STOP, 0, 120); rh.frames(1)
        more, cursor = dock.decode(rh.ring(), cursor["seq"], cursor["state"])
        self.assertEqual(more[0]["event"], "DROP")
        self.assertEqual(more[0]["lost"], 50 - 32)
        # The first retained entry is a baseline (full state), then 31 real edges.
        self.assertEqual(names(more[1:5]), ["MOD_START", "TRANSPORT", "PROJECT", "BP_MASK"])
        self.assertTrue(all(e["baseline"] for e in more[1:5]))
        self.assertEqual([(e["event"], e["baseline"]) for e in more[5:]], [("TRANSPORT", False)] * 31)

    def test_reader_uses_7d_and_refuses_during_a_file_session(self):
        rh = Rhythm()
        rh.load(BLUNT)
        rh.frames(3)
        busy = [False]
        reader = dock.Reader(rh.sysex, busy=lambda: busy[0])
        self.assertEqual(reader.image(), rh.ring())
        self.assertEqual(names(reader.poll())[:2], ["RING_RESET", "MOD_START"])
        busy[0] = True
        with self.assertRaises(RuntimeError):
            reader.poll()
        busy[0] = False
        refusal = rh.sysex(list(dock.PREFIX) + [0, 0, 0, 0, 0, 0xF7])[0]   # address 0: refused
        with self.assertRaises(ValueError):
            dock.parse_reply(refusal, 0)

    def test_logging_does_not_change_module_output(self):
        """Same script on the images before the ring (git origin/main~ when available) and now:
        identical MIDI words, note_port calls and LEDs."""
        for path in (GRID, BLUNT):
            old = subprocess.run(["git", "-C", str(ROOT), "show", f"{BASELINE}:{path}"],
                                 capture_output=True)
            if old.returncode:
                self.skipTest(f"baseline {BASELINE} not in this checkout")
            runs = []
            for image in (old.stdout, (ROOT / path).read_bytes()):
                rh = Rhythm()
                rh.load(path, image)
                leds = []
                pad = 0 if path == BLUNT else 8    # Blunt: the track row; Buddy Grid: steps
                for step in range(6):
                    rh.call("clock", (START, PULSE, PULSE, STOP, START, STOP)[step], step, 120)
                    rh.call("input", 1, pad + step, 356) if rh.entry["input"] else None
                    rh.frames(3)
                    rh.call("input", 1, pad + step, 0) if rh.entry["input"] else None
                    rh.frames(3)
                    leds.append(bytes(rh.cpu.mem_read(0x8000, 224)))
                runs.append((rh.out, leds))
            self.assertTrue(runs[0][0], path)              # the script really plays something
            self.assertEqual(runs[0], runs[1], path)


BASELINE = "d98bb13"   # main before #1274


if __name__ == "__main__":
    unittest.main()
