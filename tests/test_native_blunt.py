"""Replay the native picker beacon, file service and FM-1 physical input path."""
import struct
import unittest
from pathlib import Path

from test_chord_engine import run
from test_direct_rhythm import HOST, PREFIX, frame, listing

ROOT = Path(__file__).resolve().parents[1]


def announcement():
    try:
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
    except ModuleNotFoundError as exc:
        if exc.name == "unicorn":
            raise unittest.SkipTest("Compiled Rhythm module needs Unicorn") from exc
        raise
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP, UC_ARM_REG_LR
    image = (ROOT / "rhythm-companion/blunt/08blunt.mod").read_bytes()
    magic, size, _, init, tick, event = struct.unpack_from("<4s5I", image)
    assert magic == b"CRM1" and size == len(image)
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0, 0x10000)
    cpu.mem_map(0x0806a000, 0x2000)
    cpu.mem_write(0x400, image)
    address = 0x0806b000
    cpu.mem_write(0x0806a570, struct.pack("<8I", 0x31485243, 3, 0, 0, 0, 0, 0, address+1))
    cpu.mem_write(address, bytes.fromhex("7047"))
    messages = []

    def send(c, *args):
        messages.append(c.reg_read(UC_ARM_REG_R0))
        c.reg_write(UC_ARM_REG_R0, 1)

    cpu.hook_add(UC_HOOK_CODE, send, begin=address, end=address)
    def call(entry, *args):
        cpu.reg_write(UC_ARM_REG_SP, 0xf000)
        cpu.reg_write(UC_ARM_REG_LR, 0x9001)
        for reg, val in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), (0x8000, *args)):
            cpu.reg_write(reg, val)
        cpu.emu_start(0x400+entry, 0x9000, count=50000)
        return cpu.reg_read(UC_ARM_REG_R0)

    call(init)
    call(tick, 0)
    assert not messages
    call(event, 2, 5, 1)  # numbered track 6
    call(tick, 1)
    call(tick, 8)
    call(event, 2, 26, 1)
    assert call(tick, 9) == 0
    assert messages == [0x567eab, 0x567eab, 0x507eab]
    return ["usbh pkt " + (m*256 + 10).to_bytes(4, "little").hex() for m in messages]


def open_blunt(beacon, name):
    # Track 6 is deliberately remapped from channel 6 to channel 11.
    channels = [0, 1, 2, 3, 4, 10, 6, 7]
    return (HOST + [beacon, "wait 35", "turn PRESET 1", "wait 50", "expect cb_page 18"] +
            frame(PREFIX[:6] + [9, *channels, *([0]*10), 1]) + listing(5, 80, name))


class NativeBlunt(unittest.TestCase):
    def test_compiled_module_drives_preset_and_notes_without_bridge(self):
        beacon, _, close = announcement()
        out, _, midi = run(open_blunt(beacon, "80_Blunt.WAV") +
                          ["key 7 down", "wait 120", close, "wait 60", "key 7 up"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertRegex(midi.upper(), r"BA 08 50")
        self.assertRegex(midi.upper(), r"9A 3C [0-7][0-9A-F]")
        self.assertRegex(midi.upper(), r"8A 3C 00")
        self.assertNotRegex(midi.upper(), r"9E 3C")

    def test_other_pack_cannot_select_or_play_an_unrelated_sample(self):
        out, _, midi = run(open_blunt("usbh pkt 0aab7e56", "80_Organ.wav") +
                          ["key 7 down", "wait 90", "key 7 up"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertNotRegex(midi.upper(), r"(BA 08|9A 3C)")

    def test_missing_heartbeat_releases_held_key(self):
        out, _, midi = run(open_blunt("usbh pkt 0aab7e56", "Blunt.wav") +
                          ["key 7 down", "wait 2200", "key 8 down", "wait 100"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertRegex(midi.upper(), r"8A 3C 00")
        self.assertNotRegex(midi.upper(), r"9A 3D")

    def test_duplicate_blunt_names_refuse_to_reassign_the_track(self):
        script = open_blunt("usbh pkt 0aab7e56", "Blunt.wav")
        script = script[:-len(listing(5, 80, "Blunt.wav"))]
        script += frame(PREFIX + [4]) + frame(PREFIX + [11, 5, 1, 2, 0])
        for slot in (80, 81):
            script += frame(PREFIX + [12, 5, 1, slot, *b"Blunt.wav"])
        out, _, midi = run(script + ["key 7 down", "wait 80"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertNotRegex(midi.upper(), r"(BA 08|9A 3C)")

    def test_selection_releases_previous_note_and_home_releases_last_note(self):
        out, _, midi = run(open_blunt("usbh pkt 0aab7e56", "Blunt.wav") +
                          ["key 7 down", "wait 70", "key 9 down", "wait 70",
                           "key 7 up", "wait 40", "tap HOME", "wait 80", "key 9 up"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        events = [x for x in midi.upper().splitlines() if "9A " in x or "8A " in x]
        for line, expected in zip(events, ("9A 3C", "8A 3C", "9A 3E", "8A 3E"), strict=True):
            self.assertIn(expected, line)
