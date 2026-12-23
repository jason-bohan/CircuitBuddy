"""Read latency on the compiled FM-1 logical display, not a physical timing measurement."""
import unittest

from test_chord_engine import run
from test_direct_rhythm import (
    LOADED as HOST,
    file_frames,
    file_read,
    kick_wave,
    listing,
    native_project,
    settings,
)
from test_phone_display import DISPLAY_TOGGLE
from test_phone_logical import LOGICAL, ble_bytes


class DirectRhythmTiming(unittest.TestCase):
    def status(self, midi):
        return [part.split(bytes([247]), 1)[0] for part in ble_bytes(midi).split(bytes([240, 125, 70, 83, 21]))[1:]]

    def test_wave_interval_excludes_project_lookup_and_never_marks_abort_complete(self):
        tap = ["usbh midi AF 77 01", "wait 50"]
        ack, header, payload, footer = file_frames(5, 37, kick_wave())
        script = ["wait 100", *DISPLAY_TOGGLE, "wait 1600", *HOST, "ble connect", *tap,
                  *settings(), *listing(3, 4, "Backbeat.ncs"), *file_read(3, 4, native_project()),
                  *listing(5, 37, "Kick.wav"), "expect direct_job 5", *LOGICAL,
                  *ack, *header, *payload, "wait 1100", *footer, "expect direct_job 0",
                  "wait 1100", *LOGICAL, *tap, *settings(), *listing(5, 37, "Kick.wav"),
                  *ack, *header, *payload, "tap HOME", "wait 50", *footer,
                  "expect direct_job 0", "wait 1100", *LOGICAL]
        proc, _, midi = run(script)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        reports = [p for p in self.status(midi) if len(p) == 12]
        self.assertTrue(reports, "standalone read timing must arrive on the actual logical STATUS stream")
        self.assertTrue(any(p[5] == 1 for p in reports), "in-progress read is distinct from a finished read")
        complete = [p for p in reports if p[5] == 2]
        self.assertTrue(complete, "verified WAV footer must record the elapsed interval")
        elapsed = sum(v << (7 * i) for i, v in enumerate(complete[-1][6:10]))
        self.assertGreaterEqual(elapsed, 1100)
        self.assertLess(elapsed, 2500, "directory and project read must not be counted")
        self.assertEqual(complete[-1][10:12], b"\0\0", "host render-miss counter is zero")
        self.assertEqual(reports[-1][5], 3, "late footer after Home must not look successful")
        self.assertEqual(reports[-1][6:], bytes(6), "no stale duration or miss delta after cancellation")

    def test_bad_crc_and_unplug_are_incomplete_not_zero_duration_successes(self):
        tap = ["usbh midi AF 77 01", "wait 50"]
        ack, header, payload, bad_footer = file_frames(5, 37, kick_wave(), bad_crc=True)
        base = ["wait 100", *DISPLAY_TOGGLE, "wait 1600", *HOST, "ble connect", *tap,
                *settings(), *listing(3, 4, "Backbeat.ncs"), *file_read(3, 4, native_project()),
                *listing(5, 37, "Kick.wav"), *LOGICAL, *ack, *header, *payload, "wait 1100"]
        for tail in ([*bad_footer, "expect direct_job 0"],
                     ["usbh unplug", "wait 60", "expect direct_connected 0", *bad_footer]):
            with self.subTest(tail=tail[0]):
                proc, _, midi = run(base + list(tail) + ["wait 1100", *LOGICAL])
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                reports = [p for p in self.status(midi) if len(p) == 12]
                self.assertTrue(any(p[5] == 1 for p in reports))
                self.assertFalse(any(p[5] == 2 for p in reports))
                self.assertEqual(reports[-1][5], 3)
                self.assertEqual(reports[-1][6:], bytes(6))
