import unittest
import tempfile
import subprocess
from pathlib import Path

from test_project_store import project_store as store

from test_chord_engine import run, sysex
from test_fm1_mvp import HOST


class FormantPanel(unittest.TestCase):
    def test_optional_assignment_in_saved_project(self):
        slot = {"type": 8, "phrase": {"version": 1, "bars": 1, "notes": {}, "automation": {}}}
        song = {"engines": [None, None, None, slot]}
        rhythm = {"pack": "Buddy Backbeat", "slot": 1, "sample_digests": {}}
        with tempfile.TemporaryDirectory() as folder:
            store.save(Path(folder), song, rhythm)
            self.assertEqual(store.load(Path(folder), rhythm), (song, 1, False))
        with self.assertRaises(store.ProjectError):
            store.check_engines([None, None, slot, slot], {})

    def test_hosted_engine_in_slot_four(self):
        script = [sysex(104, 3, 1), sysex(67, 3, 7), "spin SELECT 1", "wait 40",
                  "tap SEL", "wait 40", "expect_sysex F0 7D 43 42 42 03 08 F7"]
        result, _, _ = run(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(HOST.is_file(), "build the CircuitBuddy host simulator first")
    def test_presets_change_the_sculpture_without_moving_controls(self):
        from PIL import Image
        script = ["wait 100"]
        for preset in range(16):
            script += [sysex(104, int(preset != 0), preset, 64, 41, 0),
                       "wait 40", f"shot shape{preset}.png"]
        script += [sysex(104, 1, 9, 127, 41, 0), "wait 40", "shot sweep.png"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "formant.txt"
            path.write_text("\n".join(script) + "\n")
            subprocess.run([str(HOST), str(path), tmp], cwd=tmp, check=True,
                           capture_output=True)
            def capture(name):
                with Image.open(Path(tmp) / (name + ".png")) as im:
                    return im.convert("RGB")
            frames = [capture(f"shape{i}") for i in range(16)]
            silhouette = (66, 52, 229, 123)  # main sculpture, not title or signature
            controls = (0, 153, 240, 206)
            ruler = (8, 123, 232, 152)
            self.assertGreaterEqual(len({f.crop(silhouette).tobytes() for f in frames}), 12)
            for box in (controls, ruler):
                self.assertEqual(len({f.crop(box).tobytes() for f in frames}), 1)
            kids = frames[12]
            # Each vowel position gets an actual singer, not a small illustrated corner.
            for center in (26, 73, 120, 167, 214):
                tile = kids.crop((center-14, 68, center+15, 109))
                self.assertGreater(sum(max(px) > 110 for px in tile.getdata()), 110, center)
            sweep = capture("sweep")
            self.assertNotEqual(sweep.crop(silhouette).tobytes(), frames[9].crop(silhouette).tobytes())
            self.assertEqual(sweep.crop((120, 153, 240, 206)).tobytes(),
                             frames[9].crop((120, 153, 240, 206)).tobytes())

    def test_live_updates_stay_on_page_and_release_on_exit(self):
        show = sysex(104, 0, 9, 21, 64, 1)
        script = ["wait 100", show, "wait 60", "expect cb_page 17", "expect formant_preset 9",
                  sysex(104, 1, 16, 2, 3, 0), "expect formant_morph 21",
                  sysex(104, 1, 9, 102, 64, 0), "midi USB F8", "wait 60",
                  "expect cb_page 17", "expect formant_morph 102",
                  "spin K1 2", "wait 40", "expect_sysex F0 7D 43 42 69 01 42 F7",
                  "tap HOME", "wait 40", "expect_sysex F0 7D 43 42 69 03 41 F7",
                  sysex(104, 1, 0, 0, 0, 0), "expect cb_page 0"]
        result, _, _ = run(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
