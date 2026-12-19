"""Formant's four FM-1 knob pages (firmware/formant-panel.h, firmware/formant-state.h) on the native simulator.

A SELECT turn steps Voice, Envelope, Tail/Tone and Texture, as on Bass. Each page's K1/K2 go out as
SysEx 105 deltas (F0 7D 43 42 69 <control> <64+delta> F7), the message today's Formant controls use:
control 1 Vowel, 2 Attack, 4..9 Decay, Sustain, Release, Shift, Bandwidth, Breath (CC 23..28). The bridge
(web/formant-live.js) applies them to native Track 8 and returns the values: 104,1 for preset/vowel/attack,
104,4 (a known-mask, then six values) for the rest. SEL press steps the preset.
Run with the Linux host build: python platform/fm1-base/tools/build.py firmware --host."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_chord_engine import run, sysex, sample, values
from test_fm1_mvp import HOST

CB_FORMANT = 17
OPEN = sysex(104, 0, 9, 50, 40, 0)                      # Robot, vowel 50, attack 40
EXTRAS = sysex(104, 4, 63, 48, 80, 70, 88, 44, 72)      # decay, sustain, release, shift, bandwidth, breath
PAGES = [(1, 7), (2, 4), (5, 6), (8, 9)]                # each page's K1 and K2 control numbers


def sent(stdout):
    """The Formant control frames printed by each "sysex_out", in order, one list per call."""
    blocks, current = [], None
    for line in stdout.splitlines():
        if line.startswith("  ok cb_knob_page"):
            current = []
            blocks.append(current)
        elif line.startswith("  sysex<") and current is not None:
            frame = [int(b, 16) for b in line.split("<", 1)[1].split()]
            if frame[:5] == [0xF0, 0x7D, 0x43, 0x42, 0x69]:
                current.append(tuple(frame[5:7]))
    return blocks


class FormantPages(unittest.TestCase):
    def test_select_steps_four_pages_and_entry_starts_on_voice(self):
        script = ["wait 100", OPEN, EXTRAS, "wait 40", f"expect cb_page {CB_FORMANT}", "expect cb_knob_page 0",
                  "spin SELECT 1", "wait 30", "expect cb_knob_page 1",
                  "spin SELECT 1", "wait 30", "expect cb_knob_page 2",
                  "spin SELECT 1", "wait 30", "expect cb_knob_page 3",
                  "spin SELECT 5", "wait 30", "expect cb_knob_page 3",        # further right stays on Texture
                  "spin SELECT -2", "wait 30", "expect cb_knob_page 1",
                  "spin SELECT -9", "wait 30", "expect cb_knob_page 0",
                  "spin SELECT 2", "wait 30", "expect cb_knob_page 2",
                  # The bridge closes the view; reopening starts on Voice again.
                  sysex(104, 2), "wait 30", "expect cb_page 0", OPEN, "wait 30",
                  f"expect cb_page {CB_FORMANT}", "expect cb_knob_page 0"]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_select_turn_no_longer_sends_a_preset(self):
        # SELECT turned the preset before the pages; now only SEL press does, wrapping after the 16th.
        script = ["wait 100", OPEN, EXTRAS, "wait 40", "sysex_out", "spin SELECT 1", "wait 30",
                  sample("cb_knob_page"), "sysex_out",
                  "tap SEL", "wait 30", sample("cb_knob_page"), "sysex_out",
                  sysex(104, 1, 15, 50, 40, 0), "wait 30", "expect formant_preset 15",
                  "tap SEL", "wait 30", sample("cb_knob_page"), "sysex_out",
                  "expect cb_page 17"]                                          # SEL did not leave or preview
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(sent(out.stdout), [[], [(0, 65)], [(0, 64 - 15)]])

    def test_each_knob_sends_its_pages_macro(self):
        script = ["wait 100", OPEN, EXTRAS, "wait 40", "sysex_out"]
        for page in range(4):
            if page:
                script += ["spin SELECT 1", "wait 30"]
            script += ["spin K1 3", "wait 30", sample("cb_knob_page"), "sysex_out",
                       "spin K2 -2", "wait 30", sample("cb_knob_page"), "sysex_out"]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        want = []
        for k1, k2 in PAGES:
            want += [[(k1, 67)], [(k2, 62)]]
        self.assertEqual(sent(out.stdout), want)
        self.assertEqual(values(out.stdout, "cb_knob_page"), [0, 0, 1, 1, 2, 2, 3, 3])

    def test_mixer_owns_select_without_editing_the_preset_or_panel(self):
        script = ["wait 100", OPEN, EXTRAS, "wait 40", "tap GLO", "expect mixer_open 1", "sysex_out",
                  "spin SELECT 1", "tap SEL", "wait 30", sample("cb_knob_page"), "sysex_out",
                  "tap GLO", "expect mixer_open 0", "expect cb_page 17", "expect cb_knob_page 0"]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(sent(out.stdout), [[], []])

    def test_bridge_values_update_the_page(self):
        # 104,4 stores the six macros and which ones the bridge has seen; malformed frames are ignored.
        script = ["wait 100", OPEN, "wait 30", "expect formant_known 0",
                  sysex(104, 4, 8, 0, 0, 0, 100, 0, 0), "wait 30",
                  "expect formant_known 8", "expect formant_shift 100",
                  sysex(104, 4, 64, 0, 0, 0, 1, 0, 0), sysex(104, 4, 63, 0, 0, 0, 128, 0, 0),
                  sysex(104, 4, 63, 0, 0, 0, 1, 0), "wait 30",
                  "expect formant_known 8", "expect formant_shift 100",
                  EXTRAS, "wait 30", "expect formant_known 63", "expect formant_shift 88"]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_no_full_clears_on_flips_turns_or_updates(self):
        script = ["wait 100", OPEN, EXTRAS, "wait 40", sample("panel_full_clears")]
        for _ in range(3):
            script += ["spin SELECT 1", "wait 30", "spin K1 2", "spin K2 -1", "wait 30",
                       sysex(104, 4, 63, 40, 90, 60, 70, 30, 100), "wait 30", EXTRAS, "wait 30"]
        script += ["spin SELECT -3", "wait 30", sysex(104, 1, 3, 90, 20, 1), "wait 30",
                   sample("panel_full_clears")]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        before, after = values(out.stdout, "panel_full_clears")
        self.assertEqual(before, after, out.stdout)

    @unittest.skipUnless(HOST.is_file(), "build the CircuitBuddy host simulator first")
    def test_page_flips_repaint_in_place(self):
        from PIL import Image
        script = ["wait 100", OPEN, EXTRAS, "wait 40", "shot page0.png"]
        for page in (1, 2, 3):
            script += ["spin SELECT 1", "wait 30", f"shot page{page}.png"]
        script += [sysex(104, 4, 63, 48, 80, 70, 88, 44, 10), "wait 30", "shot breath.png",
                   sysex(104, 4, 63, 48, 80, 70, 88, 120, 10), "wait 30", "shot wide.png",
                   EXTRAS, "spin SELECT -3", "wait 30", "shot back.png",
                   sysex(104, 4, 55, 48, 80, 70, 0, 44, 72), "wait 30", "shot noshift.png"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pages.txt"
            path.write_text("\n".join(script) + "\n")
            subprocess.run([str(HOST), str(path), tmp], cwd=tmp, check=True, capture_output=True)

            def frame(name):
                with Image.open(Path(tmp) / (name + ".png")) as im:
                    return im.convert("RGB")
            pages = [frame(f"page{i}") for i in range(4)]
            chrome = [(0, 0, 240, 50), (0, 206, 240, 240)]   # header and title, keycaps
            stage, k1, k2 = (8, 50, 232, 152), (8, 156, 116, 200), (124, 156, 232, 200)
            for box in chrome:
                self.assertEqual(len({p.crop(box).tobytes() for p in pages}), 1, box)
            for box in (stage, k1, k2):
                self.assertEqual(len({p.crop(box).tobytes() for p in pages}), 4, box)
            # Flipping back to Voice paints exactly what it showed on arrival.
            self.assertEqual(frame("back").tobytes(), pages[0].tobytes())
            # Texture: Breath and Bandwidth change the stage and their control only.
            breath, wide = frame("breath"), frame("wide")
            self.assertNotEqual(breath.crop(stage).tobytes(), pages[3].crop(stage).tobytes())
            self.assertNotEqual(breath.crop(k2).tobytes(), pages[3].crop(k2).tobytes())
            self.assertEqual(breath.crop(k1).tobytes(), pages[3].crop(k1).tobytes())
            self.assertNotEqual(wide.crop(stage).tobytes(), breath.crop(stage).tobytes())
            self.assertNotEqual(wide.crop(k1).tobytes(), breath.crop(k1).tobytes())
            for box in chrome:
                self.assertEqual(breath.crop(box).tobytes(), pages[3].crop(box).tobytes())
            # Voice: an unobserved Shift reads "--" and drops its bar; the vowel control is untouched.
            noshift = frame("noshift")
            self.assertNotEqual(noshift.crop(k2).tobytes(), pages[0].crop(k2).tobytes())
            self.assertNotEqual(noshift.crop((8, 147, 232, 152)).tobytes(), pages[0].crop((8, 147, 232, 152)).tobytes())
            self.assertEqual(noshift.crop(k1).tobytes(), pages[0].crop(k1).tobytes())


if __name__ == "__main__":
    unittest.main()
