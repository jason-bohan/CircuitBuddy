"""FM-1 side of the Buddy Grid synth keyboard (docs/SYNTH_PADS.md): the FM-1 reports its keyboard octave
(SysEx 88) on the bridge hello and on every OCT press, so the bridge can place the Rhythm's two octaves below it.
Run with the Linux host build: python platform/fm1-base/tools/build.py firmware --host."""
import unittest

from test_chord_engine import run, sysex


class SynthPads(unittest.TestCase):
    def test_octave_is_reported(self):
        script = ["wait 100", sysex(5, 1, 1, 1, 1, 1, 1, 1), "wait 20", "expect_sysex F0 7D 43 42 58 02 F7",
                  "tap OCT+", "wait 20", "expect_sysex F0 7D 43 42 58 03 F7",
                  "tap OCT-", "tap OCT-", "wait 20", "expect_sysex F0 7D 43 42 58 01 F7"]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)


if __name__ == "__main__":
    unittest.main()
