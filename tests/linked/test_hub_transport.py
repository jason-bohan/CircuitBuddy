"""FM-1 Play on the test hub, no bridge (#729): the FM-1 leads the Rhythm's clock.

On the real 7474 guest a lone Start doesn't run the Rhythm; Start plus external clocks does, and
Stop stops it (issue #729). So on the hub FM-1 Play sends Start and a clock, feeds the same
clock to its own users, and Play again sends Stop (firmware/hub-transport.h)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubTransport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def setUp(self):
        self.c = Chain(self.host, {}, card=None, hub=True)
        self.addCleanup(self.c.close)
        self.c.pump(1500)

    def sent(self, since, byte):
        return [ms for ms, way, m in self.c.hub_log if way == "F->R" and ms >= since and m == [byte]]

    def test_play_leads_the_clock_and_play_again_stops_it(self):
        c = self.c
        t0 = c.fm1_ms
        before = c.fm1_value("clocks_out")   # the host counts clocks out instead of logging them
        c.fm1_tap("PLAY")
        c.pump(1000)
        self.assertEqual(len(self.sent(t0, 0xFA)), 1, c.hub_log_text())
        clocks = c.fm1_value("clocks_out") - before
        self.assertGreaterEqual(clocks, 44, "120 BPM: 48 clocks a second")
        self.assertLessEqual(clocks, 52)
        self.assertEqual(c.fm1_value("bass_clock_pulses"), clocks, "the FM-1's own users get the same clock")
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
        self.assertEqual(c.fm1_value("led_playing"), 1, "the FM-1's own PLAY lamp follows its clock")
        self.assertFalse(any(way == "F->R" and m[:2] == [0xAF, 0x75] for _, way, m in c.hub_log),
                         "no bridge gesture on the hub")
        t1 = c.fm1_ms
        c.fm1_tap("PLAY")
        c.pump(500)
        self.assertEqual(len(self.sent(t1, 0xFC)), 1)
        stopped = c.fm1_value("clocks_out")
        c.pump(300)
        self.assertEqual(c.fm1_value("clocks_out"), stopped, "the clock stopped")
        self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
        self.assertEqual(c.fm1_value("led_playing"), 0, "stopped even with no Stop back from the Rhythm")

    def test_echoes_are_dropped_and_the_rhythms_stop_ends_the_lead(self):
        c = self.c
        c.fm1_tap("PLAY")
        c.pump(200)
        steps = c.fm1_value("bass_clock_pulses")
        for _ in range(24):                 # a Rhythm echoing the clock back
            c.to_bridge("rhythm", [0xF8])
        c.pump(10)
        self.assertLessEqual(c.fm1_value("bass_clock_pulses") - steps, 2, "echoed clocks don't advance anything")
        c.to_bridge("rhythm", [0xFC])       # Stop pressed on the Rhythm
        c.pump(50)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
        stopped = c.fm1_value("clocks_out")
        c.pump(300)
        self.assertEqual(c.fm1_value("clocks_out"), stopped)

    def test_unknown_clock_silence_then_known_idle_clock_and_local_stop(self):
        c = self.c
        c.to_bridge("rhythm", [0xf8]); c.pump(2300)
        start = c.fm1_ms
        c.fm1_tap("PLAY"); c.pump(100)
        self.assertEqual(self.sent(start, 250), [])
        self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
        c.to_bridge("rhythm", [0xfc]); c.pump(20)
        c.to_bridge("rhythm", [0xf8]); c.pump(20)
        start = c.fm1_ms
        c.fm1_tap("PLAY"); c.pump(100)
        self.assertEqual(len(self.sent(start, 250)), 1)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
        # Rhythm echoes our Start/clock, but not our Stop.
        c.to_bridge("rhythm", [0xfa]); c.to_bridge("rhythm", [0xf8]); c.pump(20)
        c.fm1_tap("PLAY"); c.pump(100)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
        c.to_bridge("rhythm", [0xf8]); c.pump(20)
        start = c.fm1_ms
        c.fm1_tap("PLAY"); c.pump(100)
        self.assertEqual(len(self.sent(start, 250)), 1)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
        c.fm1_tap("PLAY"); c.pump(100)

    def test_confirmed_stop_does_not_override_real_start_or_kit_playing(self):
        c = self.c
        for msg in ([0xfa], [0xfb], [0xaf, 112, 8]):
            with self.subTest(msg=msg):
                c.to_bridge("rhythm", [0xfc]); c.pump(20)
                c.to_bridge("rhythm", msg); c.pump(20)
                start = c.fm1_ms
                c.fm1_tap("PLAY"); c.pump(100)
                self.assertEqual(self.sent(start, 250), [])
                self.assertEqual(c.fm1_value("hub_transport_lead"), 0)

    def test_play_while_the_rhythm_runs_its_own_clock_sends_nothing(self):
        c = self.c
        c.rhythm_start()
        c.pump(300)
        t0, clocks = c.fm1_ms, c.fm1_value("clocks_out")
        c.fm1_tap("PLAY")
        c.pump(300)
        self.assertEqual([m for ms, way, m in c.hub_log if way == "F->R" and ms >= t0 and m[0] >= 0xF8], [])
        self.assertEqual(c.fm1_value("clocks_out"), clocks)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
        c.rhythm_stop()


if __name__ == "__main__":
    unittest.main()
