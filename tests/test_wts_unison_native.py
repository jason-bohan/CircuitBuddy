"""Native WTS Unison: real devices controls and PCM from the compiled FM-1 host."""
from array import array
from pathlib import Path
import subprocess
import tempfile
import unittest
import wave

from test_chord_engine import tone_energy
from test_fm1_mvp import HOST

MIDI_IN = "midi USB 9E 45 64"
MIDI_OUT = "midi USB 8E 45 00"


class NativeUnisonProof(unittest.TestCase):
    def test_dry_parity_two_real_detunes_and_mono_width(self):
        def capture(config):
            with tempfile.TemporaryDirectory() as path:
                folder = Path(path)
                input_file = folder / "unison.txt"
                input_file.write_text("\n".join([
                    "wait 90", "sysex F0 7D 43 42 41 01 02 F7", "tap HOME",
                    "tap FX", "spin K1 -4", "spin SELECT 1", "expect wu_view 1",
                    *config, "tap HOME", MIDI_IN,
                    "wait 200", "wav unison.wav", "wait 3500", MIDI_OUT,
                    "wait 250", "wavstop", "expect xruns 0",
                ]) + "\n")
                proc = subprocess.run([str(HOST), str(input_file), path], cwd=path,
                                      capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                with wave.open(str(folder / "unison.wav"), "rb") as f:
                    self.assertEqual((f.getframerate(), f.getnchannels()), (44100, 2))
                    audio = array("h", f.readframes(f.getnframes()))
                return audio[::2], audio[1::2]

        def config(enabled, mix, spread):
            return [f"spin K1 {mix-64}", f"spin K2 {spread-127}",
                    *(['tap SEL'] if enabled else []), f"expect wu_enabled {enabled}"]

        dry = capture(config(0, 0, 127))
        zero = capture(config(1, 0, 127))
        bypass = capture(config(0, 127, 127))
        wet = capture(config(1, 127, 127))
        narrow = capture(config(1, 127, 0))
        self.assertEqual(dry, zero)
        self.assertEqual(dry, bypass)
        self.assertEqual(narrow[0], narrow[1], "zero Spread has no stereo side signal")

        f_down, f_up = [440 * 2 ** (cents / 1200) for cents in (-12, 12)]
        def energy(samples, hz):
            return tone_energy(samples[4410:4410 + 132300], 44100, hz)

        self.assertGreater(energy(dry[0], 440), 10)
        self.assertGreater(energy(wet[0], f_down), 10)
        self.assertGreater(energy(wet[1], f_up), 10)
        self.assertGreater(energy(wet[0], f_down), 20 * max(energy(wet[0], 440), energy(wet[0], f_up)))
        self.assertGreater(energy(wet[1], f_up), 20 * max(energy(wet[1], 440), energy(wet[1], f_down)))
        self.assertGreater(energy(narrow[0], f_down), 10)
        self.assertGreater(energy(narrow[0], f_up), 10)
        self.assertLess(max(map(abs, wet[0][-2205:])), 12)

    def test_assigned_wts_is_not_doubled_when_primary_unison_is_on(self):
        def sysex(*data):
            return "sysex " + bytes([240, 125, 67, 66, *data, 247]).hex(" ")

        def run(enabled):
            with tempfile.TemporaryDirectory() as path:
                folder = Path(path)
                p = folder / "assigned.script"
                p.write_text("\n".join([
                    "wait 100", "master 2200", sysex(65, 1, 2), "tap HOME",
                    "tap FX", "spin SELECT 1", "spin K1 63",
                    *(['tap SEL'] if enabled else []), f"expect wu_enabled {enabled}",
                    "tap HOME", sysex(74, 2, 2), sysex(81, 2, 32, 0, 70),
                    "midi USB 92 3C 64", "wait 100", "wav assigned.wav",
                    "wait 450", "wavstop", "expect xruns 0",
                ]) + "\n")
                proc = subprocess.run([str(HOST), str(p), path], cwd=path, capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                with wave.open(str(folder / "assigned.wav"), "rb") as f:
                    return array("h", f.readframes(f.getnframes()))

        before = run(0)
        self.assertTrue(any(before))
        self.assertEqual(before, run(1))

    def test_knobs_and_sel_drive_the_sounding_insert(self):
        from PIL import Image

        def grab(name):
            return [f"wav {name}.wav", "wait 2300", "wavstop", f"shot {name}.png"]
        seq = [
            "wait 90", "sysex F0 7D 43 42 41 01 02 F7", "tap HOME", "tap FX",
            "spin K1 -4", "expect cb_chorus 0", "wait 70", "shot chorus.png",
            "spin SELECT 1", "expect wu_view 1", "expect wu_enabled 0",
            "spin K1 63", "expect wu_mix 127", "spin K2 -127", "expect wu_width 0",
            "spin K3 5", "expect wu_cents 17",
            "spin K4 -63", "expect wu_trim 64",
            "spin K2 127", "tap SEL", "expect wu_enabled 1", MIDI_IN,
            "wait 100", *grab("detuned_trim"),
            "spin K3 -5", "spin K4 63", "expect wu_cents 12", "expect wu_trim 127",
            "wait 100", *grab("detuned_full"),
            "spin K4 -63", "wait 100", *grab("detuned_half"),
            "tap SEL", "expect wu_enabled 0", "wait 150", *grab("bypass"),
            MIDI_OUT, "wait 200", "expect xruns 0",
            "spin SELECT -1", "expect wu_view 0", "expect cb_chorus 0",
            "wait 70", "shot chorus_back.png",
        ]
        with tempfile.TemporaryDirectory() as path:
            folder = Path(path)
            input_file = folder / "knobs.txt"
            input_file.write_text("\n".join(seq) + "\n")
            proc = subprocess.run([str(HOST), str(input_file), path], cwd=path,
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

            def e(name, chan, hz):
                with wave.open(str(folder / (name+".wav")), "rb") as f:
                    audio = array("h", f.readframes(f.getnframes()))[chan::2]
                return tone_energy(audio[4410:92610], 44100, hz)

            f12 = 440 * 2 ** (-12 / 1200)
            f17 = 440 * 2 ** (-17 / 1200)
            self.assertGreater(e("detuned_trim", 0, f17), 5 * e("detuned_trim", 0, f12))
            self.assertGreater(e("detuned_full", 0, f12), 5 * e("detuned_full", 0, f17))
            self.assertAlmostEqual(e("detuned_half", 0, f12) / e("detuned_full", 0, f12), 64 / 127, delta=.03)
            self.assertGreater(e("bypass", 0, 440), 20 * e("bypass", 0, f12))
            with Image.open(folder / "detuned_full.png") as image:
                self.assertEqual(image.size, (240, 240))
            self.assertNotEqual((folder / "detuned_full.png").read_bytes(), (folder / "bypass.png").read_bytes())
            self.assertEqual((folder / "chorus.png").read_bytes(), (folder / "chorus_back.png").read_bytes())

    def test_primary_doubling_caps_at_eight_and_releases(self):
        with tempfile.TemporaryDirectory() as path:
            folder = Path(path)
            p = folder / "cap.script"
            p.write_text("\n".join([
                "wait 90", "sysex F0 7D 43 42 41 01 02 F7", "tap HOME",
                "tap FX", "spin K1 -4", "spin SELECT 1", "tap SEL",
                *(f"midi USB 9E {pitch:02X} 52" for pitch in range(56,68)),
                "wait 160", "expect wu_doubled 8",
                *(f"midi USB 8E {pitch:02X} 00" for pitch in range(56,68)),
                "wait 250", "expect wu_doubled 0", "expect xruns 0",
            ])+"\n")
            proc = subprocess.run([str(HOST), str(p), path], cwd=path,
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
