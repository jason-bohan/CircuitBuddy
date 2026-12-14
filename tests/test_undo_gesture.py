"""FM-1 Undo gesture (Next playable slice 1 follow-up) on the native simulator.

Hold REC alone for 0.6 s on an assigned synth lane (Organ, Bass or its roll) and the FM-1 sends
gesture 6 (poly aftertouch AF 75 06) to the bridge, which undoes that lane's last take at the next
bar line (tests/take-undo-gesture.mjs). The release after a hold sends nothing, so it cannot arm.
A short tap, REC + PLAY, the primary WTS page and the Kit page keep their old meaning.
The bridge answers on the cue band (SysEx 108). Run with the Linux host build:
python platform/fm1-base/tools/build.py firmware --host."""
import unittest

from test_chord_engine import run, sysex
from test_cue_band import BAND, MINT, WARN, KIT, band, near
from test_fm1_mvp import HOST
from test_visualizer import sample, values

SLOT = 3   # zero-based wire slot: track 4 on the panel
ORGAN = ["wait 100", sysex(74, SLOT, 7), sysex(65, SLOT, 7), "wait 30", "expect cb_page 16"]
UNDO, ARM = "USB AF 75 06", "USB AF 75 01"
HOLD = ["out", "press REC", "wait 700", "expect_out " + UNDO, "release REC", "wait 50",
        "expect_no_out " + ARM, "out"]


@unittest.skipUnless(HOST.is_file(), "build the CircuitBuddy host simulator first")
class UndoGesture(unittest.TestCase):
    def replay(self, script):
        result, wavs, _ = run(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("FAIL", result.stdout)
        return result.stdout, wavs

    def test_hold_rec_sends_undo_once_and_its_release_does_not_arm(self):
        self.replay(ORGAN + [
            "out", "press REC", "wait 500", "expect_no_out " + UNDO,     # not yet: under 0.6 s
            "wait 200", "expect_out " + UNDO, "out",
            "wait 1500", "expect_no_out " + UNDO,                       # one gesture per hold, not a repeat
            "release REC", "wait 50", "expect_no_out " + ARM, "expect_no_out USB AF 75 02",
            "tap REC", "wait 50", "expect_out " + ARM, "expect_no_out " + UNDO])   # a tap still arms

    def test_rec_play_and_play_keep_their_gestures_however_long_they_are_held(self):
        self.replay(ORGAN + [
            "out", "press REC", "press PLAY", "wait 900", "release REC", "release PLAY", "wait 50",
            "expect_out USB AF 75 03", "expect_no_out " + UNDO, "expect_no_out " + ARM,
            "out", "press PLAY", "wait 900", "release PLAY", "wait 50",
            "expect_out USB AF 75 02", "expect_no_out " + UNDO])

    def test_bass_and_an_assigned_roll_take_the_gesture(self):
        roll = sysex(57, 4, 0, 1, 0, 0, 5, 0, 0, 1, 60, 8, 64, 12, *([0] * 28))   # a stopped two-note phrase
        self.replay(["wait 100", sysex(74, SLOT, 4), sysex(65, SLOT, 4), "wait 30", "expect cb_page 13", *HOLD,
                     roll, "wait 30", "expect cb_page 10", *HOLD])

    def test_primary_wts_and_kit_pages_are_unchanged(self):
        # The primary WTS take lives in web/jacquard-live.js; the Kit page records drums. Neither undoes here.
        self.replay(["wait 100", "expect cb_page 0", "out", "press REC", "wait 900", "release REC", "wait 50",
                     "expect_no_out " + UNDO, "expect_out " + ARM,
                     sysex(*KIT), "wait 80", "expect cb_page 11", "out",
                     "press REC", "wait 900", "release REC", "wait 50",
                     "expect_no_out USB AF 75 10", "expect_no_out USB AF 75 16", "expect_out USB AF 75 0B"])

    def test_a_held_organ_note_keeps_sounding_through_the_hold(self):
        _, wavs = self.replay(ORGAN + [
            "master 2200", "key 0 down", "wait 90", "out", "press REC", "wait 700", "expect_out " + UNDO,
            "release REC", "wait 30", "expect_no_out USB 8E 35 00", "wav during.wav", "wait 100", "wavstop",
            "key 0 up", "wait 40", "expect_out USB 8E 35 00"])
        self.assertGreater(max(map(abs, wavs["during"][0])), 200, "the hold cut the held note")

    def test_the_bridge_band_shows_waiting_then_done_without_a_full_clear(self):
        from PIL import Image  # noqa: F401  (the shots need Pillow)
        import tempfile
        from pathlib import Path
        import subprocess
        script = ORGAN + [
            sample("panel_full_clears"), *HOLD,
            band(0, "Undo at next bar - Engine 4"), "wait 30", "expect cb_band 1", "shot waiting.png",
            band(1, "Undid last take - Engine 4"), "wait 30", "expect cb_band 2", "shot done.png",
            "wait 1600", "expect cb_band 0", sample("panel_full_clears")]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.txt"
            path.write_text("\n".join(script) + "\n")
            out = subprocess.run([str(HOST), str(path), tmp], cwd=tmp, capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            self.assertNotIn("FAIL", out.stdout)
            waiting = Image.open(Path(tmp) / "waiting.png").convert("RGB")
            done = Image.open(Path(tmp) / "done.png").convert("RGB")
        has = lambda image, colour: any(near(image.getpixel((x, y)), colour)
                                        for x in range(BAND[0], BAND[2]) for y in range(BAND[1], BAND[3]))
        self.assertTrue(has(waiting, WARN), "a waiting undo is amber, like a pending cue")
        self.assertTrue(has(done, MINT), "a landed undo is mint")
        clears = values(out.stdout, "panel_full_clears")
        self.assertEqual(clears[0], clears[1], "the band never clears the whole screen")


if __name__ == "__main__":
    unittest.main()
