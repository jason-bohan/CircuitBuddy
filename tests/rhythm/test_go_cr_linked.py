"""#504 Go CR, bridge to module: boot the image that the real bridge code
(web/jacquard-record.js, via tests/rhythm/go-cr-view.mjs --emit) stages for
Track 3, MIDI 64 at step 10, in the shipped Buddy Grid Thumb binary."""
import shutil
import struct
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

try:
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
    from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
except ImportError:
    Uc = None


def node_major():
    node = shutil.which("node")
    if not node:
        return 0
    out = subprocess.run([node, "--version"], capture_output=True, text=True).stdout
    return int(out.strip().lstrip("v").split(".")[0] or 0)


@unittest.skipIf(Uc is None, "unicorn is not installed")
@unittest.skipIf(node_major() < 22, "Node 22 or later is not installed")
class GoCrLinked(unittest.TestCase):
    def test_staged_view_boots_track3_window(self):
        staged = bytes.fromhex(subprocess.run(
            ["node", str(ROOT / "tests/rhythm/go-cr-view.mjs"), "--emit"],
            capture_output=True, text=True, check=True).stdout)
        mod = (ROOT / "rhythm-companion/02cbgrid.mod").read_bytes()
        self.assertEqual(len(staged), len(mod))
        self.assertNotEqual(staged, mod)                       # the bridge changed the take, nothing else
        self.assertGreaterEqual([i for i in range(len(mod)) if staged[i] != mod[i]][0], 8)  # header magic and size kept
        cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        cpu.mem_map(0, 0x10000)
        cpu.mem_map(0x0806a000, 0x1000)
        cpu.mem_map(0x08070000, 0x1000)
        cpu.mem_map(0x20000000, 0x50000)  # stock SRAM, empty: no applied-project beacon
        cpu.mem_write(0x0806a570, struct.pack('<5I', 0x31485243, 4, 0, 0, 0))
        cpu.mem_write(0x0806a58c, struct.pack('<I', 0x08070001))  # word 7: MIDI out, queued
        cpu.mem_write(0x08070000, bytes.fromhex('01207047'))
        cpu.mem_write(0x400, staged)
        _, _, _, init, frame, _, clock = struct.unpack_from('<7I', staged)
        pad_map = staged[staged.index(bytes.fromhex('25262718')):][:96]

        def call(entry, *args):
            cpu.reg_write(UC_ARM_REG_SP, 0xf000)
            cpu.reg_write(UC_ARM_REG_LR, 0x9001)
            for reg, arg in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2), (0x8000, *args)):
                cpu.reg_write(reg, arg)
            cpu.emu_start(0x400 + entry, 0x9000, count=50000)

        def pad(p):
            leds = cpu.mem_read(0x8000, 224)
            return tuple(leds[pad_map[3*p+k]] for k in range(3))

        call(init)
        for i in range(3):
            call(frame, i)
        base, page, safe, running = cpu.mem_read(0x3db, 4)
        self.assertEqual((base, page, safe, running), (63, 1, 3, 1))
        self.assertEqual(pad(18), (55, 150, 215))              # MIDI 64 at step 11's column
        self.assertEqual([p for p in range(32) if pad(p) == (55, 150, 215)], [18])
        for pos in range(0, 96, 6):                            # the window holds while it plays
            call(clock, 2, pos, 100)
            call(frame, 10 + pos)
            self.assertEqual(tuple(cpu.mem_read(0x3db, 2)), (63, 1))


if __name__ == "__main__":
    unittest.main()
