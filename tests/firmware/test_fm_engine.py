"""FM engine (type 6) on the native simulator: firmware/fm.h by OpenCode, wired by Claude Code.
Run with the Linux host build: python platform/fm1-base/tools/build.py firmware --host."""
import unittest

from test_chord_engine import run, sysex, tone_energy, hz, sample, values

CB_ENGINES, CB_FM = 9, 15


class FMEngine(unittest.TestCase):
    def test_local_fm_controls(self):
        # HOME, SEL opens the engine list; the local picks are WTS, Sampler, Resample, Bass, Chord, FM, Organ.
        script = ["wait 100", "tap HOME", "tap SEL", "spin SELECT 6", "wait 30", f"expect cb_page {CB_ENGINES}",
                  "tap SEL", "wait 30", f"expect cb_page {CB_FM}", "shot fm.png",
                  "expect fm_ratio 1", "spin K1 2", "wait 20", "expect fm_ratio 3",       # 1 -> 3/2 -> 2
                  "spin K1 -4", "wait 20", "expect fm_ratio 7",                           # wraps below 0
                  "spin K2 20", "wait 20", "expect fm_depth 84",
                  "tap SEL", "expect fm_feedback 32", "tap SEL", "expect fm_feedback 64",
                  "key 0 down", "wait 100", "expect fm_voices 1", "key 0 up", "wait 1500", "expect fm_voices 0"]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_second_knob_page_feedback_and_decay(self):
        # SELECT right: K1/K2 edit Feedback and Decay (page 2); SELECT left: Ratio and Depth again. Each turn
        # reports the whole patch on SysEx 84 (slot 3: ratio, depth, feedback, decay), and the page change
        # redraws in place without erasing the LCD.
        script = ["wait 100", sysex(74, 3, 6), sysex(65, 3, 6), "wait 30", f"expect cb_page {CB_FM}",
                  sysex(92, 3, 1, 64, 0, 48), "wait 30", "expect cb_knob_page 0", sample("panel_full_clears"),
                  "spin SELECT 1", "wait 30", "expect cb_knob_page 1", sample("panel_full_clears"), "shot fm2.png",
                  "spin K1 10", "wait 30", "expect fm_feedback 10", "expect fm_ratio 1",
                  "expect_sysex F0 7D 43 42 54 03 01 40 0A 30 F7",
                  "spin K2 -8", "wait 30", "expect fm_decay 40", "expect fm_depth 64",
                  "expect_sysex F0 7D 43 42 54 03 01 40 0A 28 F7",
                  "spin K1 200", "wait 30", "expect fm_feedback 127",                   # clamped, not wrapped
                  "tap ENV", "wait 30", "expect fm_decay 64",                          # the ENV tap still steps
                  "tap SEL", "wait 30", "expect fm_feedback 0",                        # SEL press still steps (wraps)
                  "spin SELECT 3", "wait 30", "expect cb_knob_page 1",                 # further right stays on 2
                  "spin SELECT -1", "wait 30", "expect cb_knob_page 0",
                  "spin K1 1", "wait 30", "expect fm_ratio 2", "expect fm_feedback 0",
                  "expect_sysex F0 7D 43 42 54 03 02 40 00 40 F7"]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        clears = values(out.stdout, "panel_full_clears")
        self.assertEqual(len(clears), 2, out.stdout)
        self.assertEqual(clears[0], clears[1], out.stdout)   # partial redraw: no full clear on the page flip

    def test_depth_zero_is_a_sine(self):
        # Ratio 1, depth 0, no feedback: the carrier alone. Key 0 at octave 2 is F3 (53).
        script = ["wait 100", "tap HOME", "tap SEL", "spin SELECT 6", "tap SEL", "spin K2 -127", "wait 20",
                  "expect fm_depth 0", "key 0 down", "wait 60", "wav sine.wav", "wait 200", "wavstop", "key 0 up"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["sine"]
        self.assertGreater(max(abs(v) for v in pcm), 500)
        f0, f2, f3 = (tone_energy(pcm, rate, hz(53) * k) for k in (1, 2, 3))
        self.assertGreater(f0, 20 * max(f2, f3), (f0, f2, f3))   # no harmonics to speak of

    def test_depth_adds_sidebands(self):
        # The same note at full depth: energy moves into the partials.
        script = ["wait 100", "tap HOME", "tap SEL", "spin SELECT 6", "tap SEL", "spin K2 127", "wait 20",
                  "key 0 down", "wait 30", "wav fm.wav", "wait 120", "wavstop", "key 0 up"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["fm"]
        f0, f2 = tone_energy(pcm, rate, hz(53)), tone_energy(pcm, rate, hz(53) * 2)
        self.assertGreater(f2, f0 / 20, (f0, f2))

    def test_slot_fm_from_the_bridge(self):
        # The bridge marks track 4 (slot 3) as FM, sets ratio 3 / depth 100, and plays through its channel (9).
        script = ["wait 100", sysex(74, 3, 6), sysex(65, 3, 6), "wait 30", f"expect cb_page {CB_FM}",
                  sysex(92, 3, 4, 100, 0, 48), "wait 30", "expect fm_ratio 4", "expect fm_depth 100",
                  "midi USB 99 3C 64", "wait 100", "expect fm_voices 1", "wav slot.wav", "wait 100", "wavstop",
                  "midi USB 89 3C 00", "wait 1500", "expect fm_voices 0",
                  "spin K1 1", "wait 30", "expect_sysex F0 7D 43 42 54 03 05 64 00 30 F7"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertGreater(max(abs(v) for v in wavs["slot"][0]), 500)


if __name__ == "__main__":
    unittest.main()
