"""Standalone parts SAVE must keep the project confirmed at the gesture (#717)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from hub_walkthrough import CARD  # noqa: E402

try:
    import unicorn
except ImportError:
    unicorn = None


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class PartsSaveTarget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def rig(self):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        c.pump(1500)
        c.to_bridge("rhythm", [0xCF, 5])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap(2)
        c.fm1_turn("SELECT", 2)
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(600)
        c.rhythm_tap(9)
        for pad in (0, 4):
            c.rhythm_pad(pad)
            c.pump(80)
            c.rhythm_pad(pad, 0)
        c.pump(300)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        self.assertEqual(c.card.writes, [])
        return c

    def test_confirmed_pack_saves_the_current_part(self):
        c = self.rig()
        c.fm1_tap("SAVE")
        c.pump(2500)
        self.assertEqual(len(c.card.written), 1, c.hub_log_text())
        self.assertRegex(c.card.written[0][1], r"^\d\d_CB Parts 06-0001\.wav$")
        self.assertTrue(c.card.written[0][2])
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)

    def test_pack_change_at_save_settings_refuses_all_writes(self):
        c = self.rig()
        # A different pack is already active when SAVE asks for settings.
        # No Program Change: the old in-memory parts must not follow this reply.
        c.rhythm.pack = c.card.pack = 8
        before = dict(c.card.samples)
        c.fm1_tap("SAVE")
        c.pump(2500)
        self.assertEqual(c.card.writes, [], "SAVE must refuse before opening a write header")
        self.assertEqual(c.card.written, [])
        self.assertTrue(c.card.samples == before)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2, "retain unsaved edits")


    def test_pack_change_after_header_never_retargets_block_or_rename(self):
        c = self.rig()
        before = dict(c.card.samples)
        original_answer = c.card.answer
        changed = False

        def interrupt_after_header(msg):
            nonlocal changed
            replies = original_answer(msg)
            if (not changed and len(msg) >= 28 and msg[7] == 1 and msg[19] == 1):
                changed = True
                # The card model accepts the original pack's write. Inject a
                # settings reply for B before the stream, without a project notice.
                c.rhythm.pack = 8
                replies += c.rhythm.receive([240, 0, 32, 41, 1, 99, 73, 247])
            return replies

        c.card.answer = interrupt_after_header
        c.fm1_tap("SAVE")
        c.pump(3000)
        self.assertTrue(changed, "the write-header race was exercised")
        for m in c.card.writes:
            self.assertEqual(m[9] if m[7] == 7 else m[17], 7, "no request targets pack B")
        self.assertFalse(any(m[7] == 7 for m in c.card.writes), "never rename after identity becomes unknown")
        self.assertEqual(c.card.written, [])
        self.assertTrue(c.card.samples == before)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)


if __name__ == "__main__":
    unittest.main()
