"""Kit tone and per-hit locks (Next playable slice 6), natively.

The C mixer: an open cutoff is bit-exact with the version 1 path, Start skips a
fraction of the sample, a lock on one voice never touches a voice beside it, and
malformed tone pairs are refused. The FM-1: Kit page K2 sends the relative cutoff
move the bridge turns into a base edit or a held hit's lock.
"""
import ctypes as c
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / "firmware/build/host/circuitbuddy_host"


def mixer(tmp):
    path = Path(tmp) / "kit.so"
    subprocess.run(["cc", "-std=c11", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror",
                    str(ROOT / "rhythm-companion/drum-engine.c"), "-o", str(path)], check=True)
    lib = c.CDLL(str(path))
    pcm = c.POINTER(c.c_int16)
    lib.kit_hit.argtypes = [pcm, c.c_uint32, c.c_uint]
    lib.kit_hit_tone.argtypes = [pcm, c.c_uint32, c.c_uint, c.c_uint, c.c_uint]
    lib.kit_render.argtypes = [pcm, c.c_uint]
    return lib


def render(lib, frames):
    out = (c.c_int16 * frames)()
    lib.kit_render(out, frames)
    return list(out)


class KitTone(unittest.TestCase):
    def test_open_tone_is_bit_exact_start_skips_and_cutoff_darkens(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = mixer(tmp)
            saw = (c.c_int16 * 256)(*[(i * 2731) % 20000 - 10000 for i in range(256)])
            lib.kit_hit(saw, 256, 100)
            plain = render(lib, 256)
            self.assertTrue(lib.kit_hit_tone(saw, 256, 100, 0, 127))
            self.assertEqual(render(lib, 256), plain)          # open = version 1 output

            self.assertTrue(lib.kit_hit_tone(saw, 256, 100, 64, 127))
            self.assertEqual(render(lib, 128), plain[128:])     # Start 64 = half way in
            self.assertEqual(render(lib, 8), [0] * 8)

            self.assertTrue(lib.kit_hit_tone(saw, 256, 100, 0, 40))
            dark = render(lib, 256)
            rough = lambda s: sum((b - a) ** 2 for a, b in zip(s, s[1:]))
            self.assertLess(rough(dark), rough(plain) / 10)
            for bad in [(128, 127), (0, 128)]:
                self.assertFalse(lib.kit_hit_tone(saw, 256, 100, *bad))

    def test_locked_voice_leaves_its_neighbour_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = mixer(tmp)
            kick = (c.c_int16 * 64)(*[(-1) ** i * (3000 + 40 * i) for i in range(64)])
            hat = (c.c_int16 * 64)(*[(i * 977) % 6000 - 3000 for i in range(64)])
            lib.kit_hit(hat, 64, 127)
            alone = render(lib, 64)
            lib.kit_hit(hat, 64, 127)
            self.assertTrue(lib.kit_hit_tone(kick, 64, 127, 32, 20))
            both = render(lib, 64)
            lib.kit_hit_tone(kick, 64, 127, 32, 20)
            locked = render(lib, 64)
            # At full velocity the mix is a plain sum per frame (no clipping at these levels):
            # the hat's share of the mix is exactly its solo render.
            self.assertEqual([b - k for b, k in zip(both, locked)], alone)

    def test_hit_packets_with_tone_pairs(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = mixer(tmp)

            class Sample(c.Structure):
                _fields_ = [("pcm", c.POINTER(c.c_int16)), ("frames", c.c_uint32)]
            data = (c.c_int16 * 128)(*range(0, 1280, 10))
            bank = (Sample * 128)()
            bank[3] = Sample(c.cast(data, c.POINTER(c.c_int16)), 128)
            lib.kit_receive.argtypes = [c.c_char_p, c.c_uint, c.c_uint, c.POINTER(Sample)]
            send = lambda *m: lib.kit_receive(bytes(m), len(m), 0, bank)
            head = (240, 125, 67, 66, 88, 0, 3, 127)
            self.assertTrue(send(*head, 1, 64, 247))
            self.assertEqual(render(lib, 4), [640, 650, 660, 670])
            render(lib, 128)
            for bad in [(3, 10, 247), (1, 10, 1, 20, 247), (1, 247), (1, 128, 247),
                        (1, 10, 2, 20, 1, 5, 247), (1, 10, 2, 20, 0)]:
                self.assertFalse(send(*head, *bad), bad)
            self.assertTrue(send(*head, 2, 127, 1, 0, 247))   # explicit defaults, either order
            self.assertEqual(render(lib, 3), [0, 10, 20])


@unittest.skipUnless(HOST.exists(), "needs the host simulator: build.py firmware --host")
class KitPageKnob(unittest.TestCase):
    def test_k2_on_kit_page_sends_relative_cutoff(self):
        names = ["Kick", "Snare", "Hat", "Clap", "Tom", "Cowbell", "Jacquard", "Ride"]
        kit = [59, 0]
        for name in names:
            kit.extend([len(name), *name.encode()])
        sysex = "sysex " + bytes([240, 125, 67, 66, *kit, 247]).hex(" ")
        script = ["wait 100", sysex, "wait 80", "expect cb_page 11", "out",
                  "spin K2 -3", "wait 20", "expect_out USB AF 78 3D",
                  "spin K2 2", "wait 20", "expect_out USB AF 78 42",
                  "tap HOME", "wait 60", "out", "spin K2 4", "wait 20", "expect_no_out USB AF 78 44"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "kit.txt"
            path.write_text("\n".join(script) + "\n")
            subprocess.run([str(HOST), str(path), folder], check=True, cwd=folder)


if __name__ == "__main__":
    unittest.main()
