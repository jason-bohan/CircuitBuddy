"""Uncached Buddy Play discovery/knob reads must not interrupt the Rhythm (#874)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import BLUNT, BP_CARD
from rhythm_standin import RhythmStandin
from test_buddy_play_knob_file import DEFAULTS, knob_file, session_row

try:
    import unicorn
except ImportError:
    unicorn = None

FILES = [0xf0, 0, 32, 41, 1, 99, 3]


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class BuddyPlayReadClock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def rig(self):
        c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        c.card.samples[81] = ("81_Gilt.wav", c.card.samples[80][1])
        for project, slot, cutoff in ((5, 2, 38), (6, 3, 91)):
            knobs = DEFAULTS.copy()
            knobs[0] = cutoff
            c.card.samples[slot] = (f"{slot:02d}_CB Knobs {project + 1:02d}-0001.wav",
                                    knob_file([("Blunt", session_row(knobs))]))
        c.to_bridge("rhythm", [0xcf, 5]); c.pump(100)
        return c

    @staticmethod
    def choose(c):
        for i in (3, 4, 5):
            c.rhythm_tap(i)

    @staticmethod
    def clocks(c, count=18):
        for _ in range(count):
            c.to_bridge("rhythm", [0xf8]); c.pump(40)

    @staticmethod
    def outbound(c, start):
        return [m for _, way, m in c.hub_log[start:] if way == "F->R"]

    def opens(self, c, start):
        return [m for m in self.outbound(c, start) if m[:8] == FILES + [64]]

    def cutoff(self, c, value):
        self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(40))
        levels = [m[2] for m in self.outbound(c, 0) if len(m) == 3 and m[0] & 0xf0 == 0xb0 and m[1] == 27]
        self.assertEqual(levels[-1], value, c.hub_log_text(40))

    def test_unknown_clock_defers_discovery_and_knob_read(self):
        c = self.rig()
        self.clocks(c, 1); start = len(c.hub_log)
        self.choose(c); self.clocks(c)
        self.assertEqual(self.opens(c, start), [])
        self.assertEqual(c.card.reads, [])
        self.assertEqual(c.fm1_value("bp_ready"), 0)
        c.pump(900)  # silence alone is not an observed Stop
        self.assertEqual(self.opens(c, start), [])
        c.to_bridge("rhythm", [0xfc]); self.clocks(c, 55)
        # Gilt is the first name in the catalogue. Choose Blunt from the warm list.
        c.fm1_turn("PRESET", 1); c.pump(1500)
        self.cutoff(c, 38)
        self.assertIn((5, 7, 2), c.card.reads)
        self.assertEqual(c.card.writes, [])
        self.assertFalse(any(m in ([0xfa], [0xfc], [0xf8]) for m in self.outbound(c, start)))

    def test_mid_directory_clock_retire_and_retry(self):
        c = self.rig()
        answer = c.card.answer
        held = []
        def delay(msg):
            replies = answer(msg)
            if msg[:8] == FILES + [11] and not held:
                held.extend(replies or [])
                return []
            return replies
        c.card.answer = delay
        c.rhythm_tap(3)
        for _ in range(25):
            c.pump(80)
            if held:
                break
        self.assertTrue(held, c.hub_log_text(30))
        self.assertTrue(c.card.session)
        c.to_bridge("rhythm", [0xfa]); self.clocks(c)
        self.assertFalse(c.card.session)
        self.assertEqual(c.fm1_value("bp_ready"), 0)
        for packet in held:
            c._hub_in(packet)
        self.clocks(c, 10)
        self.assertEqual(c.fm1_value("bp_ready"), 0)
        c.card.answer = answer
        c.to_bridge("rhythm", [0xfc]); self.clocks(c, 55)
        self.assertEqual(c.fm1_value("bp_ready"), 2)
        self.assertIn((5, 7, 2), c.card.reads)

    def hold_automatic_read(self, c, job):
        answer = c.card.answer
        held = []

        def delay(msg):
            replies = answer(msg)
            if job == 7 and msg[:8] == FILES + [11] and not held:
                held.extend(replies or [])
                return []
            if (job == 9 and len(msg) >= 20 and msg[:8] == FILES + [1]
                    and msg[19] == 2 and msg[18] == 2 and not held):
                held.extend(r for r in replies or [] if r[:8] == FILES + [3])
                return [r for r in replies or [] if r[:8] != FILES + [3]]
            return replies

        c.card.answer = delay
        c.rhythm_tap(3)
        for _ in range(25):
            c.pump(80)
            if held:
                break
        self.assertTrue(held, c.hub_log_text(30))
        self.assertTrue(c.card.session)
        self.assertEqual(c.fm1_value("direct_job"), job)
        c.fm1_tap("HOME"); c.pump(20)
        self.assertEqual(c.fm1_value("cb_page"), 0)
        self.assertEqual(c.fm1_value("direct_job"), job)
        return answer, held

    def test_short_rhythm_pulse_retires_automatic_read(self):
        for job in (7, 9):
            with self.subTest(job=job):
                c = self.rig()
                answer, held = self.hold_automatic_read(c, job)
                c.card.answer = answer
                start = len(c.hub_log)
                before = dict(c.card.samples)
                c._hub_in([0xfa])
                c._hub_in([0xfc])
                for packet in held:
                    c._hub_in(packet)
                c.pump(100)
                self.assertFalse(c.card.session)
                self.assertEqual(c.fm1_value("direct_job"), 0)
                self.assertEqual(c.fm1_value("bp_ready"), 0)
                self.assertEqual(self.outbound(c, start).count(FILES + [65, 247]), 1)
                c.pump(1800)
                self.assertEqual(len(self.opens(c, start)), 2 if job == 7 else 1)
                self.assertEqual(c.card.reads.count((5, 7, 2)), 1 if job == 7 else 2)
                self.assertEqual(c.card.writes, [])
                self.assertEqual(c.card.samples, before)
                self.assertFalse(any(m in ([0xfa], [0xfb], [0xfc], [0xf8])
                                     for m in self.outbound(c, start)))
                c.close()

    def test_local_play_closes_automatic_reads_before_start(self):
        for job in (7, 9):
            with self.subTest(job=job):
                c = self.rig()
                answer, held = self.hold_automatic_read(c, job)
                start = len(c.hub_log)
                c.fm1_tap("PLAY"); c.pump(100)
                wire = self.outbound(c, start)
                self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
                self.assertFalse(c.card.session)
                self.assertLess(wire.index(FILES + [65, 247]), wire.index([0xfa]), wire)
                self.assertNotIn([0xf8], wire[:wire.index([0xfa])])
                for packet in held:
                    c._hub_in(packet)
                c.pump(300)
                self.assertEqual(c.fm1_value("bp_ready"), 0)
                self.assertEqual(self.opens(c, start), [])
                c.card.answer = answer
                c.fm1_tap("PLAY"); c.pump(1800)
                self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
                self.assertEqual(c.card.reads.count((5, 7, 2)), 1 if job == 7 else 2)
                self.assertEqual(c.card.writes, [])
                c.close()

    def test_local_play_refuses_if_automatic_read_cannot_close(self):
        for job in (7, 9):
            with self.subTest(job=job):
                c = self.rig()
                answer, held = self.hold_automatic_read(c, job)
                c.fm1_cmd("usbh room 1", lambda t: t.startswith(("ok", "fail")))
                start = len(c.hub_log)
                c.fm1_tap("PLAY"); c.pump(100)
                self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
                self.assertEqual(c.fm1_value("direct_job"), 0)
                self.assertTrue(c.card.session)
                self.assertNotIn([0xfa], self.outbound(c, start))
                for packet in held:
                    c._hub_in(packet)
                c.pump(100)
                self.assertEqual(c.fm1_value("bp_ready"), 0)
                c.card.answer = answer
                c.fm1_cmd("usbh room -1", lambda t: t.startswith(("ok", "fail")))
                c.pump(1800)
                self.assertIn(FILES + [65, 247], self.outbound(c, start))
                self.assertNotIn([0xfa], self.outbound(c, start))
                # Deferred auto-recall waits for confirmed Stop, not silence.
                c.fm1_tap("PLAY"); c.pump(100)
                self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
                c.fm1_tap("PLAY"); c.pump(1800)
                self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
                self.assertEqual(c.card.reads.count((5, 7, 2)), 1 if job == 7 else 2)
                self.assertEqual(c.card.writes, [])
                c.close()

    def test_start_mid_knob_file_discards_partial_rows_then_recalls_latest(self):
        c = self.rig()
        answer = c.card.answer
        footer = []
        def delay(msg):
            replies = answer(msg)
            if len(msg) >= 20 and msg[:8] == FILES + [1] and msg[19] == 2 and msg[18] == 2:
                footer.extend(r for r in replies or [] if r[:8] == FILES + [3])
                return [r for r in replies or [] if r[:8] != FILES + [3]]
            return replies
        c.card.answer = delay
        c.rhythm_tap(3)
        for _ in range(25):
            c.pump(80)
            if footer:
                break
        self.assertTrue(footer, c.hub_log_text(30))
        c.to_bridge("rhythm", [0xfa]); self.clocks(c, 8)
        self.assertFalse(c.card.session)
        self.assertEqual(c.fm1_value("bp_ready"), 0)
        for packet in footer:
            c._hub_in(packet)
        self.clocks(c, 5)
        self.assertEqual(c.fm1_value("bp_ready"), 0)
        c.card.answer = answer
        c.to_bridge("rhythm", [0xcf, 6]); self.clocks(c, 8)
        self.assertNotIn((5, 7, 3), c.card.reads)
        # Stop must release the deferred recall for the latest project, no manual reload.
        c.to_bridge("rhythm", [0xfc]); self.clocks(c, 55)
        self.assertEqual(c.fm1_value("bp_ready"), 2)
        c.fm1_turn("PRESET", 1); c.pump(1000)
        self.assertIn((5, 7, 3), c.card.reads)
        self.cutoff(c, 91)
        self.assertEqual(c.card.writes, [])

    def test_clock_after_directory_defers_pending_knobs_even_on_preset_turn(self):
        c = self.rig()
        answer = c.card.answer
        injected = []
        def clock_after_names(msg):
            replies = answer(msg)
            if msg[:8] == FILES + [11] and not injected:
                injected.append(True)
                return [*(replies or []), [0xf8]]
            return replies
        c.card.answer = clock_after_names
        start = len(c.hub_log)
        c.rhythm_tap(3); c.pump(220); self.clocks(c, 20)
        self.assertTrue(injected)
        self.assertEqual(len(self.opens(c, start)), 1)
        self.assertEqual(c.card.reads, [])
        self.assertEqual(c.fm1_value("bp_ready"), 0)
        c.fm1_turn("PRESET", 1); self.clocks(c, 20)
        self.assertEqual(c.fm1_value("bp_ready"), 0)
        self.assertEqual(c.card.reads, [])
        c.to_bridge("rhythm", [0xfc]); self.clocks(c, 55)
        self.assertIn((5, 7, 2), c.card.reads)
        self.assertEqual(len(self.opens(c, start)), 2)  # one list and the pending read, no relist
        c.fm1_turn("PRESET", 1); c.pump(1000)
        self.cutoff(c, 38)

    def test_deselect_while_deferred_does_not_open_after_stop(self):
        c = self.rig()
        self.clocks(c, 1); start = len(c.hub_log)
        c.rhythm_tap(3); self.clocks(c, 8)
        c.rhythm_tap(3); self.clocks(c, 8)
        c.to_bridge("rhythm", [0xfc]); self.clocks(c, 55)
        self.assertEqual(self.opens(c, start), [])
        self.assertEqual(c.fm1_value("bp_ready"), 0)

    def test_cached_preset_changes_remain_live(self):
        c = self.rig(); self.choose(c); c.pump(3000)
        self.assertEqual(c.fm1_value("bp_ready"), 2)
        c.to_bridge("rhythm", [0xfa]); self.clocks(c, 3)
        start = len(c.hub_log)
        c.fm1_turn("PRESET", 1); self.clocks(c, 20)
        self.assertEqual(self.opens(c, start), [])
        self.assertEqual(c.fm1_value("bp_ready"), 2)
        self.assertTrue(any(len(m) == 3 and m[0] & 0xf0 == 0xb0 and m[1:] == [8, 80]
                            for m in self.outbound(c, start)), c.hub_log_text(40))


if __name__ == "__main__":
    unittest.main()
