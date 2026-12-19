"""Native FX menu tests on the FM-1 host simulator (firmware/app.c, firmware/chorus-panel.h).

Run with the Linux host build:
  python3 platform/fm1-base/tools/build.py firmware --host
  PYTHONPATH=tests python3 -B -m unittest tests.test_native_fx_menu -v
"""
import array
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

from PIL import Image, ImageChops

from test_fm1_mvp import HOST


def sysex(*body):
    return "sysex " + bytes([240, 125, 67, 66, *body, 247]).hex(" ")


def run_host(script):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "fx_menu.txt"
        path.write_text("\n".join(script) + "\n")
        res = subprocess.run(
            [str(HOST), str(path), folder],
            cwd=folder,
            capture_output=True,
            text=True,
        )
        frames = {}
        for png in Path(folder).glob("*.png"):
            frames[png.stem] = Image.open(png).convert("RGB")
        wavs = {}
        for wav_path in Path(folder).glob("*.wav"):
            with wave.open(str(wav_path), "rb") as wav:
                pcm = array.array({2: "h", 4: "i"}[wav.getsampwidth()])
                pcm.frombytes(wav.readframes(wav.getnframes()))
                wavs[wav_path.stem] = (pcm, wav.getnchannels())
        return res, frames, wavs


class NativeFxMenuTests(unittest.TestCase):
    def test_wts_slot_controls_bypass_and_clean_exit(self):
        # Assign WTS to slot 2 (Track 3) and enter CB_ROLL on slot 2, with a held key and transport.
        roll_header = sysex(57, 4, 0, 2, 0, 0, 9, 0, 0, 1, *([0] * 32))
        roll_notes = sysex(64, 1, 0, 1, 127, 0, 0, 0, 60, 0, 36, 1)
        script = [
            "wait 100",
            sysex(80, 7, 5, 0),
            sysex(74, 2, 2),
            sysex(81, 2, 32, 0, 70),
            sysex(65, 2, 2),
            "expect cb_page 0",
            roll_header,
            roll_notes,
            "wait 30",
            "expect cb_page 10",
            # Hold a key and start transport before opening Track FX.
            "key 7 down",
            "wait 25",
            "expect_out USB 9E 3C 64",
            "tap PLAY",
            "wait 20",
            "expect_out USB AF 75 02",
            "out",
            # Open Track FX on slot 2 from CB_ROLL.
            "tap FX",
            "wait 30",
            "expect cb_page 10",
            "expect cb_track_fx 2",
            "expect cb_chorus 0",
            "shot track3_bypass.png",
            # SEL cycles mode (0 -> 1 -> 2 -> 3 -> 0), K1 steps mode, K2 adjusts tone.
            "tap SEL",
            "wait 20",
            "expect cb_chorus 1",
            "expect_sysex F0 7D 43 42 52 07 05 02 5D 01 F7",
            "expect_no_out USB BE 5D 01",
            "spin K1 1",
            "wait 20",
            "expect cb_chorus 2",
            "expect_sysex F0 7D 43 42 52 07 05 02 5D 02 F7",
            "spin K2 15",
            "wait 20",
            "expect cb_tone 85",
            "expect_sysex F0 7D 43 42 52 07 05 02 4A 55 F7",
            "shot track3_active.png",
            # Exit with FX back to exact previous page (CB_ROLL = 10) without releasing held note.
            "tap FX",
            "wait 25",
            "expect cb_track_fx 0",
            "expect cb_page 10",
            "expect_no_out USB 8E 3C 00",
            # Re-open and exit with SEQ -> still returns to CB_ROLL = 10.
            "tap FX",
            "wait 20",
            "expect cb_track_fx 2",
            "tap SEQ",
            "wait 20",
            "expect cb_track_fx 0",
            "expect cb_page 10",
            "expect_no_out USB 8E 3C 00",
            # Release held key after exiting FX menu.
            "key 7 up",
            "wait 25",
            "expect_out USB 8E 3C 00",
        ]
        res, frames, _ = run_host(script)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIsNotNone(frames["track3_bypass"].crop((0, 0, 240, 18)).getbbox())
        self.assertIsNotNone(frames["track3_active"].crop((8, 50, 232, 152)).getbbox())
        diff = ImageChops.difference(frames["track3_bypass"], frames["track3_active"])
        self.assertIsNotNone(diff.getbbox(), "bypass vs active chorus must update display")

    def test_two_sounding_wts_lanes_stay_independent(self):
        def render_lanes(play_a, play_b, edit_a):
            script = [
                "wait 100",
                "master 1300",
                sysex(80, 7, 5, 0),
                sysex(74, 2, 2),
                sysex(74, 3, 2),
                sysex(81, 2, 28, 0, 70),
                sysex(81, 3, 64, 0, 70),
                sysex(65, 2, 2),
            ]
            if play_a:
                script.append("midi USB 92 3C 50")
            if play_b:
                script.append("midi USB 93 48 50")
            script += ["wait 60", "tap FX", "wait 25", "expect cb_track_fx 2"]
            if edit_a:
                script += [
                    "spin K1 2",
                    "spin K2 30",
                    "wait 20",
                    "expect cb_chorus 2",
                    "expect cb_tone 100",
                ]
            else:
                script += ["spin K1 -1", "wait 20", "expect cb_chorus 0", "expect cb_tone 70"]
            script += [
                "wav mix.wav",
                "wait 100",
                "wavstop",
                "tap FX",
                "wait 20",
                "expect cb_track_fx 0",
                # Switch to lane B (slot 3) and verify its chorus/tone stayed untouched.
                sysex(65, 3, 2),
                "tap FX",
                "wait 20",
                "expect cb_track_fx 3",
                "expect cb_chorus 0",
                "expect cb_tone 70",
            ]
            res, _, wavs = run_host(script)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            pcm, ch = wavs["mix"]
            self.assertEqual(ch, 2)
            return pcm

        b_only_plain = render_lanes(False, True, False)
        b_only_after_a_edit = render_lanes(False, True, True)
        self.assertEqual(b_only_plain, b_only_after_a_edit, "editing lane A chorus must not alter sounding lane B")
        self.assertTrue(any(b_only_plain))

        both_plain = render_lanes(True, True, False)
        both_edited = render_lanes(True, True, True)
        self.assertNotEqual(both_plain, both_edited)

    def test_shared_organ_route_and_unavailable_route_distinction(self):
        script = [
            "wait 100",
            sysex(80, 7, 5, 0),
            # 1. Assigned Organ on slot 4 -> SHARED route, no edits sent.
            sysex(74, 4, 7),
            sysex(65, 4, 7),
            "wait 20",
            "expect cb_page 16",
            "out",
            "tap FX",
            "wait 25",
            "expect cb_track_fx 8",
            "expect cb_page 16",
            "spin K1 1",
            "spin K2 20",
            "tap SEL",
            "wait 20",
            "expect cb_chorus 1",
            "expect_no_out USB BE 5D 02",
            "expect_no_out USB BE 4A 5A",
            "shot organ_shared.png",
            "tap FX",
            "wait 20",
            "expect cb_track_fx 0",
            "expect cb_page 16",
            # 2. Assigned Bass on slot 3 -> UNAVAILABLE route, no edits sent.
            sysex(74, 3, 4),
            sysex(65, 3, 4),
            "wait 20",
            "expect cb_page 13",
            "out",
            "tap FX",
            "wait 25",
            "expect cb_track_fx 1",
            "expect cb_page 13",
            "spin K1 1",
            "spin K2 20",
            "tap SEL",
            "wait 20",
            "expect cb_chorus 1",
            "expect_no_out USB BE 5D 02",
            "shot bass_unavailable.png",
            "tap SEQ",
            "wait 20",
            "expect cb_track_fx 0",
            "expect cb_page 13",
            # 3. Primary WTS (slot 1) -> FM-1 OUT master insert (CB_FX = 1).
            sysex(65, 1, 2),
            "wait 20",
            "tap FX",
            "wait 25",
            "expect cb_page 1",
            "expect cb_track_fx 0",
            "shot master_insert.png",
        ]
        res, frames, _ = run_host(script)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        # Verify no SysEx 82 (track FX edit) was ever emitted during shared/unavailable tests.
        self.assertNotIn("sysex out (11 bytes)", res.stdout)
        self.assertIsNotNone(
            ImageChops.difference(frames["organ_shared"], frames["bass_unavailable"]).getbbox(),
            "shared route screen must be distinct from unavailable route screen",
        )
        self.assertIsNotNone(
            ImageChops.difference(frames["organ_shared"], frames["master_insert"]).getbbox(),
            "shared route screen must be distinct from master insert screen",
        )


if __name__ == "__main__":
    unittest.main()
