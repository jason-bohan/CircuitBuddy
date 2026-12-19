"""Run the actual Buddy Play picker module with the Arrhythmia ABI 3 note/parameter ports."""
import struct
import unittest
import zlib
from pathlib import Path

try:
    from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB
except ModuleNotFoundError as exc:
    if exc.name != "unicorn":
        raise
    raise unittest.SkipTest("Buddy Play Thumb replay requires the optional Unicorn emulator") from exc
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP


MODULE = Path(__file__).resolve().parents[2] / "rhythm-companion/afterglow/07bdplay.mod"
REGS = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
HOST = 0x0806a570
LEDS = 0x8000


class BuddyPlay(unittest.TestCase):
    def setUp(self):
        image = MODULE.read_bytes()
        magic, size, crc, self.init, self.frame, self.input, self.clock = struct.unpack_from("<4s6I", image)
        self.assertEqual(magic, b"CRM2")
        self.assertEqual(size, len(image))
        self.assertLessEqual(size, 15360)
        self.assertEqual(crc, zlib.crc32(image[:8] + bytes(4) + image[12:]))
        for entry in (self.init, self.frame, self.input, self.clock):
            self.assertTrue(entry & 1 and 28 <= entry < size)
        self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.cpu.mem_map(0, 0x10000)
        self.cpu.mem_map(0x0806a000, 0x2000)
        self.cpu.mem_write(0x400, image)
        self.write_host(3)
        self.calls = []
        self.accept = {"note": True, "param": True}
        for service, addr, nargs in (("note", 0x0806b100, 4), ("param", 0x0806b200, 3)):
            self.cpu.mem_write(addr, bytes.fromhex("7047"))  # bx lr

            def record(cpu, _addr, _size, _data, name=service, count=nargs):
                self.calls.append((name, *(cpu.reg_read(r) for r in REGS[:count])))
                cpu.reg_write(UC_ARM_REG_R0, int(self.accept[name]))

            self.cpu.hook_add(UC_HOOK_CODE, record, begin=addr, end=addr)
        self.call(self.init)
        self.assertEqual(self.calls, [], "opening the picker leaves track 1 untouched")

    def write_host(self, abi):
        self.cpu.mem_write(HOST, struct.pack("<6I", 0x31485243, abi, 0, 0, 0x0806b101, 0x0806b201))

    def call(self, entry, *args):
        cpu = self.cpu
        cpu.reg_write(UC_ARM_REG_SP, 0xf000)
        cpu.reg_write(UC_ARM_REG_LR, 0x9001)
        for reg, value in zip(REGS, (LEDS, *args)):
            cpu.reg_write(reg, value)
        cpu.emu_start(0x400 + entry, 0x9000, count=50000)
        return cpu.reg_read(UC_ARM_REG_R0)

    def press(self, pad, strength=200):
        self.call(self.input, 1, pad, 256 | strength)

    def lift(self, pad):
        self.call(self.input, 1, pad, 0)

    def turn(self, encoder, counts):
        self.call(self.input, 5, encoder, counts & 0xffff)

    def test_eight_presets_use_unshifted_local_audio_and_physical_pad_lights(self):
        self.call(self.input, 2, 20, 1)  # octave up applies to keys only
        for slot in range(8):
            self.press(slot)
            self.lift(slot)
            self.assertEqual(self.calls, [("param", 0, 0, slot), ("note", 0, 60, 100, 0), ("note", 0, 60, 0, 0)])
            self.calls.clear()
        self.assertEqual(self.call(self.frame, 0), 1)
        leds = self.cpu.mem_read(LEDS, 224)
        self.assertEqual(tuple(leds[i] for i in (205, 206, 207)), (200, 200, 200))  # row 1 pad 8
        self.assertEqual(tuple(leds[i] for i in (37, 38, 39)), (45, 16, 65))        # melodic 1
        self.assertEqual(tuple(leds[i] for i in (156, 157, 158)), (65, 29, 8))      # drum 5

    def test_chromatic_scale_old_releases_and_octave_limits(self):
        self.press(1)  # Round Bass, whose sample plays C2 at native engine note 60
        self.lift(1)
        self.calls.clear()
        piano = [24, 17, 25, 18, 26, 27, 20, 28, 21, 29, 22, 30, 31]
        for offset, pad in enumerate(piano):
            self.press(pad, 255)
            self.lift(pad)
            self.assertEqual(self.calls, [("param", 0, 0, 1), ("note", 0, 60+offset, 127, 0),
                                          ("note", 0, 60+offset, 0, 0)])
            self.calls.clear()
        for gap in [8, 15, 16, 19, 23]:
            self.press(gap)
            self.lift(gap)
        self.assertEqual(self.calls, [])
        for _ in range(4):
            self.call(self.input, 2, 19, 1)
        self.press(24, 1)
        for _ in range(8):
            self.call(self.input, 2, 20, 1)
        self.press(31)
        self.lift(24)  # old finger cannot release the replacement
        self.call(self.clock, 3, 0, 120)
        self.lift(31)
        self.assertEqual(self.calls, [("param", 0, 0, 1), ("note", 0, 36, 1, 0), ("note", 0, 36, 0, 0),
                                      ("param", 0, 0, 1), ("note", 0, 96, 100, 0), ("note", 0, 96, 0, 0)])

    def test_refused_slot_never_plays_old_sound_and_refused_note_has_no_release(self):
        self.press(0)
        self.calls.clear()
        self.accept["param"] = False
        self.press(3)
        self.lift(3)
        self.assertEqual(self.calls, [("note", 0, 60, 0, 0), ("param", 0, 0, 3)])
        self.accept["param"] = True
        self.accept["note"] = False
        self.calls.clear()
        self.press(24)
        self.lift(24)
        self.assertEqual(self.calls, [("param", 0, 0, 0), ("note", 0, 60, 100, 0)])
        self.accept["note"] = True
        self.calls.clear()
        self.press(3)
        self.call(self.input, 2, 26, 1)  # Projects exits
        self.lift(3)
        self.assertEqual(self.call(self.frame, 0), 0)
        self.assertEqual(self.calls, [("param", 0, 0, 3), ("note", 0, 60, 100, 0), ("note", 0, 60, 0, 0)])

    def test_unsupported_abi_stays_silent(self):
        self.write_host(2)
        self.press(4)
        self.press(24)
        self.turn(1, 12)
        self.turn(6, -15)
        self.assertEqual(self.calls, [])

    def test_native_start_and_cutoff_follow_signed_counts_across_presets(self):
        self.press(3)
        self.calls.clear()
        self.turn(1, 18)
        self.turn(6, -30)
        self.assertEqual(self.calls, [("param", 0, 7, 18), ("param", 0, 12, 97)])
        self.lift(3)
        self.press(1)
        self.assertEqual(self.calls[-3:], [("note", 0, 60, 0, 0), ("param", 0, 0, 1), ("note", 0, 60, 100, 0)])
        self.calls.clear()
        for knob, delta in [(1, -5), (6, 4), (1, 300), (6, -500), (1, -1000), (6, 1000)]:
            self.turn(knob, delta)
        self.turn(1, 0)
        self.turn(5, 1)  # HP Filter is a different control
        self.assertEqual(self.calls, [("param", 0, 7, 13), ("param", 0, 12, 101),
                                      ("param", 0, 7, 127), ("param", 0, 12, 0),
                                      ("param", 0, 7, 0), ("param", 0, 12, 127)])

    def test_refused_turn_retains_last_accepted_value_and_exit_disables_knobs(self):
        self.turn(1, 10)
        self.accept["param"] = False
        self.turn(1, 30)
        self.accept["param"] = True
        self.turn(1, 1)
        self.assertEqual(self.calls, [("param", 0, 7, 10), ("param", 0, 7, 40), ("param", 0, 7, 11)])
        self.call(self.input, 2, 26, 1)
        self.calls.clear()
        self.turn(1, 24)
        self.turn(6, -40)
        self.assertEqual(self.calls, [])
