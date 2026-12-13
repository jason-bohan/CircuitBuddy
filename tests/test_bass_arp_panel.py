"""Compile and exercise the native Bass ARP panel in isolation from input routing."""
import unittest

from test_display_feedback import run_harness


class BassArpPanel(unittest.TestCase):
    def test_modes_render_and_edit_only_the_current_bass_lane(self):
        run_harness("tests/bass_arp_panel_test.c", "bass-arp-panel")
