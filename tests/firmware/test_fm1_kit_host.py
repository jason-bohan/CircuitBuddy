"""FM-1 Drum Kit DSP integration on the native simulator (firmware/fm1-kit.h,
firmware/audio.h, firmware/voice-budget.h, firmware/app.c).

Run with the Linux host build:
  python3 platform/fm1-base/tools/build.py firmware --host
  python3 -B -m unittest tests.test_fm1_kit_host -v
"""
import json
import math
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_chord_engine import hz, run, sample, sysex, tone_energy, values

CMD_KIT_RETIRE = 55
CMD_KIT_ALLOC = 56
CMD_KIT_PCM = 58
CMD_KIT_HIT = 88


def encode_pcm7(samples):
    out = []
    for s in samples:
        u = int(s) & 0xFFFF
        out.append(u & 0x7F)
        out.append((u >> 7) & 0x7F)
        out.append((u >> 14) & 0x03)
    return out


def sine_pcm(frames, freq_hz, amp=20000, rate=44100):
    return [int(round(amp * math.sin(2.0 * math.pi * freq_hz * i / rate))) for i in range(frames)]


def load_slot(pack, slot, samples, chunk_frames=120):
    frames = len(samples)
    cmds = [
        sysex(
            CMD_KIT_ALLOC,
            pack,
            slot,
            frames & 0x7F,
            (frames >> 7) & 0x7F,
            (frames >> 14) & 0x7F,
        )
    ]
    for off in range(0, frames, chunk_frames):
        chunk = samples[off : off + chunk_frames]
        cmds.append(sysex(CMD_KIT_PCM, pack, slot, *encode_pcm7(chunk)))
    return cmds


def hit_pkt(pack, slot, vel=127, start=None, cutoff=None, drive=None):
    if start is None and cutoff is None and drive is None:
        return sysex(CMD_KIT_HIT, pack, slot, vel)
    s = 0 if start is None else start
    c = 127 if cutoff is None else cutoff
    if drive is None:
        return sysex(CMD_KIT_HIT, pack, slot, vel, s, c)
    return sysex(CMD_KIT_HIT, pack, slot, vel, s, c, drive)


class Fm1KitHostTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "requires Node for the bridge upload")
    def test_rhythm_bridge_preserves_pitch_and_tail_duration(self):
        script = (Path(__file__).resolve().parents[1] / "engines" / "fm1-kit-bridge.mjs").resolve()
        capture = subprocess.run(
            ["node", "--experimental-test-module-mocks", "--no-warnings", str(script), "--emit-kit-fidelity"],
            capture_output=True, text=True, check=True,
        )
        packets = json.loads(next(line.removeprefix("KIT_TRACE ") for line in capture.stdout.splitlines()
                                  if line.startswith("KIT_TRACE ")))
        self.assertEqual(packets[-1][4], CMD_KIT_HIT)
        message = lambda packet: "sysex " + bytes(packet).hex(" ")
        out, wavs, _ = run(["wait 40", "master 4096", *(message(p) for p in packets[:-1]),
                            "wav burst.wav", message(packets[-1]), "wait 260", "wavstop",
                            "expect xruns 0", "expect kit_active 0"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, rate = wavs["burst"]
        self.assertEqual(rate, 44100)
        audible = [i for i, sample in enumerate(pcm) if abs(sample) > 30]
        self.assertTrue(audible)
        crossings = [i for i in range(audible[0] + 500, audible[-1] - 500) if pcm[i-1] <= 0 < pcm[i]]
        self.assertGreater(len(crossings), 100)
        hz_measured = rate * (len(crossings) - 1) / (crossings[-1] - crossings[0])
        self.assertAlmostEqual(hz_measured, 1000.0, delta=1.0)
        self.assertAlmostEqual((audible[-1] - audible[0] + 1) / rate, 0.2, delta=0.0005)

    def test_kick_and_cymbal_overlap(self):
        cymbal = sine_pcm(6000, 3200.0, amp=14000)
        kick = sine_pcm(1200, 120.0, amp=14000)
        script = [
            "wait 40",
            "master 4096",
            sysex(CMD_KIT_RETIRE, 1),
            "expect kit_pack 1",
            *load_slot(1, 0, cymbal),
            *load_slot(1, 1, kick),
            hit_pkt(1, 0, 127),
            "wait 15",
            hit_pkt(1, 1, 127),
            "wav overlap.wav",
            "wait 25",
            "wavstop",
            "wait 20",
            "wav tail.wav",
            "wait 30",
            "wavstop",
        ]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

        ov, rate = wavs["overlap"]
        e_cym = tone_energy(ov, rate, 3200.0)
        e_kick = tone_energy(ov, rate, 120.0)
        self.assertGreater(e_cym, 1000.0, f"cymbal missing during overlap: {e_cym}")
        self.assertGreater(e_kick, 1000.0, f"kick missing during overlap: {e_kick}")

        tail, _ = wavs["tail"]
        e_tail_cym = tone_energy(tail, rate, 3200.0)
        self.assertGreater(e_tail_cym, 1000.0, f"cymbal tail cut off after kick: {e_tail_cym}")

    def test_ninth_hit_steals_oldest_voice_and_vb_headroom(self):
        # 9 distinct frequencies across slots 0..8; 8 voices active then 9th steals slot 0 (300 Hz).
        freqs = [300.0, 500.0, 750.0, 1050.0, 1400.0, 1800.0, 2250.0, 2750.0, 3300.0]
        script = ["wait 40", "master 4096", sysex(CMD_KIT_RETIRE, 2)]
        for i, f in enumerate(freqs):
            script.extend(load_slot(2, i, sine_pcm(1800, f, amp=6000)))
        for i in range(8):
            script.append(hit_pkt(2, i, 100))
            script.append("wait 6" if i == 7 else "wait 1")
        script.extend([
            "expect kit_active 8",
            "expect vb_cost_now >150",
            "expect vb_cost_now <2000",
            "expect xruns 0",
            hit_pkt(2, 8, 127),
            "wav ninth.wav",
            "wait 20",
            "wavstop",
            "expect kit_active 8",
            "expect xruns 0",
        ])
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

        pcm, rate = wavs["ninth"]
        e_oldest = tone_energy(pcm, rate, freqs[0])
        e_second = tone_energy(pcm, rate, freqs[1])
        e_newest = tone_energy(pcm, rate, freqs[8])
        self.assertLess(e_oldest, 50.0, f"oldest voice (slot 0) was not stolen: {e_oldest}")
        self.assertGreater(e_second, 400.0, f"second-oldest voice (slot 1) unexpectedly cut: {e_second}")
        self.assertGreater(e_newest, 500.0, f"newest 9th voice (slot 8) missing: {e_newest}")

    def test_pack_switch_drains_without_stale_tail(self):
        old_tone = sine_pcm(8000, 880.0, amp=20000)
        new_tone = sine_pcm(2000, 1760.0, amp=16000)
        script = [
            "wait 40",
            "master 4096",
            sysex(CMD_KIT_RETIRE, 3),
            *load_slot(3, 0, old_tone),
            hit_pkt(3, 0, 127),
            "wait 20",
            "expect kit_active 1",
            sysex(CMD_KIT_RETIRE, 4),
            "wav drained.wav",
            "wait 30",
            "wavstop",
            "expect kit_active 0",
            "expect kit_pack 4",
            # Stale hit for retired pack 3 must be ignored.
            hit_pkt(3, 0, 127),
            "wait 15",
            "expect kit_active 0",
            # New pack 4 loads and plays cleanly.
            *load_slot(4, 0, new_tone),
            hit_pkt(4, 0, 127),
            "wav newpack.wav",
            "wait 20",
            "wavstop",
            "expect xruns 0",
        ]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

        drained, _ = wavs["drained"]
        self.assertEqual(max(abs(v) for v in drained), 0, "stale tail after pack switch")

        newp, rate = wavs["newpack"]
        self.assertGreater(tone_energy(newp, rate, 1760.0), 1000.0)

    def test_double_tap_back_returns_home(self):
        # Single tap SEQ (Back) steps up one level (CB_RESAMPLE=6 -> CB_WAVE=4);
        # double-tap SEQ within 350 ms returns directly to CB_SYNTH (0).
        script = [
            "wait 100",
            "tap HOME",
            "tap SEL",
            "spin SELECT 2",
            "tap SEL",
            "expect cb_page 6",
            "wait 450",
            "tap SEQ",
            "expect cb_page 4",
            "tap HOME",
            "tap SEL",
            "spin SELECT 2",
            "tap SEL",
            "expect cb_page 6",
            "wait 450",
            "tap SEQ",
            "wait 100",
            "tap SEQ",
            "expect cb_page 0",
        ]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_hold_to_reset_defaults(self):
        script = [
            "wait 100",
            # Hold FX on CB_FX resets chorus=1, tone=70
            "tap FX",
            "expect cb_page 1",
            "spin K1 2",
            "spin K2 20",
            "expect cb_chorus 3",
            "expect cb_tone 90",
            "press FX",
            "wait 750",
            "release FX",
            "expect cb_chorus 1",
            "expect cb_tone 70",
            # Hold HOME on CB_SYNTH resets scan=32
            "tap HOME",
            "expect cb_page 0",
            "spin K2 20",
            "expect cb_scan 52",
            "press HOME",
            "wait 750",
            "release HOME",
            "expect cb_scan 32",
            # Hold SEL on CB_ORGAN resets stops=0, speed=0
            "tap SEL",
            "spin SELECT 5",
            "tap SEL",
            "expect cb_page 16",
            "spin K1 2",
            "spin K2 30",
            "expect organ_stops 3",
            "expect organ_speed 30",
            "press SEL",
            "wait 750",
            "release SEL",
            "expect organ_stops 1",
            "expect organ_speed 0",
        ]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_midi_cc123_all_notes_off_silences_kit_and_synth(self):
        long_tone = sine_pcm(12000, 880.0, amp=16000)
        script = [
            "wait 40",
            "master 4096",
            sysex(CMD_KIT_RETIRE, 5),
            *load_slot(5, 0, long_tone),
            hit_pkt(5, 0, 127),
            "wait 10",
            "expect kit_active 1",
            # Also hold a local chord voice
            "tap HOME",
            "tap SEL",
            "spin SELECT 4",
            "tap SEL",
            "expect cb_page 14",
            "key 0 down",
            "wait 30",
            "expect chord_voices 3",
            # CC 123 (0x7B) on MIDI ch 1 (0xB0) silences both kit and synth immediately
            "midi USB b0 7b 00",
            "wait 20",
            "expect kit_active 0",
            "expect chord_voices 0",
            "wav silence.wav",
            "wait 20",
            "wavstop",
        ]
        out, wavs, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        pcm, _ = wavs["silence"]
        self.assertEqual(max(abs(v) for v in pcm), 0, "voices remained audible after CC 123 panic")


    def test_cb_roll_hold_note_zoom_and_jump_cr(self):
        # Enter CB_ROLL on Track 3 (slot 2, Bass), select/hold a recorded note,
        # verify K1 edits Gate, K2 edits Velocity, B_EDIT cycles zoom, and B_SEL asks for a CR-only jump.
        roll_notes = [0] * 32
        roll_notes[10 * 2] = 64  # step 10 (Page 2), E4
        roll_notes[10 * 2 + 1] = 18  # gate 18
        sysex65 = "sysex f0 " + " ".join(f"{b:02x}" for b in [0x7d, 0x43, 0x42, 65, 2, 4]) + " f7"
        sysex57 = "sysex f0 " + " ".join(f"{b:02x}" for b in [0x7d, 0x43, 0x42, 57, 4, 0, 0, 0, 0, 127, 0, 0, 1, *roll_notes]) + " f7"
        sysex64 = "sysex f0 " + " ".join(f"{b:02x}" for b in [0x7d, 0x43, 0x42, 64, 1, 0, 1, 10, 64, 18, 0, 64, 60, 18, 1]) + " f7"
        sysex86 = "sysex f0 " + " ".join(f"{b:02x}" for b in [0x7d, 0x43, 0x42, 86, 2, 10, 64, 0, 0, 96]) + " f7"
        script = [
            "wait 20",
            sysex65,
            sysex57,
            sysex64,
            sysex86,
            "wait 20",
            "expect cb_page 10",
            "expect cb_detail_gate 18",
            "expect cb_detail_vel 96",
            "expect cb_roll_zoom 0",
            # K1 edits Gate, K2 edits Velocity while note is held
            "spin K1 4",
            "spin K2 -10",
            "wait 10",
            "expect cb_detail_gate 22",
            "expect cb_detail_vel 86",
            # EDIT cycles zoom 0 -> 1 -> 2 -> 0
            "tap EDIT",
            "expect cb_roll_zoom 1",
            "tap EDIT",
            "expect cb_roll_zoom 2",
            "tap EDIT",
            "expect cb_roll_zoom 0",
            "expect cb_roll_page 0",
            "expect cb_roll_base 60",
            # SEL (Go CR) asks the bridge to move only the Circuit Rhythm's pad
            # window to step 10 and pitch 64. The FM-1 keeps its own view,
            # zoom and selected note (#504).
            "tap EDIT",
            "expect cb_roll_zoom 1",
            "sysex_out",
            "tap SEL",
            "wait 10",
            "expect_sysex F0 7D 43 42 5B 02 0A 40 F7",
            "expect cb_roll_page 0",
            "expect cb_roll_base 60",
            "expect cb_roll_zoom 1",
            "expect cb_page 10",
            "expect cb_detail_gate 22",
            "expect cb_detail_vel 86",
        ]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_cb_roll_knobs_browse_notes_and_hold_edits(self):
        # Jason's layout (2026-12-23): while browsing the roll, K1 moves left/right and K2 up/down
        # to the nearest note; SEL (Go CR) takes the Rhythm to the pick. K1/K2 edit Gate and
        # Velocity only while a note is held on the Rhythm. K3 picks Overdub/Replace, K4 is Scan.
        hx = lambda *b: "sysex f0 " + " ".join(f"{v:02x}" for v in b) + " f7"
        roll = [0] * 32
        for step, pitch in ((2, 60), (5, 64), (9, 67), (12, 62)):
            roll[2 * step], roll[2 * step + 1] = pitch, 6
        segs = [v for step, pitch in ((2, 60), (5, 64), (9, 67), (12, 62)) for v in (pitch, step * 6, 6, 1)]
        held = lambda step, pitch, serial: hx(0x7d, 0x43, 0x42, 64, serial, 0, 1, step, pitch, 6, 0, *segs)
        pick = lambda step, pitch: [f"expect cb_detail_step {step}", f"expect cb_detail_pitch {pitch}", "expect cb_roll_held 0"]
        script = [
            "wait 20",
            hx(0x7d, 0x43, 0x42, 65, 2, 2),                 # Track 3 WTS
            hx(0x7d, 0x43, 0x42, 57, 4, 0, 0, 0, 0, 127, 0, 0, 1, *roll),
            "wait 20",
            "expect cb_page 10",
            "sysex_out",
            "spin K1 1", "wait 5", *pick(2, 60),              # nothing picked: the first note
            "expect_sysex F0 7D 43 42 5A 02 02 3C F7",          # the bridge follows the pick, with its pitch
            "spin K1 1", "wait 5", *pick(5, 64),
            "spin K1 -2", "wait 5", *pick(12, 62),             # left past the first note: round the bar
            "spin K2 1", "wait 5", *pick(5, 64),               # up: the nearest note above
            "spin K2 2", "wait 5", *pick(9, 67),               # the top note: it stays there
            "spin K2 -3", "wait 5", *pick(2, 60),
            "expect cb_detail_gate 6",                         # browsing moves, it does not edit
            sample("cb_scan"),
            "spin K4 5", "wait 5",
            sample("cb_scan"),
            "spin K3 1", "wait 5",                             # Replace: the take mode, not a Scan lock
            sample("cb_scan"),
            "sysex_out",
            "tap SEL", "wait 10",
            "expect_sysex F0 7D 43 42 5B 02 02 3C F7",          # Go CR at the pick
            # A pad held on the Rhythm (the bridge's SysEx 64 detail): K1 Gate, K2 Velocity.
            held(9, 67, 1), "wait 5",
            "expect cb_roll_held 1",
            "spin K1 3", "spin K2 -6", "wait 5",
            "expect cb_detail_step 9", "expect cb_detail_gate 9", "expect cb_detail_vel 90",
            # Released: the bridge's focus goes back to the FM-1's pick, which keeps browsing.
            held(2, 60, 2), "wait 5",
            "expect cb_roll_held 0",
            "spin K1 1", "wait 5", *pick(5, 64),
            held(5, 64, 3), "wait 5",                          # the bridge echoes the pick
            "expect cb_roll_held 0",
            "spin K2 1", "wait 5", *pick(9, 67),
        ]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        scans = values(out.stdout, "cb_scan")
        self.assertEqual(scans[1] - scans[0], 5, "K4 turns Scan")
        self.assertEqual(scans[2], scans[1], "K3 with nothing held leaves Scan alone")


if __name__ == "__main__":
    unittest.main()
