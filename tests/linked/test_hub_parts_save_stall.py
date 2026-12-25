"""Exercise standalone parts SAVE when the connected USB output has no room (#717)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_parts_save_target as target
from chain import build_serve_host

FILES = [0xF0, 0, 32, 41, 1, 99, 3]


@unittest.skipIf(target.unicorn is None, "unicorn is not installed")
class PartsSaveStall(unittest.TestCase):
    rig = target.PartsSaveTarget.rig

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    @staticmethod
    def room(c, budget):
        result = c.fm1_cmd(f"usbh room {budget}", lambda t: t.startswith(("ok", "fail")))
        if result[-1] != "ok":
            raise AssertionError(result)

    def stall_header(self, c, budget):
        answer = c.card.answer
        stalled = []

        def stall(msg):
            replies = answer(msg)
            if msg[:8] == FILES + [1] and msg[19] == 1:
                c.card.answer = answer
                self.room(c, budget)
                stalled.append(True)
            return replies

        c.card.answer = stall
        return stalled

    def wait_stall(self, c, stalled, budget):
        # The WRITE follows a native reference scan now. Measure the stall
        # from the actual header, not from the SAVE button.
        for _ in range(120):
            c.pump(50)
            if stalled and (not budget or c._hub_sysex): break
        self.assertTrue(stalled, c.hub_log_text(30))
        self.assertEqual(c.fm1_value("direct_job"), 18)
        self.assertEqual(bool(c._hub_sysex), budget > 0)

    def verify(self, c, original):
        self.assertEqual(c.card.written, [(2, "02_CB Parts 06-0001.wav", True)])
        self.assertTrue({k: v for k, v in c.card.samples.items() if k != 2} == original)
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)

    def test_short_stall_resumes(self):
        c = self.rig()
        original = dict(c.card.samples)
        stalled = self.stall_header(c, 0)
        c.fm1_tap("SAVE")
        self.wait_stall(c, stalled, 0)
        c.pump(1800)
        self.assertNotEqual(c.fm1_value("direct_job"), 0)
        self.room(c, -1)
        c.pump(3500)
        self.verify(c, original)

    def test_zero_and_partial_stream_stalls_timeout_and_preserve_edits(self):
        for budget in (0, 24):
            with self.subTest(budget=budget):
                self.check_stall(budget)

    def check_stall(self, budget):
        c = self.rig()
        original = dict(c.card.samples)
        deliver = c._hub_out
        aborted = []

        # A new F0 abandons an incomplete SysEx in the test transport.
        # This is not an assertion about the physical card's rollback semantics.
        def resync(data):
            if c._hub_sysex and data[0] == 0xF0:
                aborted.append(bytes(c._hub_sysex))
                c._hub_sysex = []
            deliver(data)

        c._hub_out = resync
        stalled = self.stall_header(c, budget)
        start = len(c.hub_log)
        c.fm1_tap("SAVE")
        self.wait_stall(c, stalled, budget)
        c.pump(700)
        self.assertNotEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(bool(c._hub_sysex), budget > 0)
        c.pump(2500)
        c._hub_in(FILES + [4] + [0]*8 + [5, 7, 2, 0xF7])  # old header ACK is not progress
        c.pump(2500)
        self.assertEqual(c.fm1_value("direct_connected"), 1)
        self.assertEqual(c.fm1_value("direct_job"), 0, "no forward bytes must time out")
        self.assertEqual(c.card.written, [])
        self.assertTrue(c.card.samples == original)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        self.assertFalse(any(m[:8] == FILES + [7] for _, way, m in c.hub_log[start:] if way == "F->R"))
        self.room(c, -1)
        c.pump(700)
        self.assertFalse(c.card.session)
        self.assertEqual(bool(aborted), budget > 0)
        c.fm1_tap("SAVE")
        c.pump(7000)
        self.verify(c, original)


if __name__ == "__main__":
    unittest.main()
