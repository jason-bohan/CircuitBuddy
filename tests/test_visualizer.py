"""FM-1 Visualizer (Next playable slice 2) on the native host simulator.

firmware/visualizer-state.h and firmware/visualizer-panel.h: LFO opens and closes a
beat/bar view driven by the MIDI clock; the page underneath (here Kick Trim) keeps its
exact values. The redraw checks hold the budget measured before any audio-reactive
motion: a running clock never clears the screen and repaints at most 16 small
rectangles a beat.

Run with the Linux host build: python platform/fm1-base/tools/build.py firmware --host."""
import math
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_chord_engine import sysex
from test_fm1_mvp import HOST, packet

PULSES_PER_BEAT = 24
BLITS_PER_BEAT = 16          # 4 x (two ticks + step readout) + two arcs + beat number + bar readout
PIXELS_PER_BEAT = 20000      # measured 12,788 at most (25.6 KB of RGB565); headroom, not a target


def kick_trim():
    """Open the Kick in the sample editor (Trim) and move its Out marker."""
    name = b"00_KICK"
    peaks = []
    for x in range(100):
        a = int(55 * math.exp(-x / 29))
        peaks += [63 - a, 64 + a]
    frames = 10452
    data = []
    for start in range(0, frames, 160):
        block = []
        for i in range(start, min(start + 160, frames)):
            n = int(24000 * math.exp(-5 * i / frames) * math.cos(i * .12)) & 65535
            block += [n & 127, (n >> 7) & 127, n >> 14]
        data.append(packet(34, 1, start // 160 + 1, block))
    data.append(packet(35, 1, len(data) + 1, []))
    header = [frames & 127, frames >> 7, 0, 34, 44, 1, *peaks]
    return ["wait 120", sysex(5, 1, 1), sysex(52, 0, 10, 0, 127, len(name), *name, *peaks, 1), "wait 60",
            packet(33, 1, 0, header), *data, "spin K2 -18", "spin K1 7", "wait 60"]


def clock(pulses, ms=21):
    """MIDI clock at about 119 BPM: one pulse every 21 ms, so each frame sees at most one."""
    return [line for _ in range(pulses) for line in ("midi USB F8", f"wait {ms}")]


def run(script):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "t.txt"
        path.write_text("\n".join(script) + "\n")
        out = subprocess.run([str(HOST), str(path), tmp], cwd=tmp, capture_output=True, text=True)
        shots = {f.stem: f.read_bytes() for f in Path(tmp).glob("*.png")}
        return out, shots


def values(out, name):
    """Every reading of `expect NAME >-1` in order (the simulator prints what it got)."""
    return [int(v) for v in re.findall(rf"ok {name} == (-?\d+)", out.stdout)]


@unittest.skipUnless(HOST.is_file(), "build the CircuitBuddy host simulator first")
class Visualizer(unittest.TestCase):
    def test_lfo_opens_and_returns_to_the_exact_kick_trim(self):
        script = kick_trim() + ["expect cb_page 8", "expect visualizer_open 0", "expect cb_trim_in >-1",
                                "expect cb_trim_out >-1", "shot before.png",
                                "tap LFO", "wait 40", "expect visualizer_open 1", "expect cb_page 8",
                                # knobs, SELECT and page buttons must not reach the page underneath
                                "spin K1 9", "spin K2 -9", "spin SELECT 3", "tap SEL", "tap SAVE", "tap HOME",
                                "tap EDIT", "tap SEQ", "wait 40", "expect visualizer_open 1", "expect cb_page 8",
                                "expect cb_editor_loop 0",
                                "tap LFO", "wait 40", "expect visualizer_open 0", "expect cb_page 8",
                                "expect cb_trim_in >-1", "expect cb_trim_out >-1", "shot after.png",
                                # and the Trim knobs work again at once
                                "spin K2 -1", "expect cb_trim_out >-1"]
        out, shots = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        trim_in, trim_out = values(out, "cb_trim_in"), values(out, "cb_trim_out")
        self.assertGreater(trim_in[0], 0)                      # the test really moved both markers
        self.assertLess(trim_out[0], 16383)
        self.assertEqual(trim_in[0], trim_in[1])
        self.assertEqual(trim_out[0], trim_out[1])
        self.assertLess(trim_out[2], trim_out[1])
        self.assertEqual(shots["before"], shots["after"])      # the same picture, pixel for pixel

    def test_beat_and_bar_follow_midi_clock(self):
        def at(bar, beat, step):
            return [f"expect visualizer_bar {bar}", f"expect visualizer_beat {beat}", f"expect visualizer_step {step}"]
        script = kick_trim() + ["tap LFO", "wait 40"]
        script += clock(30) + at(1, 1, 1)                      # idle clock while stopped does not move it
        script += ["midi USB FA"] + clock(1) + at(1, 1, 1)    # Start: the first pulse is bar 1, beat 1
        script += clock(PULSES_PER_BEAT) + at(1, 2, 5)
        script += clock(PULSES_PER_BEAT * 3 - 12) + at(1, 4, 15)
        script += clock(6) + at(1, 4, 16) + clock(6) + at(2, 1, 1) + ["shot bar2.png"]
        script += ["midi USB FC"] + clock(48) + at(2, 1, 1)   # Stop holds the position
        script += ["midi USB FB"] + clock(PULSES_PER_BEAT) + at(2, 2, 5)   # Continue resumes it
        script += ["midi USB FA"] + clock(1) + at(1, 1, 1)    # Start rewinds
        script += ["tap LFO", "wait 40", "expect visualizer_open 0"] + clock(PULSES_PER_BEAT * 4)
        script += ["tap LFO", "wait 40"] + at(2, 1, 1)        # it kept counting while closed
        out, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_running_clock_redraw_is_bounded(self):
        beats = 16                                             # four bars
        script = kick_trim() + ["tap LFO", "wait 40", "midi USB FA", "wait 30",
                                "expect panel_full_clears >-1", "expect visualizer_blits >-1",
                                "expect visualizer_px >-1"]
        for _ in range(beats):
            script += clock(PULSES_PER_BEAT) + ["expect panel_full_clears >-1", "expect visualizer_blits >-1",
                                                "expect visualizer_px >-1"]
        out, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        clears, blits, px = (values(out, k) for k in ("panel_full_clears", "visualizer_blits", "visualizer_px"))
        self.assertEqual(len(set(clears)), 1, clears)          # no full-screen clear while the clock runs
        per_beat = [b - a for a, b in zip(blits, blits[1:])]
        pixels = [b - a for a, b in zip(px, px[1:])]
        # The first beat also repaints header and stage once for Start (the accent turns from grey).
        self.assertLessEqual(max(per_beat[1:]), BLITS_PER_BEAT, per_beat)
        self.assertLessEqual(max(pixels[1:]), PIXELS_PER_BEAT, pixels)
        self.assertGreater(min(per_beat), 0, per_beat)         # it does move
        print(f"\nVisualizer redraw, {beats} beats of MIDI clock: blits/beat {per_beat[1:]}, "
              f"pixels/beat max {max(pixels[1:])} ({2 * max(pixels[1:])} bytes), Start repaint {per_beat[0]} blits")

    def test_partial_redraw_matches_full_redraw_and_reference(self):
        """After 21 sixteenths of small repaints the screen equals a fresh full draw of the same
        position and design/system/screens/16-visualizer.png (bar 2, beat 2, step 6)."""
        from io import BytesIO
        from PIL import Image
        script = kick_trim() + ["tap LFO", "wait 40", "midi USB FA"] + clock(PULSES_PER_BEAT * 5 + 7)
        script += ["expect visualizer_bar 2", "expect visualizer_beat 2", "expect visualizer_step 6",
                   "shot partial.png", "expect panel_full_clears >-1",
                   "tap LFO", "wait 40", "tap LFO", "wait 40", "expect panel_full_clears >-1", "shot full.png"]
        out, shots = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        clears = values(out, "panel_full_clears")
        self.assertEqual(clears[1] - clears[0], 2)             # closing and reopening: one clear each
        partial, full = (Image.open(BytesIO(shots[k])).convert("RGB") for k in ("partial", "full"))
        self.assertEqual(partial.tobytes(), full.tobytes())
        reference = Image.open(HOST.parents[3] / "design/system/screens/16-visualizer.png").convert("RGB")
        self.assertEqual(partial.tobytes(), reference.tobytes())

    def test_whole_lcd_blits_match_the_panel_count(self):
        """Nothing else draws behind the Visualizer: the simulator's own LCD count agrees."""
        def lcd(pulses):
            out, _ = run(kick_trim() + ["tap LFO", "wait 40", "midi USB FA"] + clock(pulses, 21) + ["wait 400"])
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            return int(re.search(r"(\d+) blits", out.stdout)[1])
        # Same simulated time; 4 beats of clock against none (Start alone also repaints 3 bands).
        quiet = lcd(0)
        moving = lcd(PULSES_PER_BEAT * 4)
        self.assertLessEqual(moving - quiet, 3 + 4 * BLITS_PER_BEAT)

    def test_keys_keep_playing_the_page_underneath(self):
        from test_chord_engine import hz, tone_energy, run as run_audio
        script = ["wait 100", "tap HOME", "tap SEL", "spin SELECT 5", "tap SEL", "expect cb_page 16",
                  "tap LFO", "wait 40", "expect visualizer_open 1", "expect organ_stops 1",
                  "spin K1 -1", "expect organ_stops 1", "key 0 down", "wait 100", "wav organ.wav", "wait 300",
                  "wavstop", "key 0 up", "tap LFO", "expect visualizer_open 0", "expect cb_page 16"]
        out, wavs, _ = run_audio(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["organ"]
        self.assertGreater(tone_energy(pcm, rate, hz(53)), 20)


if __name__ == "__main__":
    unittest.main()
