"""The #542 Go CR rehearsal script (tools/emulation_dashboard/go_cr_renode.py),
run here against the Rhythm stand-in dressed as the Renode guest. The real run
needs the owner's staged 7474 guest (tests/bench/test_go_cr_renode.py); this
checks the script itself: the picker, Play, the bridge's own uploader under
Node, and the evidence it records."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools/emulation_dashboard"))
from chain import node_ok  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None


class StandinGuest:
    """The LiveRhythmBridge calls the script makes, answered by tools/rhythm_standin.py:
    one module frame and, while playing, one clock pulse per 20 ms tick."""

    def __init__(self):
        from rhythm_standin import RhythmStandin
        self.rhythm = RhythmStandin()
        self.rhythm.running = False             # the host boots with no module in front
        self.playing, self.pos = False, 0
        self.enum_info = {"vid": "1235", "pid": "0138", "stand_in": True}

    def _packets(self, msgs):
        from live_usb_bridge import encode_midi_bytes_to_usb_packets
        return [p for m in msgs for p in encode_midi_bytes_to_usb_packets(m)]

    def tick(self, ms=20, step_ms=5):
        out = []
        for _ in range(max(1, ms // 20)):
            out += self.rhythm.frame()
            if self.playing:
                self.pos = (self.pos + 1) % 96
                out += self.rhythm.clock(2, self.pos) + [[0xF8]]
        return self._packets(out)

    picker = True                               # False: answer 06 as the 7474 guest did (picker closed)

    def send_usb_midi(self, packets, tick_ms=50, step_ms=5):
        from go_cr_renode import SDK, packets_to_messages
        out = []
        for msg in packets_to_messages(packets):
            if not self.picker and msg[:7] == SDK + [0x06]:
                out.append(SDK + [0x06, 0, 0, 0, 0, 0, 0, 0, 0xF7])
                continue
            out += self.rhythm.receive(msg)
        return self._packets(out) + self.tick(tick_ms)

    def press_play(self, _guest):
        self.playing, self.pos = True, 0
        return self._packets(self.rhythm.clock(1) + self.rhythm.clock(2, 0) + [[0xFA]]) + self.tick(460)


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class GoCrRenodeScript(unittest.TestCase):
    def test_the_rehearsal_records_each_answer(self):
        from go_cr_renode import rehearse
        guest = StandinGuest()
        ev = rehearse(guest, guest.press_play, bad_crc=True)
        self.assertEqual(ev["result"], "done", ev)
        self.assertEqual(ev["picker"]["pad"], 1, "Buddy Grid opened from the card with 06 01 1")
        self.assertTrue(ev["transport"]["start_sent"])
        self.assertEqual(ev["transport"]["grid_before"]["running"], 1)
        go = ev["go_cr"]
        self.assertEqual(go["outcome"], {"done": True})
        self.assertTrue(go["accepted_while_running"])
        self.assertEqual(go["sdk_commands_sent"], [0x04, 0x05, 0x7D, 0x7F])
        self.assertTrue(go["loader_crc_ok"])
        self.assertTrue(go["view_applied"], go["grid_after"])
        self.assertEqual(go["grid_after"]["running"], 1)
        for key in ("to_ack", "to_first_module_word", "to_status_running"):
            self.assertIsNotNone(go["out_of_front_ms"][key], key)
        self.assertFalse(go["start_resent"], "the stand-in sends Start only once")
        self.assertGreater(go["clock_across_restart"]["clocks"], 20)
        self.assertEqual(guest.rhythm.restarts, 1, "only the good image restarted the module")
        self.assertEqual(ev["bad_crc"]["ack"]["mod_check"], 0, "the stand-in's loader refuses a wrong checksum")
        self.assertEqual(ev["bad_crc"]["reopened_pad"], 1)
        self.assertEqual(guest.rhythm.pattern_writes, [])

    def test_without_the_picker_it_uploads_the_module(self):
        """The 7474 guest answered every 06 with the picker closed (#542, first run)."""
        from go_cr_renode import rehearse
        guest = StandinGuest()
        guest.picker = False
        guest.rhythm.cpu.mem_write(0x100, bytes(0x3F00))   # no module in memory, as on the guest
        ev = rehearse(guest, guest.press_play)
        self.assertIsNone(ev["picker"]["pad"])
        self.assertEqual(ev["upload"]["ack"]["mod_check"], 1, ev["upload"])
        self.assertEqual(ev["upload"]["grid"]["tag"], "0x3153514a")
        self.assertEqual(ev["result"], "done")
        self.assertEqual(ev["go_cr"]["outcome"], {"done": True})
        self.assertTrue(ev["go_cr"]["view_applied"])


if __name__ == "__main__":
    unittest.main()
