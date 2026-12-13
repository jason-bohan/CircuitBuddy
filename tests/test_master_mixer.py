import subprocess
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from test_fm1_mvp import HOST

from test_chord_engine import run, sysex


class MasterMixer(unittest.TestCase):
    def test_native_glo_short_and_long_are_distinct_without_a_project(self):
        script = ["wait 100", "tap FX", "expect cb_page 1", "tap GLO",
                  "expect mixer_open 1", "tap GLO", "expect mixer_open 0",
                  "press GLO", "wait 800", "expect mixer_open 2",
                  "wait 900", "release GLO", "expect mixer_open 2",
                  "spin SELECT 1", "spin K1 -110", "spin K2 -110",
                  "tap SEL", "expect usbh 1", "tap SEL", "expect usbh 0",
                  "tap HOME", "expect mixer_open 0", "expect cb_page 1",
                  "tap GLO", "expect mixer_open 1", "expect mixer_selected 1",
                  "press GLO", "wait 800", "release GLO", "expect mixer_open 2",
                  "tap HOME", "expect mixer_open 1",
                  sysex(107, 1), "expect mixer_open 0", "expect cb_page 1"]
        result, _, _ = run(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_mixer_keeps_usb_notes_and_binds_knobs_to_their_slots(self):
        rack = sysex(87, 1,1,1, 2,1,2, *([0,0,0]*6))
        script = ["wait 100", rack, "tap EDIT", sysex(107,1),
                  sysex(65,1,2), "expect cb_page 0", "midi USB 9E 40 70"]
        def sample(name):
            return ["wait 280", f"wav {name}.wav", "wait 120", "wavstop"]
        script += sample("incoming") + [sysex(107,3,0,0), "expect mixer_level 100"]
        script += [sysex(107,3,1,4), "expect mixer_level 40",
                   sysex(107,3,1,4), "expect mixer_level 0", "expect mixer_return 100"]
        script += sample("muted") + [sysex(107,3,1,124), "midi USB 8E 40 00",
                                     "key 9 down"] + sample("keys") + ["key 9 up"]
        result,wavs,_ = run(script)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        peak=lambda name:max(map(abs,wavs[name][0]))
        self.assertGreater(peak("incoming"),200)
        self.assertLess(peak("muted"),4)
        self.assertGreater(peak("keys"),200)

    def test_strip_colour_changes_live_and_while_closed(self):
        rack = sysex(87, *([2, 1, 1] * 8))
        script = ["wait 100", rack, "tap GLO", "wait 100", "shot default.png",
                  sysex(107, 2, 3, 4), "wait 100", "shot live.png",
                  sysex(107, 2, 8, 4), sysex(107, 2, 3, 8), sysex(107, 2, 3),
                  "wait 100", "shot invalid.png", "tap GLO", sysex(107, 2, 3, 1),
                  "tap GLO", "wait 100", "shot reopened.png"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scene.txt"
            path.write_text("\n".join(script))
            result = subprocess.run([str(HOST), str(path), folder], cwd=folder,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            def image(name):
                with Image.open(Path(folder) / (name + ".png")) as shot:
                    return shot.convert("RGB")
            default, live = image("default"), image("live")
            for shot, rgb in [(default, (164,92,224)), (live, (104,216,132)),
                              (image("reopened"), (224,72,104))]:
                pixel = shot.getpixel((16,49+3*31+20))
                self.assertLessEqual(max(abs(a-b) for a,b in zip(pixel,rgb)), 7)
            self.assertEqual(live.tobytes(), image("invalid").tobytes())
            self.assertEqual(default.crop((0,49,240,142)).tobytes(),
                             live.crop((0,49,240,142)).tobytes())

    def test_both_shortcuts_and_live_levels(self):
        rack = sysex(87, 1, 2, 1, 2, 4, 2, 0, 0, 0, 7, 2, 1,
                     0, 0, 0, 0, 0, 0, 0, 0, 0, 8, 4, 1)
        def audio(name):
            return ["wait 220", f"wav {name}.wav", "wait 120", "wavstop"]

        script = ["wait 100", rack, "key 0 down", "tap GLO", "expect mixer_open 1",
                  "midi USB FA", "midi USB F8", "expect cb_page 0", "expect mixer_selected 1"]
        script += audio("wts") + ["spin K1 -110", "expect mixer_level 0"] + audio("muted")
        script += ["spin K1 110", "spin SELECT 2", "expect mixer_selected 3",
                   "spin K1 -110", "expect mixer_level 0"] + audio("other")
        script += ["spin K2 -110", "expect mixer_return 0"] + audio("bus")
        script += ["spin K2 110", "press GLO", "wait 800", "release GLO",
                   "expect mixer_open 2"] + audio("settings") + [
                   "tap HOME", "expect mixer_open 1", sysex(107, 0), "expect mixer_open 1",
                   sysex(107, 1), "expect mixer_open 0", "expect cb_page 0",
                   "key 0 up", "tap FX", sysex(107, 1), "expect mixer_open 1",
                   "tap GLO", "expect mixer_open 0", "expect cb_page 1"]
        result, wavs, _ = run(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        peak = lambda name: max(map(abs, wavs[name][0]))
        self.assertGreater(peak("wts"), 200)
        self.assertGreater(peak("other"), 200)
        self.assertGreater(peak("settings"), 200)
        self.assertLess(peak("muted"), 4)
        self.assertLess(peak("bus"), 4)
