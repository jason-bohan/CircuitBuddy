"""Exercise the shared ARP overlay on the FM-1 simulator and its Bass patch path."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageChops
from test_chord_engine import run, sysex
from test_display_feedback import run_harness
from test_fm1_mvp import HOST


class BassArpPanel(unittest.TestCase):
    def test_modes_render_and_edit_only_the_current_bass_lane(self):
        run_harness("tests/firmware/bass_arp_panel_test.c", "bass-arp-panel")

    def test_armed_track_two_renders_and_edits_only_its_session_patch(self):
        arm = sysex(111, 1, 1, 4, 40, 38, 0, 0, 80, 52, 96, 24, 0, 64)
        script = [
            "wait 120", sysex(65, 1, 2), "wait 40", "shot wts.png", "out",
            arm, "wait 40", "shot bass.png", "spin K1 3", "spin K2 -4", "wait 40",
            "shot filter.png", "expect cb_scan 32", "expect track_two_cutoff 43", "expect track_two_resonance 34",
            "spin SELECT 1", "spin K2 5", "wait 40", "expect track_two_decay 57",
            "tap SEL", "expect track_two_poly 1", "expect cb_page 0",
            # Stale WTS ARP/record gestures must not edit the parked take.
            sysex(109, 1, 2), "expect cb_arp_open 0", "tap ARP", "expect cb_arp_open 0", "tap REC",
            "expect_no_out USB AF 75 01", "expect_no_out USB AF 75 06",
            "tap PLAY", "expect_out USB AF 75 02",
            "sysex_out", "out",
            # Other Bass lane keeps its normal patch report and does not alter Track 2.
            sysex(72, 7, 70, 32, 0, 0), sysex(65, 7, 4), "expect cb_page 13",
            "spin K1 1", "wait 40",
            "expect_sysex F0 7D 43 42 49 07 47 20 00 00 50 34 60 18 00 40 F7",
            sysex(57, 4, 0, 1, 0, 0, 5, 0, 0, 1, 60, 8, *([0] * 30)),
            "expect cb_page 10", "spin K4 2", "wait 40",   # K4: the Bass roll's Res (#795)
            "expect_sysex F0 7D 43 42 49 07 47 22 00 00 50 34 60 18 00 40 F7",
            "expect track_two_cutoff 43", "expect track_two_resonance 34",
            # The opt-in reply contains the edited primary patch, not Track 8.
            sysex(111, 8, 1, 4, 1, 2, 3, 4),
            "expect_sysex F0 7D 43 42 6F 08 01 01 04 01 02 03 04 01 2B 22 01 00 50 39 60 18 00 40 F7",
            sysex(65, 1, 2), "wait 40", "expect cb_page 0",
            sysex(111, 3, 1, 4), "wait 40", "shot cleared.png",
            sysex(111, 8, 1, 4, 1, 2, 3, 5),
            "expect_sysex F0 7D 43 42 6F 08 01 01 04 01 02 03 05 00 F7",
            arm, "wait 40", "usb unplug", "wait 40", "shot unplugged.png",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "panel.txt"
            path.write_text("\n".join(script) + "\n")
            result = subprocess.run([str(HOST), str(path), tmp], check=False, cwd=tmp,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            images = [Image.open(Path(tmp) / f"{name}.png").convert("RGB")
                      for name in ("wts", "bass", "filter", "cleared", "unplugged")]
            wts, bass, filt, cleared, unplugged = images
            self.assertIsNotNone(ImageChops.difference(wts.crop((0, 0, 240, 50)),
                                                       bass.crop((0, 0, 240, 50))).getbbox())
            self.assertIsNotNone(ImageChops.difference(bass.crop((0, 50, 240, 120)),
                                                       filt.crop((0, 50, 240, 120))).getbbox())
            self.assertIsNone(ImageChops.difference(wts, cleared).getbbox())
            self.assertIsNone(ImageChops.difference(wts, unplugged).getbbox())

    def test_track_two_capture_reports_only_fresh_physical_keys(self):
        def capture(token, active):
            return sysex(111, 9, 1, 4, 11, 12, 13, token, active)

        arm = sysex(111, 1, 1, 4, 62, 38, 0, 0, 80, 52, 96, 24, 0, 64)
        scripted = [
            "wait 120", sysex(65, 1, 2), capture(1, 1), arm,
            "key 7 down 100", "wait 40", capture(2, 1), # No edge for a key already down.
            "key 7 up", "wait 40", sysex(111, 2, 1, 4, 60, 111), # Sequenced, not physical.
            "key 7 down 114", "wait 40", capture(2, 1), # Idempotent, preserves held keys.
            capture(3, 0), # A stale unsubscribe cannot stop capture 2.
            "key 7 up", "wait 40", sysex(111, 2, 1, 4, 60, 0),
            "expect_no_out USB 9E 3C 72", "expect_no_out USB 8E 3C 00",
            "key 8 down 100", "wait 40", sysex(65, 0, 1), sysex(65, 1, 2),
            "key 8 up", "wait 40", capture(2, 1), capture(3, 1), # Don't reopen a retired token.
            "key 7 down 105", "wait 40", capture(3, 0), "key 7 up", "wait 40",
            capture(4, 1), "key 7 down 106", "wait 40", sysex(111, 3, 1, 4),
            arm, "key 7 up", "wait 40", capture(5, 1),
            "key 7 down 107", "wait 40", "usb unplug", "wait 40", "usb plug", "wait 40",
            arm, capture(6, 1), "key 7 up", "wait 40",
            "key 7 down 108", "wait 40", "key 7 up", "wait 40",
            sysex(111, 11, 1, 4, 11, 12, 13, 99), # A wrong token cannot finish the feed.
            "key 8 down 102", "wait 40", sysex(111, 11, 1, 4, 11, 12, 13, 6),
            "key 8 up", "wait 40", sysex(111, 11, 1, 4, 11, 12, 13, 6),
            capture(7, 1), "key 8 down 102", "wait 40", sysex(111, 5, 1, 4, 11, 12, 13, 98),
            "key 8 up", "wait 40", "sysex_out",
        ]
        out, _, _ = run(scripted)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

        def expected(op, token, *payload):
            return bytes([240, 125, 67, 66, 111, op, 1, 1, 4, 11, 12, 13, token,
                          *payload, 247]).hex(" ").upper()

        capture_frames = [s.split("sysex< ", 1)[1] for s in map(str.strip, out.stdout.splitlines())
                          if s.startswith(("sysex< F0 7D 43 42 6F 09", "sysex< F0 7D 43 42 6F 0A",
                                           "sysex< F0 7D 43 42 6F 0B"))]
        self.assertEqual(capture_frames, [
            expected(9, 1, 0), expected(9, 2, 1), expected(10, 2, 0, 7, 60, 114),
            expected(9, 2, 1), expected(9, 3, 0), expected(10, 2, 1, 7, 60, 0),
            expected(10, 2, 2, 8, 61, 100), expected(9, 2, 0), expected(9, 2, 0),
            expected(9, 3, 1), expected(10, 3, 0, 7, 60, 105), expected(9, 3, 0),
            expected(9, 4, 1), expected(10, 4, 0, 7, 60, 106), expected(9, 4, 0),
            expected(9, 5, 1), expected(10, 5, 0, 7, 60, 107),
            expected(9, 6, 1), expected(10, 6, 0, 7, 60, 108), expected(10, 6, 1, 7, 60, 0),
            expected(11, 99, 0, 0, 0), expected(10, 6, 2, 8, 61, 102),
            expected(11, 6, 1, 3, 0), expected(11, 6, 0, 0, 0),
            expected(9, 7, 1), expected(10, 7, 0, 8, 61, 102), expected(9, 7, 0),
        ], out.stdout)

    def test_track_two_picker_requires_fresh_matching_confirmation(self):
        def picker(op, token, *tail):
            return sysex(111, op, 1, 4, 11, 12, 13, token, *tail)

        arm = sysex(111, 1, 1, 4, 62, 38, 0, 0, 80, 52, 96, 24, 0, 64)
        script = [
            "wait 120", picker(5, 1), "expect track_two_picker 0",
            sysex(65, 1, 2), picker(5, 1), "wait 40",
            "expect track_two_picker 1", "shot picker.png", "sysex_out",
            "spin SELECT 1", "spin K1 9", "expect cb_scan 32",
            "expect track_two_picked 1", "expect track_two_picker 1",
            "tap SEL", "expect track_two_picker 2",
            "expect_sysex F0 7D 43 42 6F 06 01 04 0B 0C 0D 01 01 F7",
            "tap SEL", "tap SEQ", "expect track_two_picker 2",
            "spin SELECT -1", "expect track_two_picked 1",
            picker(7, 2, 1), "expect track_two_picker 2",
            picker(7, 1, 1), "expect track_two_picker 2", # Not armed yet.
            arm, picker(7, 1, 0), "expect track_two_picker 2", # Wrong engine.
            picker(7, 1, 1), "expect track_two_picker 0",
            picker(5, 1), "expect track_two_picker 0", # Never reuse intent.
            picker(5, 2), "expect track_two_picked 1", "spin SELECT -1",
            "tap SEL", "expect track_two_picker 2",
            "expect_sysex F0 7D 43 42 6F 06 01 04 0B 0C 0D 02 00 F7",
            picker(7, 2, 2), "expect track_two_picker 3",
            "tap SEQ", "expect track_two_picker 0",
            picker(5, 3), "spin SELECT -1", "tap SEL", "wait 5100",
            "expect track_two_picker 3", picker(7, 3, 0), "expect track_two_picker 3",
            "tap HOME", picker(5, 4), "expect track_two_picker 1",
            "spin SELECT -1", "tap SEL", sysex(111, 3, 1, 4),
            picker(7, 4, 0), "expect track_two_picker 0",
            picker(5, 5), "expect track_two_picked 0", "spin SELECT 1", "tap SEL",
            sysex(80, 0, 1, 1), "expect track_two_picker 0",
            picker(7, 5, 1), "expect track_two_picker 0",
            picker(5, 6), "expect track_two_picker 1",
            sysex(65, 7, 4), sysex(65, 1, 2), "expect track_two_picker 0",
            picker(5, 7), "expect track_two_picker 1", "usb unplug", "wait 40",
            "expect track_two_picker 0", picker(5, 8), "expect track_two_picker 0",
            "sysex_out",
        ]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(out.stdout.count("sysex< F0 7D 43 42 6F 06 01 04"), 5)

    def test_assigned_synths_edit_current_lane_and_reject_stale_shortcuts(self):
        script = ["wait 100"]
        for kind, page in [(2, 0), (5, 14), (6, 15), (7, 16)]:
            script.extend([sysex(74, 3, kind), sysex(65, 3, kind), "wait 40",
                           sysex(109, 3, kind, 2), "expect cb_arp_mode 2",
                           sysex(109, 3), sysex(109, 4, kind), "expect cb_arp_open 0",
                           sysex(109, 3, kind), sysex(109, 3, kind), "wait 40", "expect cb_arp_open 1",
                           "sysex_out", "spin SELECT 1", "expect cb_arp_mode 3",
                           f"expect_sysex F0 7D 43 42 6D 03 {kind:02X} 03 F7",
                           "tap HOME", "expect cb_arp_open 0", f"expect cb_page {page}",
                           sysex(109, 3, 4, 0), sysex(109, 3, kind, 4), "expect cb_arp_mode 3"])
        # The same engine assigned to a different slot has an independent mode.
        script.extend([sysex(74, 4, 7), sysex(65, 4, 7), "expect cb_arp_mode 0",
                       sysex(109, 3, 7), "expect cb_arp_open 0",
                       sysex(65, 3, 7), "expect cb_arp_mode 3",
                       sysex(65, 1, 2), sysex(109, 1, 2), "expect cb_arp_open 1",
                       "spin SELECT 1", "expect_sysex F0 7D 43 42 6D 01 02 01 F7",
                       sysex(65, 0, 1), "wait 40", "expect cb_arp_open 0"])
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_formant_knobs_stay_on_the_overlay(self):
        rack = [1, 0, 1, 2, 0, 1, 0, 0, 0, 8, 1, 2] + [0] * 12
        script = ["wait 100", sysex(104, 3, 1), sysex(87, *rack), sysex(65, 3, 8),
                  sysex(104, 0, 9, 21, 64, 1), "wait 40", "expect cb_page 17",
                  sysex(109, 3, 8), "expect cb_arp_open 1", "sysex_out",
                  "spin K1 3", "spin SELECT 1", "expect cb_arp_mode 1",
                  "expect_sysex F0 7D 43 42 6D 03 08 01 F7", "sysex_out",
                  "tap HOME", "expect cb_page 17", "expect cb_arp_open 0",
                  "spin K1 2", "expect_sysex F0 7D 43 42 69 01 42 F7"]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertNotIn("sysex< F0 7D 43 42 69 ", out.stdout)

    def test_local_picker_engines_have_independent_modes(self):
        script = ["wait 80", "sysex_out"]
        for picker, page, mode in [(4, 14, 1), (5, 16, 2), (6, 15, 3)]:
            script.extend(["tap HOME", "tap SEL", f"spin SELECT {picker}", "tap SEL",
                           f"expect cb_page {page}", "expect cb_arp_mode 0", "tap ARP",
                           f"spin SELECT {mode}", "tap ARP", f"expect cb_arp_mode {mode}"])
        script.extend(["tap HOME", "tap SEL", "spin SELECT 4", "tap SEL",
                       "expect cb_arp_mode 1", "sysex_out"])
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertNotIn("sysex< F0 7D 43 42 6D ", out.stdout)
