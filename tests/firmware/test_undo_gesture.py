"""FM-1 Undo gesture (Next playable slice 1 follow-up) on the native simulator.

Hold REC alone for 0.6 s on a synth track (Organ, Bass, WTS or its roll) and the FM-1 sends
gesture 6 (poly aftertouch AF 75 06) to the bridge, which undoes that lane's last take at the next
bar line (tests/engines/take-undo-gesture.mjs). The release after a hold sends nothing, so it cannot arm.
The primary WTS and assigned WTS tracks take it on the HOME synth page. A short tap, REC + PLAY,
the boot page before any synth track is focused, drum focus and the Kit page keep their old meaning.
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

    def test_wts_on_the_home_page_takes_the_gesture(self):
        # The primary WTS (track 2, wire slot 1; web/jacquard-live.js) and an assigned WTS track both show the
        # HOME synth page; both undo. Bass focused while HOME shows the synth page does not: you can't see that lane.
        self.replay(["wait 100", sysex(65, 1, 2), "wait 30", "expect cb_page 0", *HOLD,
                     sysex(74, SLOT, 2), sysex(65, SLOT, 2), "wait 30", "expect cb_page 0", *HOLD,
                     sysex(74, SLOT, 4), sysex(65, SLOT, 4), "wait 30", "expect cb_page 13", "tap HOME", "wait 30",
                     "expect cb_page 0", "out", "press REC", "wait 900", "release REC", "wait 50",
                     "expect_no_out " + UNDO, "expect_out " + ARM])

    def test_boot_page_drum_focus_and_kit_page_are_unchanged(self):
        # Before the bridge focuses a synth track, and with the drums focused, a long REC press is still a tap.
        self.replay(["wait 100", "expect cb_page 0", "out", "press REC", "wait 900", "release REC", "wait 50",
                     "expect_no_out " + UNDO, "expect_out " + ARM,
                     sysex(65, 1, 2), sysex(65, 0, 1), "wait 30", "out", "press REC", "wait 900", "release REC", "wait 50",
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
