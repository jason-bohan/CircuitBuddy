"""Render the FM-1 naming panel with the host firmware fonts."""
import unittest

from test_display_feedback import run_harness


class SongNamePanel(unittest.TestCase):
    def test_panel_controls_and_lcd(self):
        run_harness("tests/firmware/song_name_panel_test.c", "song-name-panel")
