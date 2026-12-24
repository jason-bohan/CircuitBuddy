"""Actual Buddy Grid / FM-1 SDK job retirement at a project edge, no bridge (#923)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import CARD

try:
    import unicorn
except ImportError:
    unicorn = None

SDK = [240, 0, 32, 41, 0, 96]


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubSdkProjectEdge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.host = build_serve_host(cls.folder.name, hub=True)
        cls.addClassCleanup(cls.folder.cleanup)

    def rig(self, kind):
        c = Chain(self.host, {}, card=CARD, hub=True, track8_module="samples")
        self.addCleanup(c.close)
        c.pump(1500)
        c._hub_in([0xCF, 5])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap({"wts": 1, "go": 2, "kit": 0}[kind])
        c.pump(500)
        if kind == "wts":
            c.fm1_tap("REC")
            c.pump(100)
            c._hub_in([0xFA])
            c._hub_in([0xF8])
            c.pump(100)
            c.fm1_key(0, 96)
            c.pump(100)
            c.fm1_key(0, 0)
            c.pump(30)
            self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        elif kind == "go":
            c.fm1_turn("SELECT", 2)
            c.pump(100)
            c.fm1_tap("SEL")
            c.pump(100)
            c.rhythm_tap(9)
            c.pump(100)
            c.rhythm_pad(24)
            c.pump(60)
            c.rhythm_pad(24, 0)
            c.pump(100)
            c.fm1_turn("K1", 1)
            c.pump(100)
            self.assertEqual(c.fm1_value("cb_detail_step"), 0)
        return c

    @staticmethod
    def trigger(c, kind):
        if kind == "wts":
            c._hub_in([0xFC])
        else:
            c.fm1_tap("SEL" if kind == "go" else "REC")
        c.pump(350)

    def held_status(self, c, kind):
        original = c.rhythm.receive
        held = []

        def pause(msg):
            replies = original(msg)
            if not held and msg[:7] == SDK + [0x7D] and msg[10:12] == [7, 64]:
                held.extend(replies or [])
                return []
            return replies

        c.rhythm.receive = pause
        self.trigger(c, kind)
        self.assertTrue(held, c.hub_log_text(30))
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertEqual(c.rhythm.pattern_writes, [])
        return original, held

    @staticmethod
    def mutations(c, since):
        return [m for m in c.to_rhythm[since:] if m[:6] == SDK and m[6] in (4, 5, 6)]

    def test_queued_request_retires_explicit_wts_go_cr_kit_rec_preflights(self):
        for kind in ("wts", "go", "kit"):
            with self.subTest(kind=kind):
                c = self.rig(kind)
                original, held = self.held_status(c, kind)
                start = len(c.to_rhythm)
                c._hub_in([0xCF, 70])
                c.rhythm.receive = original
                for msg in held:
                    c._hub_in(msg)
                c.pump(1800)
                self.assertEqual(self.mutations(c, start), [])
                self.assertEqual(c.rhythm.restarts, 0)
                self.assertEqual(c.rhythm.pattern_writes, [])
                self.assertEqual(c.card.writes, [])
                if kind == "kit":
                    c.fm1_tap("REC")
                    c.pump(600)
                    self.assertEqual(self.mutations(c, start), [], "no new kit mutation while the project is parked")
                c.close()

    def test_confirmed_pack_reply_retires_old_kit_rec_preflight(self):
        c = self.rig("kit")
        original, held = self.held_status(c, "kit")
        start = len(c.to_rhythm)
        c.rhythm.pack = c.card.pack = 8
        packet, = original([0xF0, 0, 0x20, 0x29, 1, 0x63, 0x49, 0xF7])
        c._hub_in(packet)
        c.rhythm.receive = original
        for msg in held:
            c._hub_in(msg)
        c.pump(1800)
        self.assertEqual(self.mutations(c, start), [])
        self.assertEqual(c.rhythm.restarts, 0)

    def test_applied_pc_does_not_turn_retired_read_into_recovery(self):
        c = self.rig("kit")
        original, held = self.held_status(c, "kit")
        start = len(c.to_rhythm)
        c._hub_in([0xCF, 70])
        c._hub_in([0xCF, 5])  # applied notice before the old answer
        c.pump(100)
        c.fm1_tap("REC")  # cannot start a new same-address read while old reply is draining
        c.pump(50)
        self.assertFalse(any(m[:7] == SDK + [0x7D] for m in c.to_rhythm[start:]))
        c.rhythm.receive = original
        for msg in held:
            c._hub_in(msg)
        c.pump(1700)
        self.assertEqual(self.mutations(c, start), [])
        self.assertEqual(c.rhythm.restarts, 0)
        # After the drain a fresh deliberate REC may use the current project.
        start = len(c.to_rhythm)
        c.rhythm_tap(8)
        c.rhythm_tap(0)
        c.pump(400)
        c.fm1_tap("REC")
        c.pump(1500)
        self.assertIn(5, [m[6] for m in self.mutations(c, start)])
        self.assertEqual(c.rhythm.restarts, 1)
        self.assertEqual(c.card.writes, [])

    def test_mid_wts_image_write_offers_picker_without_commit(self):
        c = self.rig("wts")
        original = c.rhythm.receive
        fired = []

        def race(msg):
            replies = original(msg)
            if not fired and msg[:7] == SDK + [4]:
                fired.append(len(c.to_rhythm))
                return list(replies or []) + [[0xCF, 70]]
            return replies

        c.rhythm.receive = race
        c._hub_in([0xFC])
        # The host may queue multiple SDK writes per 10ms pump. Single-cycle
        # delivery places the project notice between real firmware polls.
        for _ in range(500):
            c.fm1_run(1)
            if fired:
                break
        self.assertTrue(fired)
        c.fm1_run(1)  # direct_poll_link may already have queued one write before dispatch
        observed = len(c.to_rhythm)
        c.pump(2500)
        self.assertEqual([m[6] for m in self.mutations(c, observed)], [6])
        self.assertNotIn(5, [m[6] for m in self.mutations(c, fired[0])])
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertTrue(c.rhythm.picker)
        self.assertFalse(c.rhythm.running)
        # Simulated owner selects the pinned Buddy Grid module. The FM-1
        # must not guess the card's picker slot from phase/mode.
        c.rhythm.receive(SDK + [6, 1, 1, 247])
        self.assertTrue(c.rhythm.running)
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(bytes(c.rhythm.cpu.mem_read(0x400, len(c.rhythm.image))), c.rhythm.image)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.card.writes, [])

    def test_dirty_readback_drains_and_recovers_without_old_restart(self):
        c = self.rig("kit")
        original = c.rhythm.receive
        held = []
        wrote = []

        def pause(msg):
            replies = original(msg)
            if msg[:7] == SDK + [4]:
                wrote.append(msg)
            if wrote and not held and msg[:7] == SDK + [0x7D] and msg[10:12] == [8, 32]:
                held.extend(replies or [])
                return []
            return replies

        c.rhythm.receive = pause
        self.trigger(c, "kit")
        self.assertTrue(held, c.hub_log_text())
        self.assertEqual(c.rhythm.restarts, 0)
        since = len(c.to_rhythm)
        c._hub_in([0xCF, 70])
        c.pump(100)
        self.assertEqual(self.mutations(c, since), [], "drain the pending read before recovery")
        c.rhythm.receive = original
        for msg in held:
            c._hub_in(msg)
        c.pump(1600)
        self.assertEqual([m[6] for m in self.mutations(c, since)], [6])
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertTrue(c.rhythm.picker)
        self.assertFalse(c.rhythm.running)
        # Simulated owner selects the pinned Buddy Grid module. The FM-1
        # must not guess the card's picker slot from phase/mode.
        c.rhythm.receive(SDK + [6, 1, 1, 247])
        self.assertTrue(c.rhythm.running)
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(bytes(c.rhythm.cpu.mem_read(0x400, len(c.rhythm.image))), c.rhythm.image)
        self.assertEqual(c.card.writes, [])

    def test_recovery_does_not_load_when_picker_not_confirmed(self):
        c = self.rig("wts")
        original = c.rhythm.receive
        fired = []
        new_module = []

        def race(msg):
            if msg[:8] == SDK + [6, 0]:
                # A new module has already loaded before the recovery attempt.
                c.rhythm.cpu.mem_write(0x400, c.rhythm.image)
                c.rhythm.start()
                new_module.append(True)
            replies = original(msg)
            if not fired and msg[:7] == SDK + [4]:
                fired.append(len(c.to_rhythm))
                return list(replies or []) + [[0xCF, 70]]
            return replies

        c.rhythm.receive = race
        c._hub_in([0xFC])
        for _ in range(500):
            c.fm1_run(1)
            if fired:
                break
        self.assertTrue(fired)
        c.fm1_run(1)
        observed = len(c.to_rhythm)
        c.pump(2500)
        self.assertTrue(new_module)
        self.assertEqual(self.mutations(c, observed), [SDK + [6, 0, 247]])
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertTrue(c.rhythm.running)

    def test_retired_restart_ack_cannot_start_transport(self):
        c = self.rig("kit")
        original = c.rhythm.receive
        held = []

        def pause(msg):
            replies = original(msg)
            if not held and msg[:7] == SDK + [5]:
                held.extend(replies or [])
                return []
            return replies

        c.rhythm.receive = pause
        c.fm1_buttons("REC", "PLAY")
        c.pump(100)
        c.fm1_buttons()
        c.pump(800)
        self.assertTrue(held, c.hub_log_text(35))
        self.assertEqual(c.rhythm.restarts, 1)
        start = len(c.to_rhythm)
        c._hub_in([0xCF, 70])
        c.rhythm.receive = original
        for msg in held:
            c._hub_in(msg)
        c.pump(1000)
        self.assertNotIn([0xFA], c.to_rhythm[start:])
        self.assertEqual(self.mutations(c, start), [])
        self.assertEqual(c.rhythm.restarts, 1)
        self.assertEqual(c.card.writes, [])


if __name__ == "__main__":
    unittest.main()
