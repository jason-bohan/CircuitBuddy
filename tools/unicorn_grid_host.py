"""Shared Unicorn plumbing for running the shipped Buddy Grid module (rhythm-companion/02cbgrid.mod)
as the Arrhythmia ABI-4 host does. Used by tools/native_grid.py (simulator rehearsal) and
tools/rhythm_standin.py (linked route tests)."""
from pathlib import Path

IMAGE = Path(__file__).resolve().parents[1] / "rhythm-companion/02cbgrid.mod"
REGION = 0x400            # where the host loads the module image
LEDS = 0x8000             # LED buffer passed as each callback's first argument
HOST_TABLE = 0x0806A570   # ABI-4 host service table ("CRH1", version 4, service pointers)
SRAM = 0x20000000         # stock SRAM, which Buddy Grid reads for the applied project (AF 67, #1048)
STACK_TOP = 0xF000
RETURN_ADDRESS = 0x9000   # callbacks return here (LR is this | 1 for Thumb)


class ModuleCpu:
    """A Thumb CPU with the module's 64 KiB memory and an empty stock SRAM mapped, and a callback runner."""

    def __init__(self):
        from unicorn import UC_ARCH_ARM, UC_MODE_THUMB, Uc
        from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
                                       UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP)
        self.args = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
        self.sp, self.lr, self.pc = UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
        self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.cpu.mem_map(0, 0x10000)
        self.cpu.mem_map(SRAM, 0x50000)   # empty: no project the module can name

    def call(self, entry, *args, count, require_return=False):
        """Run the module callback at REGION + entry with (LEDS, *args); return R0.
        With require_return, a callback that runs out of `count` instructions is an error."""
        cpu = self.cpu
        cpu.reg_write(self.sp, STACK_TOP)
        cpu.reg_write(self.lr, RETURN_ADDRESS | 1)
        for reg, value in zip(self.args, (LEDS, *args)):
            cpu.reg_write(reg, value & 0xFFFFFFFF)
        cpu.emu_start(REGION + entry, RETURN_ADDRESS, count=count)
        if require_return and cpu.reg_read(self.pc) != RETURN_ADDRESS:
            raise ValueError("Buddy Grid did not return from its callback")
        return cpu.reg_read(self.args[0])
