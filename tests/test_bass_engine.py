"""Bass engine (type 4) on the native simulator: firmware/bass.h, the Bass page in firmware/bass-panel.h (M4),
and the 303-class voice (docs/BASS_ENGINE.md). Run with the Linux host build:
python platform/fm1-base/tools/build.py firmware --host.

The engine has no expect hooks of its own (only bass_clock_pulses), so the patch is read back through the
SysEx the FM-1 sends on a slot's Bass page (command 73: slot, then the ten fields cutoff, resonance, poly, arp,
env mod, decay, accent, drive, wave, slide) and the sound is checked in the recorded audio.

Pitch: a key sounds at its own pitch, as the other engines do (bass.h: cb_inc/128). Key 0 at octave 2 is F3
(53, 174.6 Hz). Until the 303-class engine the Bass played an octave below the key."""
import unittest

from test_chord_engine import run, sysex, tone_energy, hz, sample, values

CB_ENGINES, CB_BASS = 9, 13
LOCAL_BASS = ["wait 100", "master 3000", "tap HOME", "tap SEL", "spin SELECT 3", "tap SEL", "wait 30"]
# Bridge: track 4 (slot 3) is Bass; the FM-1 opens its page. Its notes come in on channel 9 (bass_slot 1).
SLOT_BASS = ["wait 100", "master 3000", sysex(74, 3, 4), sysex(65, 3, 4), "wait 30"]
# An old four-field patch gets Classic Acid's env mod, decay, accent, drive, wave and slide.
EXTRAS = (80, 52, 96, 24, 0, 64)


def report(*fields):
    """The FM-1's 73 report for slot 3 (track 4): the ten patch fields."""
    if len(fields) == 4:
        fields = (*fields, *EXTRAS)
    return "expect_sysex F0 7D 43 42 49 03 " + " ".join(f"{v:02X}" for v in fields) + " F7"


def patch(c, r, poly=0, arp=0, env=0, decay=52, accent=96, drive=0, wave=0, slide=64):
    """A full ten-field patch (72) for slot 3. Env mod and drive default to 0 for clean spectra."""
    return sysex(72, 3, c, r, poly, arp, env, decay, accent, drive, wave, slide)


def rms(pcm):
    return (sum(v * v for v in pcm) / max(1, len(pcm))) ** .5


def ms(pcm, rate, a, b):
    return pcm[rate * a // 1000:rate * b // 1000]


def pitch_of(pcm, rate, lo, hi):
    """The strongest frequency between lo and hi Hz (1 Hz steps): the fundamental of a dark, plain tone."""
    return max(range(int(lo), int(hi) + 1), key=lambda f: tone_energy(pcm, rate, f))


def peak(pcm):
    return max(abs(v) for v in pcm)


def windows(pcm, size):
    return [pcm[i:i + size] for i in range(0, len(pcm) - size + 1, size)]


class BassEngine(unittest.TestCase):
    def test_local_bass_from_the_engine_picker(self):
        # HOME, SEL opens the engine list; the local picks are WTS, Sampler, Resample, Bass, ...: Bass is the fourth.
        script = ["wait 100", "tap HOME", "tap SEL", "spin SELECT 3", "wait 30", f"expect cb_page {CB_ENGINES}",
                  "tap SEL", "wait 30", f"expect cb_page {CB_BASS}", "shot bass.png"]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_held_key_sounds_its_note_and_stops_on_release(self):
        script = LOCAL_BASS + [f"expect cb_page {CB_BASS}", "key 0 down", "wait 150", "wav held.wav", "wait 800",
                               "wavstop", "key 0 up", "wait 400", "wav after.wav", "wait 100", "wavstop"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["held"]
        self.assertGreater(peak(pcm), 500)                         # audible
        self.assertLess(peak(pcm), 32767)                          # not clipping
        # Key 0 at octave 2 is F3 (53). Its partials stand far above the semitones either side of them.
        for f in (hz(53), 2 * hz(53)):
            e = tone_energy(pcm, rate, f)
            self.assertGreater(e, 10 * tone_energy(pcm, rate, f * 2 ** (-1 / 12)), f)
            self.assertGreater(e, 10 * tone_energy(pcm, rate, f * 2 ** (1 / 12)), f)
        # The register: the key's own pitch, with nothing an octave below it (the old Bass's register).
        self.assertGreater(tone_energy(pcm, rate, hz(53)), 30 * tone_energy(pcm, rate, hz(53) / 2))
        self.assertLess(peak(wavs["after"][0]), 12)                # released: silent

    def test_mono_plays_the_last_key_and_poly_plays_both(self):
        # Keys 0 (F3, 53) then 5 (A#3, 58), the second while the first is held: in Mono it slides there.
        low, high = hz(53), hz(58)
        script = LOCAL_BASS + ["key 0 down", "wait 60", "key 5 down", "wait 150", "wav mono.wav", "wait 250", "wavstop",
                               "tap SEL", "wait 150", "wav poly.wav", "wait 250", "wavstop",
                               "tap SEL", "wait 150", "wav mono2.wav", "wait 250", "wavstop", "key 5 up", "key 0 up"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        for name in ("mono", "mono2"):                             # mono: the last key only
            pcm, rate = wavs[name]
            self.assertGreater(tone_energy(pcm, rate, high), 10 * tone_energy(pcm, rate, low), name)
        pcm, rate = wavs["poly"]                                   # Poly 4: both keys
        a, b = tone_energy(pcm, rate, low), tone_energy(pcm, rate, high)
        self.assertGreater(a, b / 3, (a, b))
        self.assertGreater(b, a / 3, (a, b))

    def test_arp_steps_through_the_held_keys_on_the_clock(self):
        # Two keys held; open ARP and select Up (1/16). A MIDI start and a slow clock (100 ms a pulse: 600 ms a step).
        low, high = hz(53), hz(58)
        script = LOCAL_BASS + ["key 0 down", "wait 30", "key 5 down", "wait 30", "tap ARP", "spin SELECT 1", "midi USB FA",
                               "wav arp.wav", "clock 48 100", "wavstop", "expect bass_clock_pulses 48",
                               "key 5 up", "key 0 up", "wait 400", "wav after.wav", "wait 100", "wavstop"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["arp"]
        labels = []
        for w in windows(pcm, rate * 3 // 10):                     # 300 ms: half a step
            a, b = tone_energy(w, rate, low), tone_energy(w, rate, high)
            if max(a, b) > 20:
                labels.append("L" if a > 4 * b else "H" if b > 4 * a else "?")
        played = "".join(labels)
        self.assertNotIn("?", played, played)                      # one note at a time
        changes = sum(1 for x, y in zip(played, played[1:]) if x != y)
        self.assertGreaterEqual(changes, 5, played)                # 8 steps: L H L H ...
        self.assertLess(peak(wavs["after"][0]), 12, "arp stops when the keys are released")

    def test_arp_restarts_on_midi_start(self):
        # BUG (firmware/bass.h, bass_clock and bass_block): a MIDI Start (FA) sets bass_clock_steps to 0 but leaves
        # each lane's arp origin at the step count it had when ARP was pressed (bass_lane[].origin; app.c:804), and
        # bass_block computes age = step>=origin ? step-origin : step. Once the clock passes that stale origin the
        # age jumps back to 0, so after a Start one held note plays on two steps in a row (seen: L L H L H L H)
        # instead of strict alternation. Expected: Start re-aligns the arp (origin reset with the step count).
        low, high = hz(53), hz(58)
        script = LOCAL_BASS + ["key 0 down", "wait 30", "key 5 down", "wait 30", "wait 500", "tap ARP", "spin SELECT 1", "midi USB FA",
                               "wav arp.wav", "clock 48 100", "wavstop", "key 5 up", "key 0 up"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["arp"]
        steps = []
        for k in range(1, 8):                                      # step k starts at pulse 6k: 600 ms each
            w = pcm[rate * (600 * k + 50) // 1000:rate * (600 * k + 400) // 1000]
            steps.append("L" if tone_energy(w, rate, low) > tone_energy(w, rate, high) else "H")
        played = "".join(steps)
        self.assertTrue(all(x != y for x, y in zip(played, played[1:])), played)

    def test_arp_downbeat_and_first_six_clocks(self):
        # Start with the tempo established. In both directions the first Clock
        # is the downbeat; the seventh Clock begins the second sixteenth.
        chord = ["key 0 down", "key 5 down", "tap ARP", "spin SELECT 1"]
        for mode, delay, expected in [(1, 0, [53, 58]), (2, 0, [58, 53]), (1, 680, [53, 58])]:
            with self.subTest(mode=mode, first_clock_delay=delay):
                select = ["spin SELECT 1"] if mode == 2 else []
                script = LOCAL_BASS + chord + select + ["clock 30 25", "midi USB FA", f"wait {delay}",
                                                        "wav start.wav", "clock 12 25", "wavstop"]
                out, wavs, _ = run(script)
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                pcm, rate = wavs["start"]
                for step, pitch in enumerate(expected):
                    start = 150 * step
                    window = pcm[rate * (start + 5) // 1000:rate * (start + 115) // 1000]
                    other = 58 if pitch == 53 else 53
                    self.assertGreater(tone_energy(window, rate, hz(pitch)),
                                       4 * tone_energy(window, rate, hz(other)))

    def test_arp_start_resets_the_free_running_phase(self):
        script = LOCAL_BASS + ["key 0 down", "key 5 down", "key 9 down", "tap ARP", "spin SELECT 1",
                               "clock 8 25", "midi USB FC", "midi USB FA", "wav local.wav",
                               "wait 90", "wavstop"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["local"]
        window = pcm[rate * 20 // 1000:]
        downbeat = tone_energy(window, rate, hz(53))
        for other in [58, 62]:
            self.assertGreater(downbeat, 4 * tone_energy(window, rate, hz(other)))

    def test_cutoff_and_resonance_shape_the_spectrum(self):
        # Env mod and drive at 0 (a full patch, 72), so the knobs alone set the spectrum. Each turn is reported (73).
        flat_patch = (0, 52, 96, 0, 0, 64)                         # env mod, decay, accent, drive, wave, slide

        def tone(*knobs):
            script = SLOT_BASS + [f"expect cb_page {CB_BASS}", patch(62, 38), "wait 30", *knobs, "wait 30",
                                  "key 0 down", "wait 200", "wav t.wav", "wait 250", "wavstop", "key 0 up"]
            out, wavs, _ = run(script)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            return wavs["t"]
        f0 = hz(53)                                                # sounding fundamental; harmonic 4 at 698 Hz
        dark = tone("spin K1 -62", "wait 30", report(0, 38, 0, 0, *flat_patch))
        bright = tone("spin K1 65", "wait 30", report(127, 38, 0, 0, *flat_patch))
        ratio = lambda pcm, rate: tone_energy(pcm, rate, 4 * f0) / tone_energy(pcm, rate, f0)
        self.assertGreater(ratio(*bright), 20 * ratio(*dark), (ratio(*bright), ratio(*dark)))
        # Cutoff 50 with F3's key tracking puts the filter near 700 Hz, harmonic 4. Resonance lifts it there.
        flat = tone("spin K1 -12", "spin K2 -38", "wait 30", report(50, 0, 0, 0, *flat_patch))
        peaked = tone("spin K1 -12", "spin K2 89", "wait 30", report(50, 127, 0, 0, *flat_patch))
        self.assertGreater(ratio(*peaked), 2 * ratio(*flat), (ratio(*peaked), ratio(*flat)))

    def test_slot_bass_patch_both_ways_and_channel_routing(self):
        # The bridge sends an old four-field patch (72): cutoff 30, resonance 100, poly, arp up-down. A later knob
        # turn reports the whole patch back (73), so the FM-1 applied every field and gave the six new ones
        # Classic Acid's values. Notes on channel 9 play slot 3's Bass.
        script = SLOT_BASS + [f"expect cb_page {CB_BASS}", sysex(72, 3, 30, 100, 1, 3), "wait 30",
                              "sysex_out", "spin K1 1", "wait 30", report(31, 100, 1, 3),
                              "tap ARP", "spin SELECT -3", "wait 30", report(31, 100, 1, 0),
                              "tap ARP",
                              "tap SEL", "wait 30", report(31, 100, 0, 0),
                              # A full ten-field patch: every field comes back as sent.
                              sysex(72, 3, 20, 90, 0, 2, 100, 10, 120, 70, 64, 30), "wait 30",
                              "spin K1 1", "wait 30", report(21, 90, 0, 2, 100, 10, 120, 70, 64, 30),
                              sysex(72, 3, 62, 38, 0, 0), "wait 30",
                              "midi USB 99 35 64", "wait 150", "wav slot.wav", "wait 800", "wavstop",
                              "midi USB 89 35 00", "wait 400", "wav off.wav", "wait 100", "wavstop",
                              "midi USB 98 35 64", "wait 150", "wav other.wav", "wait 100", "wavstop",
                              "midi USB 88 35 00"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["slot"]
        self.assertGreater(peak(pcm), 500)
        self.assertGreater(tone_energy(pcm, rate, hz(53)), 10 * tone_energy(pcm, rate, hz(52)))
        self.assertLess(peak(wavs["off"][0]), 12)
        # Channel 8 is track 3 (slot 2), a different lane: it sounds too, as a Bass lane of its own.
        self.assertGreater(peak(wavs["other"][0]), 500)

    def test_bad_patch_is_refused(self):
        # Poly 2, arp 4, a slot that is not a synth track, or a length that is neither 4 nor 10 fields:
        # the FM-1 keeps the patch it had (62, 38, mono, off, Classic Acid's extras).
        script = SLOT_BASS + [sysex(72, 3, 10, 10, 2, 0), sysex(72, 3, 10, 10, 0, 4), sysex(72, 1, 10, 10, 0, 0),
                              sysex(72, 3, 10, 10, 2, 0, 1, 1, 1, 1, 1, 1), sysex(72, 3, 10, 10, 0, 0, 1, 1, 1),
                              sysex(72, 3, 10, 10, 0, 0, 1, 1, 1, 1, 1, 1, 1),
                              "wait 30", "sysex_out", "spin K1 1", "wait 30", report(63, 38, 0, 0)]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_arp_shortcuts_open_without_changing_the_patch(self):
        script = SLOT_BASS + [
            "midi USB FA", "midi USB F8", "key 0 down", "wait 60",
            "sysex_out", "tap ARP", "expect cb_arp_open 1", "expect cb_arp_mode 0",
            "expect cb_page 13", "expect bass_clock_pulses 1",
            "wav open.wav", "wait 120", "wavstop",
            "spin K1 99", "spin K2 99", "spin SELECT 1", "expect cb_arp_mode 1",
            report(62, 38, 0, 1),
            "tap HOME", "expect cb_arp_open 0", "expect cb_page 13",
            sysex(109, 4), "expect cb_arp_open 0",
            sysex(109, 3), "expect cb_arp_open 1", "expect cb_arp_mode 1",
            sysex(109, 3), "expect cb_arp_open 1", "expect cb_arp_mode 1",
            sysex(74, 3, 7), sysex(109, 3), "expect cb_arp_open 0",
            "key 0 up", "wait 350", "wav released.wav", "wait 80", "wavstop",
        ]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertGreater(peak(wavs["open"][0]), 200)
        self.assertLess(peak(wavs["released"][0]), 12)

    def test_local_bass_sends_no_patch_reports(self):
        # The standalone engine (slot 6) belongs to no track: turning its knobs reports nothing to the bridge.
        script = LOCAL_BASS + [f"expect cb_page {CB_BASS}", "spin K1 5", "spin K2 5", "tap SEL", "tap ARP", "spin SELECT 1", "wait 30",
                               "sysex_out"]                        # prints each frame sent so far: "sysex< F0 .."
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertNotIn("F0 7D 43 42 49", out.stdout)

    # The 303-class voice (docs/BASS_ENGINE.md). Notes come in on slot 3's channel (9) so their velocity is exact.

    def test_filter_envelope_opens_then_decays(self):
        # Low cutoff, high env mod, short decay: the attack is bright and the held note settles dark.
        script = SLOT_BASS + [patch(20, 20, env=120, decay=20), "wait 30", "midi USB 99 35 5A", "wav n.wav",
                              "wait 900", "wavstop", "midi USB 89 35 00"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["n"]
        f0 = hz(53)
        bright = lambda w: sum(tone_energy(w, rate, f0 * k) for k in range(6, 12)) / tone_energy(w, rate, f0)
        early, late = bright(ms(pcm, rate, 5, 80)), bright(ms(pcm, rate, 600, 880))
        self.assertGreater(early, 20 * late, (early, late))
        # With env mod at 0 the same note has no sweep: its start is as dark as its end.
        out, wavs, _ = run(SLOT_BASS + [patch(20, 20, env=0, decay=20), "wait 30", "midi USB 99 35 5A", "wav n.wav",
                                        "wait 900", "wavstop", "midi USB 89 35 00"])
        pcm, rate = wavs["n"]
        self.assertLess(bright(ms(pcm, rate, 5, 80)), 3 * bright(ms(pcm, rate, 600, 880)))
        self.assertLess(bright(ms(pcm, rate, 5, 80)), early / 10)

    def test_accent_is_louder_and_brighter(self):
        # The same note at velocity 90 and at 110 (accent from 100 up).
        def note(velocity):
            script = SLOT_BASS + [patch(30, 60, env=70, decay=60, accent=110), "wait 30",
                                  f"midi USB 99 35 {velocity:02X}", "wav n.wav", "wait 300", "wavstop", "midi USB 89 35 00"]
            out, wavs, _ = run(script)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            return wavs["n"]
        f0 = hz(53)
        # Partials 12..24 (2.1 .. 4.2 kHz): above the plain note's sweep, inside the accented one's.
        bright = lambda w, rate: sum(tone_energy(w, rate, f0 * k) for k in range(12, 25)) / tone_energy(w, rate, f0)
        (plain, rate), (accent, _) = note(90), note(110)
        self.assertGreater(rms(ms(accent, rate, 20, 250)), 1.4 * rms(ms(plain, rate, 20, 250)))
        self.assertGreater(bright(ms(accent, rate, 10, 120), rate), 5 * bright(ms(plain, rate, 10, 120), rate))
        # Velocity below 100 is not an accent: 60 and 90 play the same level, as a 303's steps do.
        (soft, _) = note(60)
        self.assertAlmostEqual(rms(ms(soft, rate, 20, 250)) / rms(ms(plain, rate, 20, 250)), 1, delta=.05)

    def test_slide_glides_with_no_new_attack(self):
        # F2 (41) then F3 (53). Legato (F3 starts before F2 ends): the pitch glides and the filter does not
        # reopen. Separate notes (F2 ends first): F3 starts at its pitch with a new, bright attack.
        def play(legato):
            change = ["midi USB 99 35 5A", "midi USB 89 29 00"] if legato else ["midi USB 89 29 00", "midi USB 99 35 5A"]
            script = SLOT_BASS + [patch(12, 0, env=110, decay=20, slide=64), "wait 30", "wav s.wav",
                                  "midi USB 99 29 5A", "wait 500", *change, "wait 400", "wavstop", "midi USB 89 35 00"]
            out, wavs, _ = run(script)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            return wavs["s"]
        lo, hi = hz(41), hz(53)
        (slide, rate), (retrig, _) = play(True), play(False)
        # The change lands about 500 ms in. Find it in the separate notes' bright burst, then compare both there.
        bright = lambda w: sum(tone_energy(w, rate, hi * k) for k in range(4, 9))
        start = max(range(480, 540, 2), key=lambda t: bright(ms(retrig, rate, t, t + 10)))
        burst = lambda pcm: bright(ms(pcm, rate, start, start + 40))
        self.assertGreater(burst(retrig), 8 * burst(slide), (burst(retrig), burst(slide)))
        # The glide: 25 ms windows from the change climb through the notes between F2 and F3.
        seen = [pitch_of(ms(slide, rate, t, t + 25), rate, lo - 10, hi + 10) for t in range(start, start + 200, 25)]
        self.assertTrue(all(a <= b + 3 for a, b in zip(seen, seen[1:])), seen)   # rising
        self.assertTrue(any(lo + 15 < f < hi - 15 for f in seen), seen)          # passes between them
        self.assertLess(abs(seen[-1] - hi), 6, seen)                              # arrives
        # No new attack: the level carries across the change, with no dip and no jump.
        before, after = rms(ms(slide, rate, start - 30, start)), rms(ms(slide, rate, start, start + 30))
        self.assertLess(abs(after / before - 1), .5, (before, after))
        # Separate notes start right at F3.
        self.assertLess(abs(pitch_of(ms(retrig, rate, start + 5, start + 30), rate, lo - 10, hi + 10) - hi), 8)

    def test_slide_only_in_mono(self):
        # In Poly the second note is a voice of its own: both pitches sound, neither glides.
        script = SLOT_BASS + [patch(40, 0, poly=1), "wait 30", "midi USB 99 29 5A", "wait 200", "midi USB 99 35 5A",
                              "wait 60", "wav p.wav", "wait 300", "wavstop", "midi USB 89 29 00", "midi USB 89 35 00"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["p"]
        a, b = tone_energy(pcm, rate, hz(41)), tone_energy(pcm, rate, hz(53))
        self.assertGreater(min(a, b), max(a, b) / 6, (a, b))

    def test_no_aliasing_burst_at_the_top_note(self):
        # G7 (103, 3136 Hz) with the filter wide open: a naive saw folds its partials 8..14 back to 19, 16, 13,
        # 9.6, 6.5, 3.3 kHz and 197 Hz at -18 .. -23 dB. The band-limited oscillator keeps them below -40 dB.
        for wave in (0, 64, 127):
            with self.subTest(wave=wave):
                script = SLOT_BASS + [patch(127, 0, env=127, accent=127, wave=wave, slide=0), "wait 30",
                                      "midi USB 99 67 7F", "wait 60", "wav h.wav", "wait 400", "wavstop", "midi USB 89 67 00"]
                out, wavs, _ = run(script)
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                pcm, rate = wavs["h"]
                f0 = hz(103)
                fundamental = tone_energy(pcm, rate, f0)
                self.assertGreater(fundamental, 50)
                for k in range(8, 15):
                    alias = tone_energy(pcm, rate, 44100 - f0 * k)
                    self.assertLess(alias, fundamental / 100, (k, alias, fundamental))

    def test_bounded_at_extreme_settings(self):
        # Every new field at 0 and at 127, resonance at both ends, accents on every note, Mono and Poly, low and
        # high notes: the output stays audible, under full scale and symmetric (a NaN would print as -32768).
        for fields in ((127, 127, 127, 127, 127, 127, 127, 127), (0, 0, 0, 0, 0, 0, 0, 0),
                       (0, 127, 127, 0, 127, 127, 0, 127), (127, 127, 0, 127, 0, 0, 127, 0)):
            for poly in (0, 1):
                with self.subTest(fields=fields, poly=poly):
                    c, r, e, d, a, dr, w, sl = fields
                    script = SLOT_BASS + [patch(c, r, poly, 0, e, d, a, dr, w, sl), "wait 30", "wav x.wav"]
                    for n in (29, 41, 60, 84, 103):
                        m = min(n + 7, 103)
                        script += [f"midi USB 99 {n:02X} 7F", f"midi USB 99 {m:02X} 7F", "wait 120",
                                   f"midi USB 89 {n:02X} 00", f"midi USB 89 {m:02X} 00", "wait 30"]
                    out, wavs, _ = run(script + ["wavstop", "wait 400", "wav after.wav", "wait 80", "wavstop"])
                    self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                    pcm, _ = wavs["x"]
                    self.assertGreater(peak(pcm), 300)
                    self.assertLess(peak(pcm), 30000)
                    self.assertGreater(min(pcm), -30000)
                    self.assertLess(peak(wavs["after"][0]), 12)

    def test_knob_pages_and_presets(self):
        # A SELECT turn steps the five knob pages; entering the page starts on Filter (K1 Cutoff, K2 Resonance).
        script = SLOT_BASS + [f"expect cb_page {CB_BASS}", "expect cb_knob_page 0", "sysex_out", sample("panel_full_clears"),
                              "spin SELECT 1", "expect cb_knob_page 1", "spin K1 -10", "spin K2 8", "wait 30",
                              report(62, 38, 0, 0, 70, 60, 96, 24, 0, 64),
                              "spin SELECT 1", "expect cb_knob_page 2", "spin K1 4", "spin K2 -24", "wait 30",
                              report(62, 38, 0, 0, 70, 60, 100, 0, 0, 64),
                              "spin SELECT 1", "expect cb_knob_page 3", "spin K1 127", "spin K2 -14", "wait 30",
                              report(62, 38, 0, 0, 70, 60, 100, 0, 127, 50), "shot voice.png",
                              "spin SELECT 9", "expect cb_knob_page 4", "spin K1 1", "wait 30",
                              # From an edited patch, K1 starts at the first preset: Classic Acid.
                              report(62, 38, 0, 0, 80, 52, 96, 24, 0, 64),
                              "spin K1 1", "wait 30", report(40, 108, 0, 0, 112, 40, 118, 40, 0, 64),
                              "tap SEL", "wait 30", report(40, 108, 1, 0, 112, 40, 118, 40, 0, 64),   # Mono/Poly kept
                              "shot preset.png",
                              "spin SELECT -9", "expect cb_knob_page 0", "spin K1 2", "wait 30",
                              report(42, 108, 1, 0, 112, 40, 118, 40, 0, 64),
                              sample("panel_full_clears"),
                              "tap HOME", "wait 30", sysex(65, 3, 4), "wait 30", "expect cb_knob_page 0"]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        # Flipping pages and loading presets repaint the page's bands in place: the LCD is never erased.
        before, after = values(out.stdout, "panel_full_clears")
        self.assertEqual(before, after)

if __name__ == "__main__":
    unittest.main()
