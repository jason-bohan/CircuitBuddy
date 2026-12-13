import unittest

from test_chord_engine import run, sysex


class FormantPanel(unittest.TestCase):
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
