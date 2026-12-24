"""Test hub layout restore boundaries independently of the USB link (#725)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, grid_kit_beacons
from test_kit_layout_chain import PATTERN_SETTINGS, THREE_THREE_TWO
from test_kit_modes_chain import SAMPLE
from test_mixer_chain import CARD

try:
    import unicorn
except ImportError:
    unicorn = None

SDK = [240, 0, 32, 41, 0, 96]


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubLayoutLifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def kit(self, c):
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(0)
        c.pump(300)

    def assert_guest_shape(self, c):
        # Pad 12 is only a kit pad on the saved 3-3-2 shape. The shipped guest
        # itself emits AF 116, track 1: this cannot pass on a stale FM-1 LCD.
        before = len(c.hub_log)
        c.rhythm_pad(THREE_THREE_TWO[0])
        c.pump(100)
        c.rhythm_pad(THREE_THREE_TWO[0], 0)
        c.pump(150)
        self.assertIn([0xaf, 116, 1],
                      [m for _, direction, m in c.hub_log[before:] if direction == "R->F"],
                      "guest did not route saved pad 12 to kit track 1")

    def saved(self, hub_project=True):
        c = Chain(self.host, {}, card=CARD, hub=True, hub_project=hub_project)
        self.addCleanup(c.close)
        c.pump(1500)
        self.kit(c)
        c.rhythm_tap(PATTERN_SETTINGS)
        c.rhythm_tap(1)
        c.rhythm_tap(PATTERN_SETTINGS)
        c.pump(300)
        self.kit(c)
        self.assert_guest_shape(c)
        return c

    def usb_off(self, c):
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.fm1_run(300)

    def usb_on(self, c):
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.pump(1500)

    def reload_card_module(self, c):
        # Load the exact pinned card image without changing the USB epoch.
        c.rhythm.cpu.mem_write(0x400, bytes(c.rhythm.image))
        c.rhythm.start()

    def sdk_mutations(self, c, since):
        return [m for _, direction, m in c.hub_log[since:]
                if direction == "F->R" and m[:6] == SDK and len(m) > 6 and m[6] in (4, 5, 6)]

    def test_cable_only_reconnect_does_not_restart_correct_layout(self):
        c = self.saved()
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(1)  # leave Kit before the cable disconnect
        c.pump(300)
        start = len(c.hub_log)
        self.usb_off(c)
        self.usb_on(c)
        self.kit(c)
        c.pump(3000)
        self.assertIn([0xaf, 112, 16],
                      [m for _, direction, m in c.hub_log[start:] if direction == "R->F"],
                      "re-entered idle Kit on the same module after reconnect")
        self.assert_guest_shape(c)
        self.assertEqual(self.sdk_mutations(c, start), [], "correct live layout must not be rewritten")
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertEqual(c.card.writes, [])

    def test_same_link_module_reload_restores_actual_guest_pads(self):
        c = self.saved()
        self.reload_card_module(c)
        self.kit(c)
        c.pump(3000)
        self.assert_guest_shape(c)
        self.assertEqual(c.card.writes, [])

    def test_same_link_module_reload_with_no_project_named(self):
        # The same case before the Rhythm names its project: the RAM layout restores, as before #520.
        c = self.saved(hub_project=False)
        self.reload_card_module(c)
        self.kit(c)
        c.pump(3000)
        self.assert_guest_shape(c)
        self.assertEqual(c.card.writes, [])

    def pending_restore(self):
        c = self.saved()
        # The replug is not evidence of A. Persist the layout and explicitly
        # select A so the pending restore is genuinely authorized by its file.
        c.card.accept_writes = True
        c.pump(2500)
        c.fm1_tap("SAVE")
        c.pump(4000)
        self.assertEqual(len(c.card.written), 1)
        baseline = list(c.card.writes)
        self.usb_off(c)
        self.reload_card_module(c)
        self.usb_on(c)
        c.to_bridge("rhythm", [0xcf, 5])
        c.pump(100)
        return c, baseline

    def test_play_after_idle_status_before_update_defers_all_writes(self):
        c, baseline = self.pending_restore()
        receive = c.rhythm.receive
        fired = False

        def play_during_read(msg):
            nonlocal fired
            replies = receive(msg)
            if not fired and msg[:7] == SDK + [0x7d] and msg[10:12] == [0x08, 0x40]:
                # Last 32 bytes of the old table (0x440). Status was idle, all
                # reads started, but no update was authorized after this Start.
                fired = True
                c.playing = True
                c.pos = 0
                return [[0xfa], *c.rhythm.clock(1), *c.rhythm.clock(2, 0), *replies]
            return replies

        c.rhythm.receive = play_during_read
        start = len(c.hub_log)
        self.kit(c)
        c.pump(3000)
        self.assertTrue(fired, "Start was injected during the old-table read")
        self.assertEqual(self.sdk_mutations(c, start), [], "no module write/restart while playing")
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertEqual(c.card.writes, baseline)

    def hold_table_reply(self, c, address=(8,64)):
        original = c.rhythm.receive
        held = []

        def pause(msg):
            replies = original(msg)
            if not held and msg[:7] == SDK + [0x7d] and tuple(msg[10:12]) == address:
                held.extend(replies)
                return []
            return replies

        c.rhythm.receive = pause
        self.kit(c); c.pump(1000)
        self.assertTrue(held, c.hub_log_text(30))
        c.rhythm.receive = original
        return original, held

    @staticmethod
    def actual_kit_edge(c, ending):
        r = c.rhythm
        # Forward only actual AF 112 words from the module, with no native
        # realtime packets. Keep other navigation indications out of this test.
        if ending == "return":
            output = r.tap(1) + r.frame() + r.tap(0) + r.frame()
            expected = [[0xaf, 112, 0], [0xaf, 112, 16]]
        else:
            output = r.clock(1) + r.clock(2, 0) + r.frame()
            expected = [[0xaf, 112, 24]]
            if ending == "idle":
                output += r.clock(3) + r.frame()
                expected.append([0xaf, 112, 16])
        flags = [m for m in output if m[:2] == [0xaf, 112]]
        assert flags == expected, flags
        return flags

    def assert_fresh_restore(self, c, start, baseline):
        wire = [m for _, direction, m in c.hub_log[start:] if direction == "F->R"]
        status = SDK + [0x7d, 0, 0, 0, 7, 64, 247]
        mutations = self.sdk_mutations(c, start)
        self.assertTrue(mutations, c.hub_log_text(30))
        self.assertIn(status, wire)
        self.assertLess(wire.index(status), wire.index(mutations[0]), wire[:30])
        self.assertEqual(c.rhythm.restarts, 1)
        self.assertEqual(len([m for m in mutations if m[6] == 5]), 1)
        self.assert_guest_shape(c)
        self.assertEqual(c.card.writes, baseline)

    def test_actual_kit_playing_edge_rechecks_status_before_layout_write(self):
        for ending in ("running", "idle", "return"):
            with self.subTest(ending=ending):
                c, baseline = self.pending_restore()
                _, held = self.hold_table_reply(c)
                flags = self.actual_kit_edge(c, ending)
                start = len(c.hub_log)
                for packet in flags + held:
                    c._hub_in(packet)
                c.pump(100)
                if ending == "running":
                    self.assertEqual(self.sdk_mutations(c, start), [])
                    self.assertEqual(c.rhythm.restarts, 0)
                    output = c.rhythm.clock(3) + c.rhythm.frame()
                    idle = [m for m in output if m[:2] == [0xaf, 112]]
                    self.assertEqual(idle, [[0xaf, 112, 16]])
                    for msg in idle:c._hub_in(msg)
                c.pump(3000)
                self.assert_fresh_restore(c, start, baseline)
                c.close()

    def test_late_old_table_reply_cannot_abort_new_status_request(self):
        c, baseline = self.pending_restore()
        original, old = self.hold_table_reply(c)
        fresh = []

        def pause_status(msg):
            replies = original(msg)
            if not fresh and msg[:7] == SDK + [0x7d] and msg[10:12] == [7, 64]:
                fresh.extend(replies)
                return []
            return replies

        c.rhythm.receive = pause_status
        start=len(c.hub_log)
        c._hub_in([0xfa]); c._hub_in([0xfc]); c._hub_in([0xaf,112,16])
        # The retired table request can time out. Hold the next genuine
        # status reply even if an arbitrarily late old address turns up.
        for _ in range(100):
            c.pump(20)
            if fresh:break
        self.assertTrue(fresh,c.hub_log_text(30))
        self.assertEqual(self.sdk_mutations(c,start),[])
        c.rhythm.receive=original
        for packet in old:c._hub_in(packet)
        c.pump(50)
        self.assertEqual(self.sdk_mutations(c,start),[])
        for packet in fresh:c._hub_in(packet)
        c.pump(3000)
        self.assert_fresh_restore(c,start,baseline)

    def test_same_idle_after_play_waits_for_retired_read_to_drain(self):
        self.guard_retired_reply_drain((8,64))

    def test_same_address_status_waits_for_retired_status_reply(self):
        self.guard_retired_reply_drain((7,64))

    def guard_retired_reply_drain(self,address):
        c, baseline = self.pending_restore()
        _, held = self.hold_table_reply(c,address)
        start=len(c.hub_log)
        for msg in self.actual_kit_edge(c,"idle"):c._hub_in(msg)
        c.pump(100)
        self.assertEqual(self.sdk_mutations(c,start),[])
        wire=[m for _,d,m in c.hub_log[start:] if d=="F->R"]
        self.assertNotIn(SDK+[0x7d,0,0,0,7,64,247],wire,
                         "new status must not race the outstanding old read")
        for msg in held:c._hub_in(msg)
        c.pump(3000)
        self.assert_fresh_restore(c,start,baseline)

    def test_playing_edge_rechecks_correct_layout_without_restarting_it(self):
        c=self.saved()
        # The re-announced project must actually contain the saved layout;
        # a RAM-only edit is not evidence of its persisted layout.
        c.card.accept_writes=True;c.pump(2500)
        c.fm1_tap("SAVE");c.pump(4000)
        self.assertEqual(len(c.card.written),1)
        c.rhythm_tap(SAMPLE);c.rhythm_tap(1);c.pump(300)
        self.usb_off(c);self.usb_on(c)
        c.to_bridge("rhythm",[0xcf,5]);c.pump(100)
        baseline=list(c.card.writes)
        _,held=self.hold_table_reply(c,(7,64))
        start=len(c.hub_log)
        for msg in self.actual_kit_edge(c,"idle")+held:c._hub_in(msg)
        c.pump(3000)
        wire=[m for _,d,m in c.hub_log[start:] if d=="F->R"]
        self.assertIn(SDK+[0x7d,0,0,0,7,64,247],wire)
        self.assertEqual(self.sdk_mutations(c,start),[])
        self.assertEqual(c.rhythm.restarts,0)
        self.assert_guest_shape(c)
        self.assertEqual(c.card.writes,baseline)

    def test_playing_edge_preserves_automatic_layout_already_written(self):
        c, baseline = self.pending_restore()
        original=c.rhythm.receive;held=[];wrote=False

        def delay(msg):
            nonlocal wrote
            replies=original(msg)
            if msg[:7]==SDK+[4]:wrote=True
            if wrote and not held and msg[:7]==SDK+[0x7d] and msg[10:12]==[8,32]:
                held.extend(replies)
                return []
            return replies

        c.rhythm.receive=delay
        start=len(c.hub_log)
        self.kit(c);c.pump(1000)
        self.assertTrue(held,c.hub_log_text(30))
        self.assertEqual(len([m for m in self.sdk_mutations(c,start) if m[6]==4]),3)
        c.rhythm.receive=original
        # The first SDK writes have stopped this guest already. Use actual
        # state words from an independent shipped module as a wire fixture.
        for packet in grid_kit_beacons()+held:c._hub_in(packet)
        c.pump(3000)
        self.assertEqual(c.rhythm.restarts,1)
        self.assertEqual(len([m for m in self.sdk_mutations(c,start) if m[6]==4]),3)
        self.assert_guest_shape(c)
        self.assertEqual(c.card.writes,baseline)


if __name__ == "__main__":
    unittest.main()
