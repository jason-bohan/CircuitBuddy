"""FM-1 host audio from physical keys, lower-manual input and independent sequenced notes."""
import re
import unittest

from test_chord_engine import hz, run, sysex, tone_energy


def play(script):
    out, wavs, _ = run(["wait 90", "master 3000", "clock 30 40", *script])
    if out.returncode:
        raise AssertionError(out.stdout + out.stderr)
    return wavs


def energies(wav, step, pitches):
    # At 40 ms per MIDI clock a sixteenth lasts 240 ms. Measure inside the gate.
    pcm, rate = wav
    start = step * 240
    window = pcm[rate * (start + 45) // 1000:rate * (start + 150) // 1000]
    return {p: tone_energy(window, rate, hz(p)) for p in pitches}


class SynthArpAudio(unittest.TestCase):
    def test_hosted_formant_emits_one_addressed_voice_and_no_local_oscillator(self):
        rack = [1,0,1, 2,0,1, 0,0,0, 8,1,2] + [0] * 12
        out, wavs, midi = run(["wait 100", sysex(104,3,1), sysex(87,*rack), sysex(65,3,8),
                               sysex(104,0,9,21,64,1), "wait 40", sysex(109,3,8,1),
                               sysex(109,3,8,58,100), "key 0 down", "wav hosted.wav",
                               "clock 24 40", "key 0 up", sysex(109,3,8,58,0),
                               "wait 100", "wavstop", "sysex_out"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        events = re.findall(r"sysex< F0 7D 43 42 6D 03 08 ([0-9A-F]{2}) ([0-9A-F]{2}) F7", out.stdout)
        sounding = None
        attacks = []
        for pitch, velocity in events:
            if velocity != "00":
                self.assertIsNone(sounding)
                sounding = pitch
                attacks.append(pitch)
            else:
                self.assertEqual(sounding, pitch)
                sounding = None
        self.assertIsNone(sounding)
        self.assertGreaterEqual(len(attacks), 4)
        self.assertEqual(set(attacks), {"35", "3A"})
        self.assertEqual(midi.count("9E 35 "), 1)  # The recorder sees one physical attack.
        self.assertEqual(midi.count("8E 35 "), 1)
        self.assertEqual(max(map(abs, wavs["hosted"][0])), 0)

    def test_primary_wts_combines_the_two_manuals_in_all_three_directions(self):
        pitches = (53, 57, 62)
        for mode, melody in [(1, [53, 57, 62, 53, 57]), (2, [62, 57, 53, 62, 57]),
                             (3, [53, 57, 62, 57, 53])]:
            with self.subTest(mode=mode):
                wavs = play([sysex(65, 1, 2), sysex(109, 1, 2, mode), "key 0 down",
                             sysex(109, 1, 2, 57, 104), sysex(109, 1, 2, 62, 110),
                             "wait 50", "midi USB FA", "wav arp.wav", "clock 30 40", "wavstop",
                             "key 0 up", sysex(109, 1, 2, 57, 0), sysex(109, 1, 2, 62, 0),
                             "wait 300", "wav tail.wav", "wait 100", "wavstop"])
                for step, expected in enumerate(melody):
                    bins = energies(wavs["arp"], step, pitches)
                    selected = bins.pop(expected)
                    self.assertGreater(selected, 20)
                    self.assertGreater(selected, 8 * max(bins.values()))
                self.assertLess(max(map(abs, wavs["tail"][0])), 12)

    def test_assigned_engines_arpeggiate_held_roots_and_release(self):
        # Chord voices retain their internal voicing as the arpeggiator changes roots.
        for kind in (2, 5, 6, 7):
            with self.subTest(kind=kind):
                wavs = play([sysex(74, 3, kind), sysex(65, 3, kind), sysex(109, 3, kind, 1),
                             "key 0 down", sysex(109, 3, kind, 62, 110), "wait 50", "midi USB FA",
                             "wav arp.wav", "clock 24 40", "wavstop", "key 0 up", sysex(109, 3, kind, 62, 0),
                             "wait 600", "wav tail.wav", "wait 100", "wavstop"])
                for step in (1, 2):
                    bins = energies(wavs["arp"], step, (53, 62))
                    expected = 62 if step == 1 else 53
                    other = 53 if expected == 62 else 62
                    self.assertGreater(bins[expected], 4 * bins[other])
                self.assertLess(max(map(abs, wavs["tail"][0])), 12)

    def test_sequence_can_hold_the_same_wts_pitch_after_the_live_gate_ends(self):
        for slot, channel in [(1, "E"), (3, "3")]:
            with self.subTest(slot=slot):
                assign = [sysex(74, slot, 2)] if slot > 1 else []
                wavs = play([*assign, sysex(65, slot, 2), sysex(109, slot, 2, 1),
                             f"midi USB 9{channel} 35 60", "key 0 down", "clock 6 40", "key 0 up",
                             "wav sequence.wav", "clock 6 40", "wavstop", f"midi USB 8{channel} 35 00",
                             "wait 300", "wav tail.wav", "wait 100", "wavstop"])
                self.assertGreater(energies(wavs["sequence"], 0, (53,))[53], 50)
                self.assertLess(max(map(abs, wavs["tail"][0])), 12)
