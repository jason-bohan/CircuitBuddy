"""Exercise the shared ARP overlay on the FM-1 simulator and its Bass patch path."""
import unittest

from test_display_feedback import run_harness
from test_chord_engine import run, sysex


class BassArpPanel(unittest.TestCase):
    def test_modes_render_and_edit_only_the_current_bass_lane(self):
        run_harness("tests/bass_arp_panel_test.c", "bass-arp-panel")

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
