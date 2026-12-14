"""Chord engine on the native simulator (firmware/chord.h, docs/CHORD_ENGINE.md).
Run with the Linux host build: python platform/fm1-base/tools/build.py firmware --host."""
import array
import math
import re
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

from test_fm1_mvp import HOST

CB_ENGINES, CB_CHORD = 9, 14


def sysex(*body):
    return "sysex " + bytes([240, 125, 67, 66, *body, 247]).hex(" ")


def run(script):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "t.txt"
        path.write_text("\n".join(script))
        out = subprocess.run([str(HOST), str(path), tmp], cwd=tmp, capture_output=True, text=True)
        wavs = {}
        for f in Path(tmp).glob("*.wav"):
            with wave.open(str(f), "rb") as w:
                pcm = array.array("h", w.readframes(w.getnframes()))
                wavs[f.stem] = (pcm[::w.getnchannels()], w.getframerate())
        midi = (Path(tmp) / "midi_out.txt").read_text() if (Path(tmp) / "midi_out.txt").exists() else ""
        return out, wavs, midi


def sample(name):
    return f"expect {name} >-1"   # always passes; its "ok" line carries the value (as in test_visualizer.py)


def values(stdout, name):
    return [int(v) for v in re.findall(rf"^  ok {name} == (-?\d+)", stdout, re.M)]


def tone_energy(pcm, rate, freq):
    """Magnitude at one frequency (a single Hann-windowed DFT bin), normalised by length."""
    n = len(pcm)
    w = [0.5 - 0.5 * math.cos(2 * math.pi * i / (n - 1)) for i in range(n)]   # Hann: little leakage between semitones
    re = sum(w[i] * pcm[i] * math.cos(2 * math.pi * freq * i / rate) for i in range(n))
    im = sum(w[i] * pcm[i] * math.sin(2 * math.pi * freq * i / rate) for i in range(n))
    return math.hypot(re, im) / n


def hz(pitch):
    return 440 * 2 ** ((pitch - 69) / 12)


class ChordEngine(unittest.TestCase):
    def test_local_chord_from_the_engine_picker(self):
        # HOME, SEL opens the engine picker; the fifth entry is Chord.
        script = ["wait 100", "tap HOME", "tap SEL", "spin SELECT 4", "wait 30", f"expect cb_page {CB_ENGINES}",
                  "tap SEL", "wait 30", f"expect cb_page {CB_CHORD}", "shot chord.png",
                  "spin K1 3", "spin K2 1", "wait 30", "expect chord_quality 3", "expect chord_voicing 1",
                  "tap SEL", "expect chord_strum 1", "tap SEL", "tap SEL", "tap SEL", "expect chord_strum 0",
                  "spin K2 -1", "wait 20",
                  "key 0 down", "wait 120", "expect chord_voices 4", "wav maj7.wav", "wait 200", "wavstop",
                  "key 0 up", "wait 900", "expect chord_voices 0"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["maj7"]
        self.assertGreater(max(abs(v) for v in pcm), 500)          # audible
        self.assertLess(max(abs(v) for v in pcm), 32767)            # not clipping

    def test_chord_tones_are_in_the_audio(self):
        # The same Maj7 on key 0: the four chord tones carry far more energy than notes outside the chord.
        script = ["wait 100", "tap HOME", "tap SEL", "spin SELECT 4", "tap SEL", "spin K1 3", "wait 20",
                  "key 0 down", "wait 150", "wav c.wav", "wait 250", "wavstop", "key 0 up"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["c"]
        # Octave 2: key 0 is F3 (53), so Fmaj7 = 53, 57, 60, 64. Each chord tone must stand well above the
        # note a semitone below it; those neighbours are not harmonics of any chord tone.
        for tone in (53, 57, 60, 64):
            self.assertGreater(tone_energy(pcm, rate, hz(tone)), 3 * tone_energy(pcm, rate, hz(tone - 1)), tone)

    def test_slot_chord_from_the_bridge(self):
        # Bridge assigns Chord to track 4 (slot 3, engine 5), sets Min7 and Drop 2, then plays through
        # the slot's channel, as for Bass: track 4 is channel 9.
        rack = [1, 2, 1, 2, 4, 1, 0, 0, 0, 5, 1, 2] + [0] * 12
        script = ["wait 100", sysex(87, *rack), sysex(65, 3, 5), "wait 30", f"expect cb_page {CB_CHORD}",
                  sysex(96, 3, 4, 2, 0, 90), "wait 30", "expect chord_quality 4", "expect chord_voicing 2",
                  "midi USB 99 3C 64", "wait 120", "expect chord_voices 4", "wav slot.wav", "wait 120", "wavstop",
                  "midi USB 89 3C 00", "wait 900", "expect chord_voices 0",
                  "spin K1 1", "wait 30", "expect_sysex F0 7D 43 42 5F 03 05 02 00 5A F7"]
        out, wavs, midi = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertGreater(max(abs(v) for v in wavs["slot"][0]), 500)
        # Turning K1 on a slot's Chord page reported the new patch to the bridge (command 95): checked by
        # expect_sysex in the script (slot 3, quality 5, voicing 2, strum 0, tone 90).

    def test_second_knob_page_strum_and_tone(self):
        # SELECT right: K1 Strum, K2 Tone; SELECT left: Quality and Voicing again. Each turn reports the patch on
        # SysEx 95 (slot 3: quality, voicing, strum, tone); SEL press still steps Strum.
        rack = [1, 2, 1, 2, 4, 1, 0, 0, 0, 5, 1, 2] + [0] * 12
        script = ["wait 100", sysex(87, *rack), sysex(65, 3, 5), "wait 30", f"expect cb_page {CB_CHORD}",
                  sysex(96, 3, 4, 2, 0, 90), "wait 30", "expect cb_knob_page 0", sample("panel_full_clears"),
                  "spin SELECT 1", "wait 30", "expect cb_knob_page 1", sample("panel_full_clears"), "shot chord2.png",
                  "spin K1 2", "wait 30", "expect chord_strum 2", "expect chord_quality 4",
                  "expect_sysex F0 7D 43 42 5F 03 04 02 02 5A F7",
                  "spin K2 -30", "wait 30", "expect chord_tone 60", "expect chord_voicing 2",
                  "expect_sysex F0 7D 43 42 5F 03 04 02 02 3C F7",
                  "spin K1 9", "wait 30", "expect chord_strum 3",                      # clamped at Slow down
                  "spin K2 100", "wait 30", "expect chord_tone 127",
                  "tap SEL", "wait 30", "expect chord_strum 0",                        # SEL press still steps
                  "spin SELECT -1", "wait 30", "expect cb_knob_page 0",
                  "spin K2 1", "wait 30", "expect chord_voicing 3", "expect chord_tone 127",
                  "expect_sysex F0 7D 43 42 5F 03 04 03 00 7F F7"]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        clears = values(out.stdout, "panel_full_clears")
        self.assertEqual(len(clears), 2, out.stdout)
        self.assertEqual(clears[0], clears[1], out.stdout)   # partial redraw: no full clear on the page flip


if __name__ == "__main__":
    unittest.main()
