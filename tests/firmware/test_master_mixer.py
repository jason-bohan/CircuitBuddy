import array
import re
import subprocess
import tempfile
import unittest
import wave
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

    def test_opening_mixer_replaces_track_fx_without_closing_its_editor(self):
        script = ["wait 100", sysex(80,7,5,0), sysex(74,2,2), sysex(65,2,2),
                  "key 7 down", "wait 30", "expect_out USB 9E 3C 64", "out",
                  "tap FX", "expect cb_page 0", "expect cb_track_fx 2",
                  # Settings is a temporary overlay, unlike switching to Mixer.
                  "press GLO", "wait 800", "release GLO", "expect mixer_open 2",
                  "expect cb_track_fx 2", "tap HOME", "expect mixer_open 0",
                  "expect cb_track_fx 2",
                  "tap GLO", "expect mixer_open 1", "expect cb_track_fx 0",
                  "tap GLO", "expect mixer_open 0", "expect cb_page 0",
                  "expect cb_track_fx 0", "expect_no_out USB 8E 3C 00",
                  # The Rhythm gesture uses the same mixer handoff.
                  "tap FX", "expect cb_track_fx 2", sysex(107,1),
                  "expect mixer_open 1", "expect cb_track_fx 0", sysex(107,1),
                  "expect mixer_open 0", "expect cb_page 0", "expect cb_track_fx 0",
                  "expect_no_out USB 8E 3C 00", "key 7 up", "wait 30",
                  "expect_out USB 8E 3C 00", "out",
                  # An unavailable FX panel must not return over Bass either.
                  sysex(74,3,4), sysex(65,3,4), "tap FX", "expect cb_page 13",
                  "expect cb_track_fx 1", "tap GLO", "expect mixer_open 1",
                  "expect cb_track_fx 0", "tap GLO", "expect mixer_open 0",
                  "expect cb_page 13", "expect cb_track_fx 0"]
        result, _, _ = run(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_confirmed_reload_resets_only_slot_trims(self):
        # WTS 3 plus an Organ on 4. Reset must keep the held Organ, its
        # recorder feedback and ARP mode, the rack, pan, and FM-1 Out.
        rack = sysex(87, 1,1,1, 2,1,1, 2,1,1, 7,1,2, 2,1,1, 2,1,1, 2,1,1, 2,1,1)
        script = ["wait 100", "master 1800", sysex(80,2,5,0), sysex(74,2,2),
                  sysex(74,3,7), sysex(65,3,7), rack, sysex(107,5,1,0),
                  sysex(109,3,7,2), "expect cb_arp_mode 2",
                  sysex(110,3,7,1), "expect cb_record_lamp 1",
                  "midi USB 99 45 64", "wait 100",
                  "tap GLO", "expect mixer_selected 3", "spin K2 -18",
                  sysex(107,8,2,32), "spin SELECT -3"]
        for slot in range(8):
            # Set every trim with the same path as the SELECTed encoder.
            script += ["spin K1 -37", "expect mixer_level 63"]
            if slot<7:
                script += ["spin SELECT 1"]
        script += ["out", "sysex_out", sysex(107,10,2,6), sysex(107,10,3,5),
                   sysex(107,10,2), "wait 40", "expect mixer_level 63",
                   "sysex_out", sysex(107,10,2,5), "wait 60",
                   "expect mixer_open 1", "expect mixer_return 82",
                   "expect cb_page 16", "expect cb_arp_mode 2", "expect cb_record_lamp 1",
                   "expect_no_out USB 8E 45 00",
                   "wav held.wav", "wait 100", "wavstop",
                   "expect_sysex F0 7D 43 42 6B 09 " + "64 " * 8 + "52 F7",
                   "sysex_out", "spin SELECT -7"]
        for slot in range(8):
            script += ["expect mixer_level 100"]
            if slot==2:
                script += ["expect mixer_pan -32"]
            if slot<7:
                script += ["spin SELECT 1"]
        script += ["midi USB 89 45 00", "wait 600", "wav released.wav", "wait 100", "wavstop"]
        result, wavs, _ = run(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.count("sysex< F0 7D 43 42 6B 06 "), 1)  # Initial kit K1 turn only.
        self.assertGreater(max(map(abs,wavs["held"][0])), 200)
        self.assertLess(max(map(abs,wavs["released"][0])), 5)

    def test_confirmed_reload_does_not_finish_a_native_capture(self):
        script = ["wait 100", sysex(80,2,5,0), sysex(74,4,3), sysex(65,4,3),
                  "expect cb_take_count 0", "tap ENV", "key 7 down", "wait 80",
                  "expect cb_record_lamp 2", sysex(107,10,2,5),
                  "wait 90", "expect cb_record_lamp 2", "key 7 up",
                  "tap ENV", "expect cb_record_lamp 0", "expect cb_take_count >100"]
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

    def test_native_pan_isolated_after_wts_chorus_and_keeps_level(self):
        rack=sysex(87,1,1,1, 2,1,1, 2,1,2, 2,1,1, 4,1,1, *([0,0,0]*3))

        def render(a,b,pan,chorus=0):
            script=["wait 100","master 1000",sysex(80,1,2,0),rack,
                    sysex(74,2,2),sysex(74,3,2),sysex(74,4,4),
                    sysex(81,2,28,chorus,70),sysex(81,3,70,0,70),
                    sysex(107,8,2,1), # closed: valid addressed turn ignored
                    "tap GLO","expect mixer_open 1","expect mixer_selected 2",
                    "expect mixer_pan 0",
                    sysex(107,8,0,1),sysex(107,8,1,1),sysex(107,8,4,1),
                    sysex(107,8,2,0),sysex(107,8,9,1),"expect mixer_pan 0",
                    sysex(107,8,2,64+pan//2),sysex(107,8,2,64+pan//2),
                    f"expect mixer_pan {pan}","expect mixer_level 100","expect mixer_return 100"]
            # Every host MIDI command advances one block; match phases and
            # frame counts by sending zero velocity for the silent lane.
            script += ["midi USB 92 3C "+("5A" if a else "00"),
                       "midi USB 93 48 "+("5A" if b else "00")]
            script+=["wait 300","wav mix.wav","wait 100","wavstop",
                     "spin SELECT 1","expect mixer_selected 3","expect mixer_pan 0",
                     "expect mixer_level 100","spin SELECT -1",
                     sysex(107,3,2,61),"expect mixer_level 97", f"expect mixer_pan {pan}",
                     "tap GLO","expect mixer_open 0","tap GLO",f"expect mixer_pan {pan}",
                     sysex(80,1,2,0),f"expect mixer_pan {pan}",
                     sysex(80,1,3,0),rack,sysex(74,2,2),"expect mixer_pan 0","expect mixer_level 100"]
            with tempfile.TemporaryDirectory() as folder:
                path=Path(folder)/"pan.txt";path.write_text("\n".join(script)+"\n")
                result=subprocess.run([str(HOST),str(path),folder],cwd=folder,capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                with wave.open(str(Path(folder)/"mix.wav"),"rb") as wav:
                    self.assertEqual(wav.getnchannels(),2)
                    pcm=array.array("h",wav.readframes(wav.getnframes()))
                    return pcm[0::2],pcm[1::2]

        base=render(True,False,0)
        self.assertEqual(base[0],base[1])
        left=render(True,False,-100);right=render(True,False,100)
        self.assertEqual(left[0],base[0]);self.assertEqual(right[1],base[1])
        self.assertTrue(any(base[0]))
        self.assertFalse(any(left[1]));self.assertFalse(any(right[0]))
        baseline_b=render(False,True,0)
        self.assertTrue(any(baseline_b[0]))
        self.assertEqual(baseline_b,render(False,True,-100))
        mix=render(True,True,-100)
        self.assertEqual(mix[1],baseline_b[1],"panning A doesn't suppress B in the other channel")
        # The assigned WTS's wet right channel is also balanced; no shared-bus leak.
        wet=render(True,False,0,chorus=1)
        wet_left=render(True,False,-100,chorus=1)
        self.assertNotEqual(wet[0],wet[1])
        self.assertEqual(wet_left[0],wet[0]);self.assertFalse(any(wet_left[1]))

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

    def test_output_boost_setting_raises_the_whole_output(self):
        # The simulator is deterministic, so each run keeps the same timeline: a press is
        # 80 ms, and the 0 dB run waits that long instead. Only the setting differs.
        def take(presses, waits):
            script = ["wait 100", "key 0 down", "expect mixer_boost 0",
                      "press GLO", "wait 800", "release GLO", "expect mixer_open 2", "spin SELECT 5"]
            script += ["tap SEL"] * presses + ["wait 80"] * waits
            script += [f"expect mixer_boost {presses % 5}", "expect usbh 0", "tap HOME", "expect mixer_open 0",
                       "wait 300", "wav out.wav", "wait 300", "wavstop", "key 0 up"]
            result, wavs, _ = run(script)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            pcm = wavs["out"][0]
            return (sum(s * s for s in pcm) / len(pcm)) ** .5
        flat = take(0, 5)
        self.assertGreater(flat, 100)
        # +6 dB and +12 dB on a single part, which stays under the soft clip's knee.
        self.assertAlmostEqual(take(2, 3) / flat, 10 ** (6 / 20), delta=.02)
        self.assertAlmostEqual(take(4, 1) / flat, 10 ** (12 / 20), delta=.04)
        # A fifth press comes back round to 0 dB.
        self.assertAlmostEqual(take(5, 0) / flat, 1, delta=.002)

    def test_settings_shows_output_boost(self):
        # Third Settings row; its value changes in place and the other two rows stay put.
        script = ["wait 100", "press GLO", "wait 800", "release GLO", "expect mixer_open 2",
                  "spin SELECT 5", "wait 100", "shot flat.png", "tap SEL", "tap SEL", "tap SEL",
                  "expect mixer_boost 3", "wait 100", "shot boost.png"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scene.txt"
            path.write_text("\n".join(script))
            result = subprocess.run([str(HOST), str(path), folder], cwd=folder,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            def image(name):
                with Image.open(Path(folder) / (name + ".png")) as shot:
                    return shot.convert("RGB")
            flat, boost = image("flat"), image("boost")
            self.assertEqual(flat.crop((0, 49, 240, 150)).tobytes(), boost.crop((0, 49, 240, 150)).tobytes())
            self.assertNotEqual(flat.crop((0, 153, 240, 195)).tobytes(), boost.crop((0, 153, 240, 195)).tobytes())
            # The selected row is framed in sky blue, like the others when chosen.
            self.assertLessEqual(max(abs(x - y) for x, y in zip(boost.getpixel((8, 153)), (104, 195, 216))), 40)


class MixerTrimReport(unittest.TestCase):
    """107/9: one frame with all eight slot trims and FM-1 Out, so a view need not wait for SELECT."""

    @staticmethod
    def reports(script):
        """Run script; each "mark NAME" collects the 107/9 frames sent since the previous mark."""
        body = []
        for line in script:
            body += ["sysex_out", f"echo @{line[5:]}@"] if line.startswith("mark ") else [line]
        result, _, _ = run(body)
        tokens = re.split(r"@(\w+)@", result.stdout)
        groups = {mark: [bytes.fromhex(m) for m in re.findall(r"sysex< (F0 7D 43 42 6B 09 [0-9A-F ]+F7)", text)]
                  for text, mark in zip(tokens[0::2], tokens[1::2])}
        return result, groups

    def test_report_carries_every_trim_and_follows_changes(self):
        # kit, WTS (focus), empty, Bass, empty x3, WTS: slot 3 is never selected below.
        rack = sysex(87, 1,1,1, 2,1,2, 0,0,0, 4,1,1, 0,0,0, 0,0,0, 0,0,0, 2,1,1)
        burst = []
        for _ in range(10):
            burst += [sysex(107, 3, 1, 63), "wait 4"]
        script = ["wait 100", rack, "wait 50", "mark boot", sysex(107, 9), "wait 50", "mark asked",
                  sysex(107, 1), "wait 50", "mark opened",
                  sysex(107, 3, 3, 54), "wait 50", "mark unselected",
                  "mark burst_start", *burst, "wait 100", "mark burst",
                  "spin K2 -3", "wait 50", "mark output",
                  "wait 300", "mark idle",
                  sysex(107, 1), "expect mixer_open 0", sysex(80, 0, 1, 0), "wait 50", "mark project"]
        result, got = self.reports(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        frame = lambda *trims: bytes([240, 125, 67, 66, 107, 9, *trims, 247])
        self.assertEqual(got["boot"], [], "nothing changed: no unsolicited report")
        self.assertEqual(got["asked"], [frame(*[100] * 9)], "a request answers with all trims")
        self.assertEqual(got["opened"], [frame(*[100] * 9)], "opening the mixer reports")
        self.assertEqual(got["unselected"], [frame(100, 100, 100, 90, 100, 100, 100, 100, 100)],
                         "an unselected slot's trim reaches the report without SELECT")
        # Ten turns over ~40 ms: rate-limited to a few frames; the last carries the final trim.
        self.assertLessEqual(len(got["burst_start"]) + len(got["burst"]), 3)
        self.assertEqual(got["burst"][-1], frame(100, 90, 100, 90, 100, 100, 100, 100, 100))
        self.assertEqual(len(got["output"]), 1)
        self.assertEqual(got["output"][0][:14], frame(100, 90, 100, 90, 100, 100, 100, 100, 100)[:14])
        self.assertLess(got["output"][0][14], 100, "K2 changes FM-1 Out in the report")
        self.assertEqual(got["idle"], [], "no change, no frames")
        self.assertEqual(got["project"], [frame(*[100] * 8, got["output"][0][14])],
                         "a project load resets slot trims and reports them, mixer closed")
