"""Exercise the actual FM-1 LCD renderer with a sparse pack catalogue."""
import unittest
from test_display_feedback import run_harness


class RhythmPacksPanelTest(unittest.TestCase):
    def test_numbered_map_and_confirmed_active_marker(self):
        run_harness("tests/firmware/rhythm_packs_panel_test.c", "rhythm-packs-panel")
