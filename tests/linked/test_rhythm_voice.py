"""The Rhythm's stand-in sound for the test hub (tools/rhythm_voice.py): each track plays its pack
sample with level, pan, pitch and filter, and a WAV comes out. Needs nothing but Python."""
import array
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from rhythm_card import SyntheticCard, wav  # noqa: E402
from rhythm_voice import RATE, NativeSequencer, RecordedVoices, RhythmVoices, peak_db, read_wav, wav_bytes  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "rhythm-renode"))
import dsp_live_wav  # noqa: E402

TONE = [int(16000 * math.sin(2 * math.pi * 1000 * i / 48000)) for i in range(4800)]   # 1 kHz, 0.1 s
NOISE = [(i * 7919) % 4000 - 2000 for i in range(4800)]


def channels(pcm):
    samples = array.array("h", pcm)
    return samples[0::2], samples[1::2]


def rms(samples):
    return math.sqrt(sum(s * s for s in samples) / max(1, len(samples)))


def crossings(samples):
    return sum(1 for a, b in zip(samples, samples[1:]) if a < 0 <= b)


class RhythmVoice(unittest.TestCase):
    def voices(self, pcm=TONE):
        return RhythmVoices({3: wav(pcm, 48000)}, slots=[3] * 8)

    def test_a_note_plays_the_tracks_sample_then_stops(self):
        v = self.voices()
        self.assertEqual(peak_db(v.render(480)), -180.0, "silent before a note")
        v.note_on(0, 60, 127)
        left, right = channels(v.render(4900))
        self.assertGreater(rms(left), 1000)
        self.assertEqual(peak_db(v.render(480)), -180.0, "a one-shot ends with its sample")
        self.assertEqual(v.played, [(0, 3, 60, 127)])

    def test_level_and_velocity(self):
        loud, soft = self.voices(), self.voices()
        loud.note_on(0, 60, 127)
        soft.cc(0, 29, 50)
        soft.note_on(0, 60, 127)
        self.assertGreater(rms(channels(loud.render(2400))[0]), 3 * rms(channels(soft.render(2400))[0]))

    def test_explicit_saved_zero_level_is_silent_until_raised(self):
        card = SyntheticCard({"slots": [0, 0], "volumes": [0, 100],
                              "samples": [{"id": 0, "name": "Tone.wav", "rate": 48000, "pcm": TONE}]})
        muted = RhythmVoices.from_card(card)
        audible = RhythmVoices.from_card(card)
        self.assertEqual(muted.tracks[0].level, 0)
        self.assertEqual(audible.tracks[1].level, 100)
        muted.note_on(0, 60, 127)
        audible.note_on(1, 60, 127)
        self.assertEqual(peak_db(muted.render(4900)), -180.0)
        self.assertGreater(peak_db(audible.render(4900)), -30.0)
        muted.cc(0, 29, 100)
        muted.note_on(0, 60, 127)
        self.assertGreater(peak_db(muted.render(2400)), -30.0)

    def test_omitted_constructor_levels_keep_default_but_explicit_zero_does_not(self):
        v = RhythmVoices({3: wav(TONE, 48000)}, slots=[3] * 8, levels=[0])
        self.assertEqual([v.tracks[0].level, v.tracks[1].level], [0, 100])
        v.note_on(0, 60, 127)
        self.assertEqual(peak_db(v.render(4900)), -180.0)
        v.note_on(1, 60, 127)
        self.assertGreater(peak_db(v.render(2400)), -30.0)

    def test_synthetic_project_uses_default_for_omitted_levels(self):
        card = SyntheticCard({"slots": [0, 0], "volumes": [0],
                              "samples": [{"id": 0, "name": "Tone.wav", "rate": 48000, "pcm": TONE}]})
        v = RhythmVoices.from_card(card)
        self.assertEqual([v.tracks[0].level, v.tracks[1].level], [0, 100])
        v.note_on(0, 60, 127)
        self.assertEqual(peak_db(v.render(4900)), -180.0)
        v.note_on(1, 60, 127)
        self.assertGreater(peak_db(v.render(2400)), -30.0)

    def test_pan(self):
        v = self.voices()
        v.cc(0, 30, 0)
        v.note_on(0, 60, 127)
        left, right = channels(v.render(2400))
        self.assertGreater(rms(left), 100 * max(1, rms(right)))

    def test_pitch_follows_the_note_and_cc_21(self):
        base, octave, knob = self.voices(), self.voices(), self.voices()
        base.note_on(0, 60, 127)
        octave.note_on(0, 72, 127)
        knob.cc(0, 21, 76)
        knob.note_on(0, 60, 127)
        n = crossings(channels(base.render(2000))[0])
        self.assertAlmostEqual(crossings(channels(octave.render(2000))[0]) / n, 2, delta=0.1)
        self.assertAlmostEqual(crossings(channels(knob.render(2000))[0]) / n, 2, delta=0.1)

    def test_the_filters_take_highs_or_lows_away(self):
        """CC 27 is the low-pass (127 open) and CC 26 the high-pass (0 open), as in the
        programmer's reference v5.2: two filters, not one bipolar knob."""
        def level(lpf=127, hpf=0):
            v = self.voices(NOISE)
            v.cc(0, 27, lpf)
            v.cc(0, 26, hpf)
            v.note_on(0, 60, 127)
            return rms(channels(v.render(4000))[0])
        full = level()
        self.assertAlmostEqual(level(127, 0), full, delta=full * 0.01, msg="both open by default")
        self.assertLess(level(lpf=20), full / 3, "low-pass")
        self.assertLess(level(hpf=120), full * 0.6, "high-pass")
        self.assertGreater(level(lpf=64), full / 4, "half way down the low-pass still passes the lows")

    def test_midi_reaches_the_track_on_its_channel(self):
        v = RhythmVoices({3: wav(TONE, 48000), 80: wav(NOISE, 48000)}, slots=[3] * 8)
        v.midi([0xB3, 8, 80])                  # Track 4: slot 80
        v.midi([0x93, 64, 100])
        v.midi([0x9E, 60, 100])                # channel 15: not a track
        self.assertEqual(v.played, [(3, 80, 64, 100)])

    def test_from_the_synthetic_card(self):
        card = SyntheticCard({"slots": [0, 1], "volumes": [90, 40],
                              "samples": [{"id": 0, "name": "Kick.wav", "pcm": TONE},
                                          {"id": 1, "name": "Snare.wav", "pcm": NOISE}]})
        v = RhythmVoices.from_card(card)
        self.assertEqual([v.tracks[0].slot, v.tracks[1].slot, v.tracks[0].level, v.tracks[1].level],
                         [0, 1, 90, 40])
        self.assertEqual(read_wav(wav(TONE))[0], 44100)
        v.note_on(1, 60, 100)
        out = wav_bytes(v.render(int(RATE / 10)))
        self.assertEqual(out[:4], b"RIFF")
        self.assertEqual(int.from_bytes(out[24:28], "little"), 48047)


class Sequencer(unittest.TestCase):
    def test_steps_on_every_sixth_clock_and_loops_at_the_pattern_end(self):
        hit = bytes([72, 1, 90, 7, 0])
        rows = {0: hit + bytes(5) * 31, 2: bytes(5) + bytes([74, 1, 60, 7, 0]) + bytes(5) * 30}
        seq = NativeSequencer()
        heard = [(n, note) for n in range(6 * 20) for note in seq.pulse(rows, {2: 1})]
        # Track 1: step 1 of a 16-step pattern, so clocks 0 and 96; Track 3: step 2 of a 2-step one
        self.assertEqual(heard, [(0, (0, 60, 90)), (6, (2, 62, 60)), (18, (2, 62, 60)), (30, (2, 62, 60)),
                                 (42, (2, 62, 60)), (54, (2, 62, 60)), (66, (2, 62, 60)), (78, (2, 62, 60)),
                                 (90, (2, 62, 60)), (96, (0, 60, 90)), (102, (2, 62, 60)), (114, (2, 62, 60))])
        seq.start()
        self.assertEqual(seq.pulse(rows, {}), [(0, 60, 90)], "Start goes back to step 1")


class Recorded(unittest.TestCase):
    """RecordedVoices: a recording behind the sample player's interface (roadmap step 6)."""

    def test_render_plays_the_recording_on_then_silence(self):
        pcm = array.array("h", [1000, -1000] * 100).tobytes()
        v = RecordedVoices.from_wav(wav_bytes(pcm), start_ms=0)
        self.assertEqual(v.render(60), pcm[:240])
        self.assertEqual(v.render(60), pcm[240:400] + bytes(80), "silence past the end")
        self.assertFalse(v.sounding())

    def test_messages_are_logged_not_played(self):
        v = RecordedVoices(bytes(400))
        v.midi(bytes([0x91, 60, 100]))
        v.midi(bytes([0xB1, 29, 90]))
        v.midi(bytes([0x81, 60, 0]))
        self.assertEqual(v.played, [(1, None, 60, 100)])
        self.assertEqual([e[0] for e in v.events], ["note_on", "cc", "note_off"])

    def test_start_ms_and_rate_checks(self):
        pcm = array.array("h", range(-200, 200)).tobytes()
        v = RecordedVoices.from_wav(wav_bytes(pcm), start_ms=1000 / RATE * 10)   # ten frames in
        self.assertEqual(v.render(1), pcm[40:44])
        with self.assertRaises(ValueError):
            RecordedVoices.from_wav(wav(TONE, 48000))       # mono at 48 kHz is not a recording of the chip


class LinkClock(unittest.TestCase):
    """dsp_live_wav: DSP time back to the main chip's clock through the LINK_OFFSET lines."""

    def test_offsets_move_link_time_onto_later_frames(self):
        clock = dsp_live_wav.LinkClock([(0, 3000.0), (4800, 3000.0 + 4800 / RATE * 1e6)], [(500, 2000)])
        self.assertEqual(clock.dsp_us(400), 400, "before any offset the times agree")
        self.assertEqual(clock.dsp_us(600), 2600)
        self.assertEqual(clock.frame(1000), 0)
        self.assertEqual(clock.frame(1000 + 1e6 * 48 / RATE), 48)

    def test_a_run_folder_converts(self):
        import tempfile
        import wave
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            with wave.open(str(run / "live.wav"), "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(3)
                w.setframerate(48047)
                w.writeframes(b"".join((v & 0xFFFFFF).to_bytes(3, "little") * 2 for v in [1 << 22] * 9600))
            (run / "live.wav.times.txt").write_text("# wav frame, trace us\n0 0.0\n4800 %f\n" % (4800 / RATE * 1e6))
            (run / "live.txt").write_text("LINK_OFFSET link_us 10 offset_us 1000\n")
            pcm = dsp_live_wav.link_pcm(run, 0, 10000)
            left, right = channels(pcm)
            self.assertEqual(len(left), int(10000 * RATE / 1e6))
            self.assertEqual(left[100], 16383)


if __name__ == "__main__":
    unittest.main()
