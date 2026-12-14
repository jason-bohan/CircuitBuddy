"""Bass engine (type 4) on the native simulator: firmware/bass.h, the Bass page in firmware/app.c (M4).
Run with the Linux host build: python platform/fm1-base/tools/build.py firmware --host.

The engine has no expect hooks of its own (only bass_clock_pulses), so the patch is read back through the
SysEx the FM-1 sends on a slot's Bass page (command 73: slot, cutoff, resonance, poly, arp) and the sound
is checked in the recorded audio.

Pitch: a key's note sounds one octave down. bass.h sets the saw's increment to cb_inc[p]/256 where the
chord and FM engines use /128 (128 = one cycle), so key 0 at octave 2 (F3, 53, 174.6 Hz) plays a saw at
F2 (87.3 Hz) over a square sub at F1 (43.7 Hz). The tests pin that register; see the Bass row in
ROADMAP.md if it was not meant."""
import unittest

from test_chord_engine import run, sysex, tone_energy, hz

CB_ENGINES, CB_BASS = 9, 13
LOCAL_BASS = ["wait 100", "master 3000", "tap HOME", "tap SEL", "spin SELECT 3", "tap SEL", "wait 30"]
# Bridge: track 4 (slot 3) is Bass; the FM-1 opens its page. Its notes come in on channel 9 (bass_slot 1).
SLOT_BASS = ["wait 100", "master 3000", sysex(74, 3, 4), sysex(65, 3, 4), "wait 30"]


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
        # Key 0 at octave 2 is F3 (53). Its partials stand far above the semitones either side of them
        # (800 ms: semitones at 80 Hz are 5 Hz apart, so the window must be long enough to tell them apart).
        for f in (hz(53) / 2, hz(53)):
            e = tone_energy(pcm, rate, f)
            self.assertGreater(e, 10 * tone_energy(pcm, rate, f * 2 ** (-1 / 12)), f)
            self.assertGreater(e, 10 * tone_energy(pcm, rate, f * 2 ** (1 / 12)), f)
        # The register: the saw's fundamental is an octave below the key (bass.h: cb_inc/256), the sub two.
        self.assertGreater(tone_energy(pcm, rate, hz(53) / 2), 3 * tone_energy(pcm, rate, hz(53)))
        self.assertLess(peak(wavs["after"][0]), 12)                # released: silent

    def test_mono_plays_the_last_key_and_poly_plays_both(self):
        # Keys 0 (F3, 53) then 5 (A#3, 58); their fundamentals sound at 87.3 and 116.5 Hz.
        low, high = hz(53) / 2, hz(58) / 2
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
        low, high = hz(53) / 2, hz(58) / 2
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
        low, high = hz(53) / 2, hz(58) / 2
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
                    self.assertGreater(tone_energy(window, rate, hz(pitch) / 2),
                                       4 * tone_energy(window, rate, hz(other) / 2))

    def test_arp_start_resets_the_free_running_phase(self):
        script = LOCAL_BASS + ["key 0 down", "key 5 down", "key 9 down", "tap ARP", "spin SELECT 1",
                               "clock 8 25", "midi USB FC", "midi USB FA", "wav local.wav",
                               "wait 90", "wavstop"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["local"]
        window = pcm[rate * 20 // 1000:]
        downbeat = tone_energy(window, rate, hz(53) / 2)
        for other in [58, 62]:
            self.assertGreater(downbeat, 4 * tone_energy(window, rate, hz(other) / 2))

    def test_cutoff_and_resonance_shape_the_spectrum(self):
        # On a slot's page each knob turn is reported (73): cutoff 62 and resonance 38 at start.
        def tone(*knobs):
            script = SLOT_BASS + [f"expect cb_page {CB_BASS}", *knobs, "wait 30", "key 0 down", "wait 200",
                                  "wav t.wav", "wait 250", "wavstop", "key 0 up"]
            out, wavs, _ = run(script)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            return wavs["t"]
        f0 = hz(53) / 2                                            # sounding fundamental; harmonic 8 at 698 Hz
        dark = tone("spin K1 -62", "wait 30", "expect_sysex F0 7D 43 42 49 03 00 26 00 00 F7")
        bright = tone("spin K1 65", "wait 30", "expect_sysex F0 7D 43 42 49 03 7F 26 00 00 F7")
        ratio = lambda pcm, rate: tone_energy(pcm, rate, 8 * f0) / tone_energy(pcm, rate, f0)
        self.assertGreater(ratio(*bright), 20 * ratio(*dark), (ratio(*bright), ratio(*dark)))
        # Cutoff 50 puts the filter near 700 Hz, harmonic 8. Resonance lifts it there.
        flat = tone("spin K1 -12", "spin K2 -38", "wait 30", "expect_sysex F0 7D 43 42 49 03 32 00 00 00 F7")
        peaked = tone("spin K1 -12", "spin K2 89", "wait 30", "expect_sysex F0 7D 43 42 49 03 32 7F 00 00 F7")
        self.assertGreater(ratio(*peaked), 2 * ratio(*flat), (ratio(*peaked), ratio(*flat)))

    def test_slot_bass_patch_both_ways_and_channel_routing(self):
        # The bridge sends a patch (72): cutoff 30, resonance 100, poly, arp up-down. A later knob turn reports
        # the whole patch back (73), so the FM-1 applied every field. Notes on channel 9 play slot 3's Bass.
        script = SLOT_BASS + [f"expect cb_page {CB_BASS}", sysex(72, 3, 30, 100, 1, 3), "wait 30",
                              "sysex_out", "spin K1 1", "wait 30", "expect_sysex F0 7D 43 42 49 03 1F 64 01 03 F7",
                              "tap ARP", "spin SELECT -3", "wait 30", "expect_sysex F0 7D 43 42 49 03 1F 64 01 00 F7",
                              "tap ARP",
                              "tap SEL", "wait 30", "expect_sysex F0 7D 43 42 49 03 1F 64 00 00 F7",
                              sysex(72, 3, 62, 38, 0, 0), "wait 30",
                              "midi USB 99 35 64", "wait 150", "wav slot.wav", "wait 800", "wavstop",
                              "midi USB 89 35 00", "wait 400", "wav off.wav", "wait 100", "wavstop",
                              "midi USB 98 35 64", "wait 150", "wav other.wav", "wait 100", "wavstop",
                              "midi USB 88 35 00"]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["slot"]
        self.assertGreater(peak(pcm), 500)
        self.assertGreater(tone_energy(pcm, rate, hz(53) / 2), 10 * tone_energy(pcm, rate, hz(52) / 2))
        self.assertLess(peak(wavs["off"][0]), 12)
        # Channel 8 is track 3 (slot 2), a different lane: it sounds too, as a Bass lane of its own.
        self.assertGreater(peak(wavs["other"][0]), 500)

    def test_bad_patch_is_refused(self):
        # Poly 2 or arp 4 are out of range: the FM-1 keeps the patch it had (62, 38, mono, off).
        script = SLOT_BASS + [sysex(72, 3, 10, 10, 2, 0), sysex(72, 3, 10, 10, 0, 4), sysex(72, 1, 10, 10, 0, 0),
                              "wait 30", "sysex_out", "spin K1 1", "wait 30",
                              "expect_sysex F0 7D 43 42 49 03 3F 26 00 00 F7"]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_arp_shortcuts_open_without_changing_the_patch(self):
        script = SLOT_BASS + [
            "midi USB FA", "midi USB F8", "key 0 down", "wait 60",
            "sysex_out", "tap ARP", "expect cb_arp_open 1", "expect cb_arp_mode 0",
            "expect cb_page 13", "expect bass_clock_pulses 1",
            "wav open.wav", "wait 120", "wavstop",
            "spin K1 99", "spin K2 99", "spin SELECT 1", "expect cb_arp_mode 1",
            "expect_sysex F0 7D 43 42 49 03 3E 26 00 01 F7",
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

if __name__ == "__main__":
    unittest.main()
