"""Queue Track 2 touch and MIDI without advancing the FM-1 native simulator."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "platform/fm1-base/tools/build.py"
PREFIX = [240, 125, 67, 66, 111]
TAG = [1, 2, 3, 4]
CLOCK = "midi 0000f80f"
STOP = "midi 0000fc0f"
# A top-row digital key reaches the simulator key snapshot in one pass.
PRESS, RELEASE = "key 21 114", "key 21 0"


def sx(*body):
    return "sx " + bytes([240, 125, 67, 66, *body, 247]).hex()


def reply(op, *tail):
    return bytes([*PREFIX, op, 1, 1, 4, *TAG, *tail, 247])


TAKE_FRAMES = [reply(9, 1), reply(10, 0, 21, 74, 113),
               reply(10, 1, 21, 74, 0), reply(11, 1, 2, 0)]


class NativeTrackTwoCaptureOrder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # --serve can queue both sources before app_input_only. Enable that
        # simulator-only interface in an isolated build, not in shipping config.
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        app = Path(folder.name) / "firmware"
        shutil.copytree(ROOT / "firmware", app, ignore=shutil.ignore_patterns("build"))
        companion = Path(folder.name) / "rhythm-companion"
        companion.mkdir()
        shutil.copy2(ROOT / "rhythm-companion/drum-engine.c", companion / "drum-engine.c")
        result = subprocess.run(
            [sys.executable, str(BUILD), str(app), "--host"], cwd=ROOT,
            env={**os.environ, "FM1B_COMPANION": "1"},
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)
        cls.host = app / "build/host/circuitbuddy_host"

    def replay(self, commands, *, initial=3):
        start = [
            "run 120", sx(65, 1, 2), "run 20",
            sx(111, 1, 1, 4, 40, 38, 0, 0, 80, 52, 96, 24, 0, 64), "run 20",
            sx(111, 9, 1, 4, *TAG, 1), "run 20",
            "midi 0000fa0f",
        ]
        # Separate runs for previous pulses establish the preceding count.
        for _ in range(initial):
            start += [CLOCK, "run 21"]
        start += [f"expect bass_clock_pulses {initial}"]
        finish = [sx(111, 11, 1, 4, *TAG), "run 20", "quit"]
        with tempfile.TemporaryDirectory() as out:
            result = subprocess.run(
                [str(self.host), "--serve", out], input="\n".join(start + commands + finish) + "\n",
                capture_output=True, text=True, timeout=15,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("FAIL", result.stdout)
        self.assertNotIn("fail ?", result.stdout)
        self.assertIn(f"bass_clock_pulses == {initial}", result.stdout)
        frames = [bytes.fromhex(line[3:]) for line in result.stdout.splitlines()
                  if line.startswith("sx F07D43426F")]
        return frames, result.stdout

    def test_fourth_clock_and_touch_same_input_pass(self):
        for order in ([CLOCK, PRESS], [PRESS, CLOCK]):
            with self.subTest(order=order):
                frames, trace = self.replay(order + [
                    "run 1", "expect bass_clock_pulses 4", RELEASE, "run 1",
                ])
                self.assertIn("bass_clock_pulses == 4", trace)
                self.assertEqual(frames, TAKE_FRAMES, trace)

    def test_release_stop_and_loop_seam_keep_the_same_seal(self):
        for order in ([CLOCK, STOP, RELEASE], [RELEASE, CLOCK, STOP]):
            with self.subTest(order=order):
                frames, trace = self.replay([PRESS, "run 1", *order,
                    "run 1", "expect bass_clock_pulses 97"], initial=96)
                self.assertIn("bass_clock_pulses == 97", trace)
                self.assertEqual(frames, TAKE_FRAMES, trace)

    def test_clock_can_remain_queued_after_touch_input_pass(self):
        frames, trace = self.replay(["midi 0000fe0f"] * 32 + [
            CLOCK, PRESS, "run 1", "expect bass_clock_pulses 3", "run 1",
            "expect bass_clock_pulses 4", RELEASE, "run 1",
        ])
        self.assertEqual(trace.count("bass_clock_pulses == 3"), 2, trace)
        self.assertIn("bass_clock_pulses == 4", trace)
        self.assertLess(trace.index(TAKE_FRAMES[1].hex().upper()),
                        trace.rindex("bass_clock_pulses == 3"), trace)
        self.assertEqual(frames, TAKE_FRAMES, trace)


if __name__ == "__main__":
    unittest.main()
