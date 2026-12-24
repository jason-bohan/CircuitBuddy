"""Render the FM-1 naming panel with the host firmware fonts."""
import unittest
from pathlib import Path

from test_display_feedback import run_harness


@unittest.skipUnless((Path(__file__).resolve().parents[2] / "firmware/song-name-editor.h").is_file(),
                     "Shared name editor from #1025 has not landed yet")
class SongNamePanel(unittest.TestCase):
    def test_panel_controls_and_lcd(self):
        run_harness("tests/firmware/song_name_panel_test.c", "song-name-panel")
