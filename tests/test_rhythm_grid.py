"""Exercise the compiled Rhythm module, including its LED and host-note outputs."""
import struct
import unittest
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP


class RhythmGrid(unittest.TestCase):
    def test_page_bank_audition_and_edit(self):
        mod = (Path(__file__).resolve().parents[1] / "rhythm-companion/cbuddy.mod").read_bytes()
        _, _, _, init, frame, input_event = struct.unpack_from("<6I", mod)
        arm = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        arm.mem_map(0, 0x10000)
        arm.mem_map(0x0806a000, 0x1000)
        arm.mem_map(0x08070000, 0x1000)
        arm.mem_write(0x400, mod)
        arm.mem_write(0x0806a570, struct.pack("<5I", 0x31485243, 3, 0, 0, 0x08070001))
        arm.mem_write(0x08070000, bytes.fromhex("7047"))  # return from the mock host note call
        notes = []
        regs = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]

        def note(cpu, address, size, data):
            notes.append(tuple(cpu.reg_read(reg) for reg in regs))
            cpu.reg_write(UC_ARM_REG_R0, 1)

        arm.hook_add(UC_HOOK_CODE, note, begin=0x08070000, end=0x08070001)
        leds = 0x8000

        def call(entry, *args):
            arm.reg_write(UC_ARM_REG_SP, 0xf000)
            arm.reg_write(UC_ARM_REG_LR, 0x9001)
            for reg, value in zip(regs, (leds, *args)):
                arm.reg_write(reg, value)
            arm.emu_start(0x400 + entry, 0x9000, count=50000)
            return arm.reg_read(UC_ARM_REG_R0)

        def cell():
            self.assertEqual(call(frame, 1), 1)
            return bytes(arm.mem_read(leds + 37, 3))  # top-left RGB channels

        def button(index):
            call(input_event, 2, index, 1)
            call(input_event, 2, index, 0)

        def pad(down):
            call(input_event, 1, 0, 256 + 160 if down else 0)

        call(init)
        off = cell()
        pad(True)
        pad(False)
        on = cell()
        self.assertGreater(sum(on), sum(off))
        self.assertEqual(notes, [(0, 60, 80, 1), (0, 60, 0, 1)])
        for page in range(1, 8):
            button(page)
            self.assertEqual(cell(), off)
        button(0)
        self.assertEqual(cell(), on)
        self.assertEqual(len(notes), 2)
        button(19)
        pad(True)
        button(20)  # release still belongs to the original track
        pad(False)
        self.assertEqual(notes[-2:], [(4, 60, 80, 1), (4, 60, 0, 1)])
        pad(True)
        for _ in range(40):
            cell()
        pad(False)
        self.assertEqual(cell(), on)
        button(8)
        pad(True)
        pad(False)
        button(9)
        self.assertEqual(cell(), on)
        button(26)
        self.assertEqual(call(frame, 1), 0)


if __name__ == "__main__":
    unittest.main()
