"""Native LCD and SysEx rehearsal; no connected instrument required."""
import unittest
from test_display_feedback import run_harness


class HostedArpPanelTest(unittest.TestCase):
    def test_confirmed_controls_and_stale_frames(self):
        run_harness("tests/firmware/hosted_arp_panel_test.c", "hosted-arp-panel")
