"""Test hub layout restore boundaries independently of the USB link (#725)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from test_kit_layout_chain import PATTERN_SETTINGS, THREE_THREE_TWO  # noqa: E402
from test_kit_modes_chain import SAMPLE  # noqa: E402
from test_mixer_chain import CARD  # noqa: E402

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

    def test_play_after_idle_status_before_update_defers_all_writes(self):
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


if __name__ == "__main__":
    unittest.main()
