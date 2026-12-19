"""Run the Rhythm kit's C mixer natively with deterministic pack PCM."""
import ctypes as c
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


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
                            "rhythm-companion/drum-engine.c", "tests/firmware/drum_queue_threads.c",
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

    def test_start_and_cutoff_shape_only_their_own_voice(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "kit.so"
            subprocess.run(["cc", "-std=c11", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror",
                            str(ROOT / "rhythm-companion/drum-engine.c"), "-o", str(path)], check=True)
            lib = c.CDLL(str(path))
            pcm = c.POINTER(c.c_int16)
            lib.kit_hit.argtypes = [pcm, c.c_uint32, c.c_uint]
            lib.kit_hit_shaped.argtypes = [pcm, c.c_uint32, c.c_uint, c.c_uint, c.c_uint]
            lib.kit_render.argtypes = [pcm, c.c_uint]
            lib.kit_receive.argtypes = [c.POINTER(c.c_uint8), c.c_uint, c.c_uint, c.c_void_p]
            # Alternating +/-8000: all high frequency, so a low-pass shows clearly.
            buzz = (c.c_int16 * 128)(*[8000 if i % 2 else -8000 for i in range(128)])
            ramp = (c.c_int16 * 128)(*range(128))

            def render(*hits, frames=128):
                lib.kit_clear()
                for args in hits:
                    self.assertTrue(lib.kit_hit_shaped(*args) if len(args) == 5 else lib.kit_hit(*args))
                out = (c.c_int16 * frames)()
                lib.kit_render(out, frames)
                return list(out)

            plain = render((buzz, 128, 127))
            self.assertEqual(plain, render((buzz, 128, 127, 0, 127)))  # defaults are the plain hit
            # Start 64 of 128 begins half way through the sample and ends with it.
            self.assertEqual(render((ramp, 128, 127, 64, 127)), list(range(64, 128)) + [0] * 64)
            dark = render((buzz, 128, 127, 0, 20))
            self.assertLess(max(map(abs, dark[8:])), 400)
            # Overlapping: a locked voice beside a plain one. The plain voice is sample-identical.
            both = render((buzz, 128, 127), (buzz, 128, 127, 0, 20))
            self.assertEqual([b - d for b, d in zip(both, dark)], plain)
            # The filter state belongs to the voice: the next plain hit is unaffected.
            self.assertEqual(render((buzz, 128, 127)), plain)
            self.assertFalse(lib.kit_hit_shaped(buzz, 128, 127, 128, 127))
            self.assertFalse(lib.kit_hit_shaped(buzz, 128, 127, 0, 128))

            class Sample(c.Structure):
                _fields_ = [("pcm", pcm), ("frames", c.c_uint32)]
            bank = (Sample * 128)()
            bank[5] = Sample(c.cast(ramp, pcm), 128)
            lib.kit_clear()
            msg = (c.c_uint8 * 11)(240, 125, 67, 66, 88, 0, 5, 127, 64, 127, 247)
            self.assertTrue(lib.kit_receive(msg, 11, 0, bank))
            out = (c.c_int16 * 4)()
            lib.kit_render(out, 4)
            self.assertEqual(list(out), [64, 65, 66, 67])
            bad = (c.c_uint8 * 11)(240, 125, 67, 66, 88, 0, 5, 127, 128, 127, 247)
            self.assertFalse(lib.kit_receive(bad, 11, 0, bank))
            self.assertFalse(lib.kit_receive(msg, 10, 0, bank))
            invalid_drive = (c.c_uint8 * 12)(240, 125, 67, 66, 88, 0, 5, 127, 0, 127, 128, 247)
            self.assertFalse(lib.kit_receive(invalid_drive, len(invalid_drive), 0, bank))

    def test_pack_switch_and_kit_clear_retires_old_samples_without_stale_reads(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "kit.so"
            subprocess.run(["cc", "-std=c11", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror",
                            str(ROOT / "rhythm-companion/drum-engine.c"), "-o", str(path)], check=True)
            lib = c.CDLL(str(path))
            pcm = c.POINTER(c.c_int16)
            lib.kit_render.argtypes = [pcm, c.c_uint]
            lib.kit_receive.argtypes = [c.POINTER(c.c_uint8), c.c_uint, c.c_uint, c.c_void_p]

            class Sample(c.Structure):
                _fields_ = [("pcm", pcm), ("frames", c.c_uint32)]

            def hit_msg(pack, slot, velocity=127):
                return (c.c_uint8 * 9)(240, 125, 67, 66, 88, pack, slot, velocity, 247)

            cymbal_a = (c.c_int16 * 64)(*range(1000, 1064))
            kick_a = (c.c_int16 * 4)(500, -500, 200, -200)
            bank_a = (Sample * 128)()
            bank_a[0] = Sample(c.cast(cymbal_a, pcm), 64)
            bank_a[1] = Sample(c.cast(kick_a, pcm), 4)

            lib.kit_clear()
            self.assertTrue(lib.kit_receive(hit_msg(0, 0), 9, 0, bank_a))
            out = (c.c_int16 * 8)()
            lib.kit_render(out, 4)
            self.assertEqual(list(out[:4]), [1000, 1001, 1002, 1003])
            self.assertEqual(lib.kit_active(), 1)

            # Enqueue hits in pack 0 that remain in the ring when retirement occurs.
            self.assertTrue(lib.kit_receive(hit_msg(0, 1), 9, 0, bank_a))
            self.assertTrue(lib.kit_receive(hit_msg(0, 0), 9, 0, bank_a))

            # Interface 1 retirement: clear drains queued hits and stops active voices before freeing/poisoning PCM.
            lib.kit_clear()
            self.assertEqual(lib.kit_active(), 0)
            for i in range(len(cymbal_a)):
                cymbal_a[i] = 30583
            for i in range(len(kick_a)):
                kick_a[i] = 30583

            lib.kit_render(out, 8)
            self.assertEqual(list(out), [0] * 8)
            self.assertEqual(lib.kit_active(), 0)

            # Publish pack 1: stale pack-0 messages and unassigned slots yield silence; pack-1 plays cleanly.
            snare_b = (c.c_int16 * 4)(111, 222, 333, 444)
            bank_b = (Sample * 128)()
            bank_b[0] = Sample(c.cast(snare_b, pcm), 4)
            self.assertFalse(lib.kit_receive(hit_msg(0, 0), 9, 1, bank_b))
            self.assertFalse(lib.kit_receive(hit_msg(1, 1), 9, 1, bank_b))
            self.assertTrue(lib.kit_receive(hit_msg(1, 0), 9, 1, bank_b))
            lib.kit_render(out, 8)
            self.assertEqual(list(out), [111, 222, 333, 444, 0, 0, 0, 0])
            self.assertEqual(lib.kit_active(), 0)
