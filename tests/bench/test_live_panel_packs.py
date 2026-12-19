"""Opt-in paired bench with the compiled FM-1, 7474 and an offline card image."""
import os
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "emulation_dashboard"))


@unittest.skipUnless(os.getenv("CB_LIVE_PANEL_IMAGE"), "requires a private Rhythm guest and disposable card image")
class LivePanelPacks(unittest.TestCase):
    def test_play_stop_releases_the_fm1_refresh_in_the_same_guest(self):
        from paired_packs import PairedPacksSession
        from rhythm_panel_transport import make_guest, press_transport

        session = PairedPacksSession(sd_image=os.environ["CB_LIVE_PANEL_IMAGE"],
                                     guest_factory=make_guest, transport_driver=press_transport)
        try:
            result = session.open()
            self.assertTrue(result["session_open"], result["detail"])
            for action, event, state in (("play", "fa", "Playing"), ("stop", "fc", "Stopped")):
                result = session.transport(action)
                self.assertEqual(result["status"], "Passed", result["detail"])
                self.assertEqual(result["transport_state"], state)
                self.assertIn({"source": "Rhythm", "data": event}, result["trace"])
                self.assertNotIn({"source": "Bench → rhythm", "data": event}, result["trace"])
            result = session.refresh()
            self.assertTrue(result["session_open"], result["detail"])
            self.assertEqual(result["transport_state"], "Stopped")
            self.assertIn({"source": "Bridge → rhythm", "data": "f0 00 20 29 01 63 03 40 f7"},
                          result["trace"], result["detail"])
            self.assertTrue(result["png_bytes"].startswith(b"\x89PNG"))
        finally:
            session.close()
