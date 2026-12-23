"""The no-bridge FM-1 must not overwrite a stale Resample SAVE target (#853)."""
import io
import sys
import tempfile
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import CB_RESAMPLE
from rhythm_card import wav

try:
    import unicorn
except ImportError:
    unicorn = None


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubResampleSaveGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def take(self, name):
        card = {"name": "Disposable project", "slots": [0] * 8,
                "samples": [{"id": 0, "name": name, "pcm": [1000, -1000] * 128}]}
        c = Chain(self.host, {}, card=card, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        c.pump(500)
        c.fm1_tap("HOME")
        c.fm1_turn("SELECT", 2); c.pump(100); c.fm1_tap("SEL")
        self.assertEqual(c.fm1_value("cb_page"), CB_RESAMPLE)
        c.fm1_tap("REC"); c.fm1_key(7, 100); c.pump(180); c.fm1_key(7, 0); c.fm1_tap("REC")
        frames = c.fm1_value("take_frames")
        self.assertGreater(frames, 100)
        c.fm1_tap("SAVE"); c.pump(600)
        self.assertEqual(c.fm1_value("take_phase"), 2, c.hub_log_text(30))
        return c, frames

    def reject(self, c, frames, slot):
        # Simulate a sample added externally between the two deliberate SAVE presses.
        c.card.samples[slot] = (f"{slot:02}_User.wav", wav([12000, -12000] * 128, 48000))
        before = dict(c.card.samples)
        c.fm1_tap("SAVE"); c.pump(2000)
        self.assertEqual(c.fm1_value("take_phase"), 0, c.hub_log_text(40))
        self.assertEqual(c.fm1_value("take_frames"), frames)
        self.assertFalse(c.card.session)
        self.assertEqual(c.card.writes, [], "not even a write header may reach the card")
        self.assertEqual(c.card.samples, before)
        return before

    def test_occupied_new_slot_refuses_then_explicit_retry_uses_next_free_slot(self):
        c, frames = self.take("00_Kick.wav")
        before = self.reject(c, frames, 1)
        c.fm1_tap("SAVE"); c.pump(600)
        self.assertEqual(c.fm1_value("take_phase"), 2)
        c.fm1_tap("SAVE"); c.pump(6000)
        self.assertEqual(c.fm1_value("take_phase"), 0)
        self.assertFalse(c.card.session)
        self.assertEqual(c.card.written, [(2, "02_CB Take 01.wav", True)])
        for slot, original in before.items():
            self.assertEqual(c.card.samples[slot], original)
        with wave.open(io.BytesIO(c.card.samples[2][1]), "rb") as read:
            self.assertEqual(read.getframerate(), 48000)
            self.assertEqual(read.getnframes(), frames * 320 // 147)
            self.assertTrue(any(read.readframes(read.getnframes())))

    def test_cb_take_replaced_by_user_file_is_not_overwritten(self):
        c, frames = self.take("00_CB Take 03.wav")
        c.fm1_turn("SELECT", 1); c.pump(40)
        self.assertEqual(c.fm1_value("take_pick"), 1)
        self.reject(c, frames, 0)


if __name__ == "__main__":
    unittest.main()
