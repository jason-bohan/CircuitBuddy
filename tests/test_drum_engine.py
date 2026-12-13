"""Run the Rhythm kit's C mixer natively with deterministic pack PCM."""
import ctypes as c
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DrumEngine(unittest.TestCase):
    def test_finished_voice_is_reused_before_stealing_and_mix_saturates(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "kit.so"
            subprocess.run(["cc", "-std=c11", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror",
                            str(ROOT / "rhythm-companion/drum-engine.c"), "-o", str(path)], check=True)
            lib = c.CDLL(str(path))
            pcm = c.POINTER(c.c_int16)
            lib.kit_hit.argtypes = [pcm, c.c_uint32, c.c_uint]
            lib.kit_render.argtypes = [pcm, c.c_uint]

            # Each sustained voice has a distinct level; voice 2 ends first.
            samples = [(c.c_int16 * length)(*[level] * length)
                       for level, length in [(100, 8), (200, 2), *((n, 8) for n in range(300, 1200, 100))]]
            for sample in samples[:8]:
                self.assertTrue(lib.kit_hit(sample, len(sample), 127))
            out = (c.c_int16 * 2)()
            lib.kit_render(out, 2)
            self.assertEqual(list(out), [3600, 3600])
            self.assertEqual(lib.kit_active(), 7)
            for sample, total in zip(samples[8:], (4300, 5200, 6000)):
                self.assertTrue(lib.kit_hit(sample, len(sample), 127))
                lib.kit_render(out, 1)
                # Reuse the finished slot, then steal the 100 and 300 tails in age order.
                self.assertEqual(out[0], total)
                self.assertEqual(lib.kit_active(), 8)

            lib.kit_clear()
            hot = (c.c_int16 * 2)(32000, -32000)
            for _ in range(8):
                self.assertTrue(lib.kit_hit(hot, len(hot), 127))
            lib.kit_render(out, 2)
            self.assertEqual(list(out), [32767, -32768])  # no wraparound at either rail
            lib.kit_render(out, 2)
            self.assertEqual(list(out), [0, 0])
            self.assertEqual(lib.kit_active(), 0)

    def test_concurrent_hit_and_render_at_block_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "drum_queue"
            subprocess.run(["cc", "-std=c11", "-O2", "-pthread", "-Wall", "-Wextra", "-Werror",
                            "rhythm-companion/drum-engine.c", "tests/drum_queue_threads.c",
                            "-o", str(exe)], cwd=ROOT, check=True)
            subprocess.run([str(exe)], check=True, timeout=15)

    def test_overlapping_one_shots_and_eight_voice_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "kit.so"
            subprocess.run(["cc", "-std=c11", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror",
                            str(ROOT / "rhythm-companion/drum-engine.c"), "-o", str(path)], check=True)
            lib = c.CDLL(str(path))
            pcm = c.POINTER(c.c_int16)
            lib.kit_hit.argtypes = [pcm, c.c_uint32, c.c_uint]
            lib.kit_render.argtypes = [pcm, c.c_uint]
            cymbal = (c.c_int16 * 64)(*range(1000, 1064))
            kick = (c.c_int16 * 2)(500, -500)
            out = (c.c_int16 * 4)()
            self.assertTrue(lib.kit_hit(cymbal, 64, 127))
            lib.kit_render(out, 4)
            self.assertTrue(lib.kit_hit(kick, 2, 127))
            lib.kit_render(out, 4)
            self.assertEqual(list(out), [1504, 505, 1006, 1007])
            self.assertEqual(lib.kit_active(), 1)
            lib.kit_clear()
            bank = [(c.c_int16 * 2)(i, i) for i in range(1, 17)]
            for sample in bank:
                self.assertTrue(lib.kit_hit(sample, 2, 127))
            self.assertEqual(lib.kit_active(), 0)  # waiting for the next block
            for sample in bank:
                self.assertTrue(lib.kit_hit(sample, 2, 127))
            self.assertFalse(lib.kit_hit(kick, 2, 127))  # full: keep older accepted hits
            lib.kit_render(out, 4)
            self.assertEqual(list(out), [sum(range(9, 17))]*2+[0, 0])
            self.assertEqual(lib.kit_active(), 0)
