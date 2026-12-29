"""Exercise the diagnostic queue during fast Buddy Play lane selection."""
import unittest

from test_direct_rhythm import HOST, PREFIX, frame
from test_dock_diagnostics import BLE_SETUP, REQ, SETTINGS, events, frames, run
from test_native_blunt import announcement


class DockBurst(unittest.TestCase):
    def test_three_tracks_during_preset_lookup(self):
        # Replay the real Blunt masks for tracks 4, 4+5, then 4+5+6.
        first, second, third = [announcement(lanes)[0] for lanes in ((4,), (4, 5), (4, 5, 6))]
        # The USB hub replies on the next 10 ms tick. The script helpers
        # normally insert 20 ms after each response, so supply these waits here.
        ack = frame(PREFIX + [4])[:-1]
        count = frame(PREFIX + [11, 5, 1, 1, 0])[:-1]
        entry = frame(PREFIX + [12, 5, 1, 80, *b"80_Blunt.wav"])[:-1]
        actions = [
            *BLE_SETUP, *REQ, "wait 100", *HOST, "usbh midi CF 05 00", "wait 160",
            first, "wait 10", *SETTINGS[:-1], "wait 10", *ack, "wait 10",
            *count, *entry, second, "wait 10", *SETTINGS,
            third, "wait 10", *SETTINGS,
            "wait 1500",
        ]
        log, _ = run(actions)
        batches = frames(log)
        self.assertTrue(batches)
        self.assertEqual(max(p[4] + 128 * p[5] for p in batches), 0)
        trace = events(log)
        self.assertEqual([(b, c) for _, k, a, b, c in trace if k == 1 and a == 0xab],
                         [(126, 84), (124, 24), (124, 56)])
        self.assertEqual([a for _, k, a, _, flag in trace if k == 10 and not flag], [64, 11, 65])
        self.assertTrue(any(k == 5 and a == 56 and c & 3 == 2 for _, k, a, _, c in trace))
