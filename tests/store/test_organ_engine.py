import tempfile
import re
import subprocess
import unittest
from pathlib import Path

from test_chord_engine import hz, run, sysex, tone_energy
from test_project_store import project_store as store


class OrganEngine(unittest.TestCase):
    def test_rhythm_start_controls_active_organ_without_blanking_panel(self):
        script = ["wait 100", sysex(5, 1, 1, 1, 1, 1, 1, 1), "tap HOME", "tap SEL",
                  "spin SELECT 5", "tap SEL", "wait 40", "expect panel_full_clears 3",
                  "expect_sysex F0 7D 43 42 63 01 F7", "midi USB B3 16 60",
                  "wait 30", "expect organ_speed 96", "expect cb_scan 32",
                  sysex(100, 30), sysex(101, 60), "wait 30", "expect organ_speed 26", "spin K2 1",
                  "expect organ_speed 27", "expect panel_full_clears 3",
                  "tap HOME", "expect_sysex F0 7D 43 42 63 00 F7",
                  sysex(100, 127), "midi USB B3 16 50", "wait 30", "expect organ_speed 27",
                  "expect cb_scan 80", "expect panel_full_clears 4"]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_rotor_only_updates_one_lcd_band(self):
        enter = ["wait 100", "tap HOME", "tap SEL", "spin SELECT 5", "tap SEL", "wait 40"]
        def blits(change):
            out, _, _ = run(enter + change + ["wait 80"])
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            return int(re.search(r"(\d+) blits", out.stdout + out.stderr)[1])
        self.assertEqual(blits(["spin K2 4"]) - blits([]), 1)

    def test_portable_voice_engine(self):
        source = Path(__file__).resolve().parents[1] / "firmware" / "organ_test.c"
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder) / "organ-test"
            subprocess.run(["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", str(source), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)

    def test_local_keyboard_and_panel(self):
        script = ["wait 100", "tap HOME", "tap SEL", "spin SELECT 5", "tap SEL",
                  "expect cb_page 16", "expect organ_stops 1", "spin K1 -1", "spin K2 63",
                  "expect organ_stops 0", "expect organ_speed 63", "key 0 down", "key 7 down",
                  "wait 100", "wav dyad.wav", "wait 300", "wavstop", "key 0 up", "key 7 up"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["dyad"]
        for note in (53, 60):
            self.assertGreater(tone_energy(pcm, rate, hz(note)), 20)

    def test_sequenced_slot_survives_focus_change(self):
        script = ["wait 100", sysex(74, 3, 7), sysex(65, 3, 7), sysex(98, 3, 2, 70),
                  "wait 30", "expect organ_stops 2", "expect organ_speed 70",
                  "tap REC", "expect_out USB AF 75 01",
                  "spin K2 1", "wait 30", "expect_sysex F0 7D 43 42 61 03 02 47 F7",
                  sysex(65, 2, 4), "midi USB 99 45 64", "wait 100",
                  "wav on.wav", "wait 200", "wavstop", "midi USB 89 45 00", "wait 100",
                  "wav off.wav", "wait 100", "wavstop", sysex(65, 3, 7), "wait 20",
                  "expect organ_speed 71"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertGreater(max(map(abs, wavs["on"][0])), 250)
        self.assertLess(max(map(abs, wavs["off"][0])), 5)

    def test_store_accepts_only_valid_organ_patch(self):
        slot = {"type": 7, "patch": [3, 127], "phrase": {"version": 1, "bars": 1, "notes": {}, "automation": {}}}
        store.check_engines([None, None, slot], {})
        song = {"engines": [None, None, slot]}
        rhythm = {"pack": "Buddy Backbeat", "slot": 6, "sample_digests": {}}
        with tempfile.TemporaryDirectory() as folder:
            store.save(Path(folder), song, rhythm)
            self.assertEqual(store.load(Path(folder), rhythm), (song, 1, False))
        for patch in ([4, 0], [0, 128], [1], [True, 0]):
            with self.assertRaises(store.ProjectError):
                store.check_engines([None, None, dict(slot, patch=patch)], {})
