"""Exercise the 240px Songs browser with real font metrics and strip blits."""
import unittest

from test_display_feedback import run_harness


class SongBrowserPanel(unittest.TestCase):
    def test_list_and_dependencies(self):
        run_harness("tests/firmware/song_browser_panel_test.c", "song-browser-panel")
