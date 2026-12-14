"""Native Track 8 byte-format rehearsal with an optional pinned Arrhythmia SDK.

This does not test a device saving, a panel gesture, or DSP playback.
Set CB_ARRHYTHMIA_SDK to a trusted local checkout to run it.
"""

import importlib.util
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest


SDK_PIN = "9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30"
SDK_ENV = "CB_ARRHYTHMIA_SDK"
TRACK_8 = 7
PATTERN_1 = 0
STEP_1 = 0


def sdk_decoder(path):
    sdk = Path(path).resolve(strict=True)
    git = ["git", "-C", str(sdk)]
    result = subprocess.run(git + ["rev-parse", "--show-toplevel", "HEAD"], check=True,
                            capture_output=True, text=True, timeout=10)
    root, revision = result.stdout.splitlines()
    if Path(root).resolve() != sdk or revision != SDK_PIN:
        raise ValueError(f"{SDK_ENV} must point to the Arrhythmia checkout at {SDK_PIN}")
    decoder = sdk / "tools" / "crsong.py"
    actual = subprocess.check_output(git + ["hash-object", str(decoder)], text=True, timeout=10).strip()
    expected = subprocess.check_output(git + ["rev-parse", "HEAD:tools/crsong.py"],
                                       text=True, timeout=10).strip()
    if actual != expected:
        raise ValueError("Local tools/crsong.py differs from the pinned Arrhythmia decoder")
    spec = importlib.util.spec_from_file_location("arrhythmia_303_crsong", decoder)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cell_offset(cs, track, step):
    return cs.EL_AT + track * cs.TRACK_STRIDE + PATTERN_1 * cs.EL_LEN + 8 * step


def fixture(cs):
    """Synthetic RUSE image: first pattern, 16 forward steps, rate index 3 (1/16)."""
    image = bytearray(cs.SIZE)
    image[:12] = b"RUSE" + struct.pack("<II", cs.SIZE, 1)
    image[0x10:0x30] = b"303 FIXTURE".ljust(32)
    image[0x34:0x36] = bytes([120, 50])
    for track in range(8):
        base = cell_offset(cs, track, 0)
        image[base:base + 32 * 8] = bytes([0, 6, 0, 0, 7, 0xFF, 0, 0]) * 32
        image[base + 0x100:base + 0x104] = bytes([15, 0, 3, 0])
        start = base + cs.LOCK_AT
        end = start + cs.LANES * cs.LANE_LEN
        image[start:end] = b"\xff" * (end - start)
    base = cell_offset(cs, TRACK_8, STEP_1)
    # Two different pitches on adjacent steps; the second step is a fixed control.
    image[base:base + 16] = bytes([60, 6, 1, 96, 7, 0xFF, 0, 0,
                                  72, 6, 1, 91, 7, 0xFF, 0, 0])
    return image


@unittest.skipUnless(os.environ.get(SDK_ENV), f"Set {SDK_ENV} to the pinned Arrhythmia checkout")
class Native303RehearsalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cs = sdk_decoder(os.environ[SDK_ENV])

    def reopen(self, image):
        cs = self.cs
        with tempfile.TemporaryDirectory(prefix="cb-303-fixture-") as tmp:
            copy = Path(tmp) / "synthetic-track-8.ncs"
            copy.write_bytes(image)
            return cs.Project(cs.find_image(copy.read_bytes()))

    def one_byte_edit(self, field, value):
        cs = self.cs
        image = fixture(cs)
        base = cell_offset(cs, TRACK_8, STEP_1)
        image[base + field] = value
        reopened = self.reopen(image)
        baseline = self.reopen(fixture(cs))
        # Whole-image comparison prevents a purported one-field change from
        # changing note pitch, the following step, or any other track.
        expected = baseline.img[:base + field] + bytes([value]) + baseline.img[base + field + 1:]
        self.assertEqual(reopened.img, expected)
        self.assertEqual(cs.step_bytes(reopened.img, TRACK_8, PATTERN_1, STEP_1 + 1),
                         bytes([72, 6, 1, 91, 7, 0xFF, 0, 0]))
        return reopened

    def test_accent_velocities_and_threshold_at_fixed_gate(self):
        cs = self.cs
        for velocity, accented in [(96, False), (99, False), (100, True), (127, True)]:
            with self.subTest(velocity=velocity):
                project = self.one_byte_edit(3, velocity)
                first = cs.step_bytes(project.img, TRACK_8, PATTERN_1, STEP_1)
                self.assertEqual((first[1], first[3]), (6, velocity))
                self.assertEqual(first[3] >= 100, accented)
                events = cs.song(project, locks=False).notes[TRACK_8]
                self.assertEqual([(n[0], n[1], n[4]) for n in events], [(0, 6, velocity), (6, 12, 91)])

    def test_slide_gate_overhang_at_fixed_velocity(self):
        cs = self.cs
        for gate, length, slides in [(6, 6, False), (7, 7, True)]:
            with self.subTest(gate=gate):
                project = self.one_byte_edit(1, gate)
                first = cs.step_bytes(project.img, TRACK_8, PATTERN_1, STEP_1)
                rate = cs.pattern_settings(project.img, TRACK_8, PATTERN_1)[2]
                pulses = cs.RATE_PULSES[rate]
                self.assertEqual((first[1], first[3], pulses), (gate, 96, 6))
                # Host rule for a populated step. Do not infer an ABI glide
                # from flattened MIDI export, which clips monophonic overlaps.
                actual_length = pulses * first[1] // 6
                self.assertEqual(actual_length, length)
                self.assertEqual(actual_length > pulses, slides)


if __name__ == "__main__":
    unittest.main()
