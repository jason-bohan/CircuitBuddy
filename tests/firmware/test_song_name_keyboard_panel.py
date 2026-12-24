"""Verify the real firmware LCD renderer for the 32-pad naming keyboard."""
import unittest

from test_display_feedback import run_harness


class SongNameKeyboardPanel(unittest.TestCase):
    def test_screen_and_physical_key_positions(self):
        run_harness("tests/firmware/song_name_keyboard_panel_test.c", "song-name-keyboard-panel")
