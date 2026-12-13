import unittest

from test_chord_engine import run, sysex


class MasterMixer(unittest.TestCase):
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
                   "expect mixer_open 1", sysex(107, 0), "expect mixer_open 1",
                   sysex(107, 1), "expect mixer_open 0", "expect cb_page 0",
                   "key 0 up", "tap FX", sysex(107, 1), "expect mixer_open 1",
                   "tap GLO", "expect mixer_open 0", "expect cb_page 1"]
        result, wavs, _ = run(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        peak = lambda name: max(map(abs, wavs[name][0]))
        self.assertGreater(peak("wts"), 200)
        self.assertGreater(peak("other"), 200)
        self.assertLess(peak("muted"), 4)
        self.assertLess(peak("bus"), 4)
