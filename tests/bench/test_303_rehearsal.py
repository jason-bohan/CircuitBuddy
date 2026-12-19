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
# Independent host contract: (rate index, pulses per step, shortest slide gate).
# engines-dev.md, "Step tools at format minor 2", at SDK_PIN.
SLIDE_BOUNDARIES = (
    (0, 2, 9), (1, 3, 8), (2, 4, 8), (3, 6, 7),
    (4, 8, 7), (5, 12, 7), (6, 16, 7), (7, 24, 7),
)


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


def fixture(cs, track_8_rate=3):
    """Synthetic RUSE image: first pattern, 16 forward steps, default 1/16."""
    image = bytearray(cs.SIZE)
    image[:12] = b"RUSE" + struct.pack("<II", cs.SIZE, 1)
    image[0x10:0x30] = b"303 FIXTURE".ljust(32)
    image[0x34:0x36] = bytes([120, 50])
    for track in range(8):
        base = cell_offset(cs, track, 0)
        image[base:base + 32 * 8] = bytes([0, 6, 0, 0, 7, 0xFF, 0, 0]) * 32
        rate = track_8_rate if track == TRACK_8 else 3
        image[base + 0x100:base + 0x104] = bytes([15, 0, rate, 0])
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

    def one_byte_edit(self, field, value, track_8_rate=3):
        cs = self.cs
        image = fixture(cs, track_8_rate)
        base = cell_offset(cs, TRACK_8, STEP_1)
        image[base + field] = value
        reopened = self.reopen(image)
        baseline = self.reopen(fixture(cs, track_8_rate))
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

    def test_slide_gate_overhang_at_each_native_rate(self):
        cs = self.cs
        self.assertEqual(tuple(cs.RATE_PULSES), tuple(row[1] for row in SLIDE_BOUNDARIES))
        for rate, pulses, minimum in SLIDE_BOUNDARIES:
            for gate in sorted({6, minimum - 1, minimum, 255}):
                with self.subTest(rate=rate, pulses=pulses, gate=gate):
                    project = self.one_byte_edit(1, gate, track_8_rate=rate)
                    first = cs.step_bytes(project.img, TRACK_8, PATTERN_1, STEP_1)
                    decoded = cs.pattern_settings(project.img, TRACK_8, PATTERN_1)
                    self.assertEqual(decoded, (15, 0, rate, 0))
                    self.assertEqual((first[1], first[3]), (gate, 96))
                    # The host decides a slide at a strict overhang, not on a
                    # gate that ends at the next onset. MIDI export alone
                    # cannot assert the native synth voice's tie/glide events.
                    overlap = cs.RATE_PULSES[decoded[2]] * first[1] // 6 - pulses
                    self.assertEqual(overlap > 0, gate >= minimum)
                    if gate in (6, minimum - 1):
                        self.assertEqual(overlap, 0)


if __name__ == "__main__":
    unittest.main()
