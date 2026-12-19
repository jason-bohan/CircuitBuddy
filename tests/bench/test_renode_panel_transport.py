"""Exercise the SPI4 switch through an unmodified 7474 guest and USB IN."""
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/emulation_dashboard"))
from rhythm_panel_transport import make_guest, press_transport


@unittest.skipUnless(os.getenv("CB_LIVE_RHYTHM_PANEL") == "1", "requires the staged Renode 7474 guest")
class RhythmPanelTransport(unittest.TestCase):
    def test_repeated_taps_emit_start_and_stop_from_the_guest(self):
        def transport(packets):
            return [raw[1] for packet in packets for raw in [bytes.fromhex(packet)]
                    if len(raw) == 4 and raw[0] == 15 and raw[1] in (250, 251, 252)]

        with make_guest() as guest:
            self.assertEqual((guest.enum_info["vid"], guest.enum_info["pid"]), ("1235", "0138"))
            self.assertEqual(transport(guest.tick(50)), [])
            for action, expected in [("play", 250), ("stop", 252)] * 2:
                self.assertEqual(transport(press_transport(guest, action)), [expected])
                self.assertEqual(transport(guest.tick(50)), [])
