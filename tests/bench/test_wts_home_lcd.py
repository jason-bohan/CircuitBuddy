"""The native WTS Home renders the focused synth's scan on its real LCD."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from PIL import Image

from test_fm1_mvp import HOST


@unittest.skipUnless(HOST.is_file(), "build the FM-1 host first")
class WtsHomeLcd(unittest.TestCase):
    def test_led_lettering_and_scan_follow_real_controls(self):
        script = [
            "wait 250", "sysex F0 7D 43 42 05 F7", "tap HOME", "wait 60",
            "expect cb_page 0", "midi USB B5 16 00", "wait 60",
            "expect cb_scan 0", "shot low.png",
            "spin K2 60", "expect cb_scan 60", "expect_out USB B0 16 3C",
            "wait 60", "shot mid.png",
            "wait 1000", "shot idle.png",
            "midi USB B5 16 7F", "expect cb_scan 127", "wait 60", "shot high.png",
            "tap FX", "expect cb_page 1", "wait 60", "shot fx.png",
            "tap HOME", "expect cb_page 0", "wait 60", "shot back.png", "expect xruns 0",
        ]
        with tempfile.TemporaryDirectory() as path:
            folder = Path(path)
            commands = folder / "wts-home.txt"
            commands.write_text("\n".join(script) + "\n")
            result = subprocess.run([str(HOST), str(commands), str(folder)], cwd=folder,
                                    capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            def frame(name):
                with Image.open(folder / (name + ".png")) as image:
                    self.assertEqual(image.size, (240, 240))
                    return image.convert("RGB")

            low, mid, idle, high, fx, back = map(frame, ("low", "mid", "idle", "high", "fx", "back"))
            # First row of the dotted W: lit, three absent, lit.
            def lime(x, y):
                r, g, b = mid.getpixel((x, y))
                return r > 145 and g > 160 and b < 145
            self.assertEqual([lime(13 + 4*i, 25) for i in range(5)],
                             [True, False, False, False, True])
            for bounds in [(8, 50, 232, 151), (160, 170, 222, 199)]:
                self.assertEqual(len({pic.crop(bounds).tobytes() for pic in (low, mid, high)}), 3)
            # Read the vector segment centers; don't just check that the
            # digit image happens to change.
            centers = [(7,2),(13,7),(13,17),(7,22),(1,17),(1,7),(7,12)]
            def segments(pic, place):
                x = 201 - place*19
                total = 0
                for i, (dx,dy) in enumerate(centers):
                    r,g,b = pic.getpixel((x+dx,171+dy))
                    if r > 145 and g > 160 and b < 145:
                        total |= 1 << i
                return total
            self.assertEqual([segments(low, i) for i in range(3)], [0x3f,0,0])
            self.assertEqual([segments(mid, i) for i in range(3)], [0x3f,0x7d,0])
            self.assertEqual([segments(high, i) for i in range(3)], [0x07,0x5b,0x06])
            self.assertEqual(mid.tobytes(), idle.tobytes())
            self.assertEqual(high.tobytes(), back.tobytes())
            self.assertNotEqual(high.tobytes(), fx.tobytes())

    def test_unfocused_wts_patch_and_unmapped_knobs_do_not_change_home(self):
        def sysex(*body):
            return "sysex " + bytes((240,125,67,66,*body,247)).hex(" ")

        script = [
            "wait 250", sysex(5), "tap HOME", sysex(65, 2, 2), "wait 60",
            sysex(82, 2, 22, 43), "wait 60", "expect cb_scan 43", "shot focus.png",
            sysex(82, 3, 22, 89), "spin K1 5", "spin K3 8", "spin K4 -7",
            "wait 300", "expect cb_scan 43", "shot unchanged.png",
            sysex(82, 2, 22, 89), "wait 60", "expect cb_scan 89", "shot changed.png",
            "expect xruns 0",
        ]
        with tempfile.TemporaryDirectory() as path:
            folder = Path(path)
            commands = folder / "wts-focus.txt"
            commands.write_text("\n".join(script) + "\n")
            result = subprocess.run([str(HOST), str(commands), str(folder)], cwd=folder,
                                    capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual((folder / "focus.png").read_bytes(), (folder / "unchanged.png").read_bytes())
            self.assertNotEqual((folder / "focus.png").read_bytes(), (folder / "changed.png").read_bytes())
