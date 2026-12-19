"""Native FM-1 packs controller protocol and LCD rehearsal."""
import unittest
from test_display_feedback import run_harness


class RhythmPacksControllerTest(unittest.TestCase):
    def test_cached_pages_and_link_retirement(self):
        run_harness("tests/firmware/rhythm_packs_controller_test.c", "rhythm-packs-controller")
