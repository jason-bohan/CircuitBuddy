"""Synthetic capture pairs for the read-only H2 dropout comparison."""
import math
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from audit_h2_dropouts import audit  # noqa: E402


def capture(path, *, rate=48000, seconds=1.0, width=2, gains=(0.25, 0.25),
            gaps=(), fullscale=()):
    """A matched sustained tone with per-channel silent spans or full-scale samples."""
    frames = int(rate * seconds)
    scale = 1 << (8 * width - 1)
    pcm = bytearray()
    for frame in range(frames):
        t = frame / rate
        for ch, gain in enumerate(gains):
            n = int((scale - 1) * gain * math.sin(2 * math.pi * 400 * t))
            if any(c == ch and a <= frame < b for c, a, b in gaps):
                n = 0
            if (ch, frame) in fullscale:
                n = scale - 1
            pcm += n.to_bytes(width, "little", signed=True)
    with wave.open(str(path), "wb") as w:
        w.setparams((len(gains), width, rate, frames, "NONE", "not compressed"))
        w.writeframes(pcm)


class H2DropoutAudit(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.baseline = Path(self.folder.name) / "baseline.wav"
        self.read = Path(self.folder.name) / "read.wav"

    def test_independent_stereo_gaps_and_no_mutation(self):
        capture(self.baseline)
        capture(self.read, gaps=((0, 12000, 13200), (1, 24000, 24960)))
        original = (self.baseline.read_bytes(), self.read.read_bytes())
        r = audit(self.baseline, self.read)
        self.assertEqual(r["status"], "candidates")
        self.assertEqual([c["state"] for c in r["channels"]], ["candidates", "candidates"])
        self.assertEqual([len(c["spans"]) for c in r["channels"]], [1, 1])
        left, right = (c["spans"][0] for c in r["channels"])
        self.assertAlmostEqual(left["start_s"], .25)
        self.assertAlmostEqual(left["duration_ms"], 25)
        self.assertAlmostEqual(right["start_s"], .5)
        self.assertAlmostEqual(right["duration_ms"], 20)
        self.assertEqual(original, (self.baseline.read_bytes(), self.read.read_bytes()))

    def test_24_bit_clean_pair_and_minimum_span(self):
        capture(self.baseline, width=3)
        capture(self.read, width=3, gaps=((0, 12000, 12240),))
        r = audit(self.baseline, self.read, min_ms=10)
        self.assertEqual(r["status"], "no-candidates")
        self.assertEqual(r["bits_per_sample"], 24)
        self.assertFalse(any(c["spans"] for c in r["channels"]))

    def test_baseline_with_a_gap_is_not_sound_reference(self):
        capture(self.baseline, gaps=((0, 12000, 12960),))
        capture(self.read, gaps=((0, 24000, 24960),))
        r = audit(self.baseline, self.read)
        self.assertEqual(r["status"], "inconclusive")
        self.assertIn("baseline has low-level spans", r["channels"][0]["problems"])
        self.assertEqual(r["channels"][0]["spans"], [])
        self.assertEqual(r["channels"][1]["state"], "no-candidates")

    def test_quiet_baseline_clipping_and_large_gain_shift_are_inconclusive(self):
        capture(self.baseline, gains=(0.001, .25))
        capture(self.read, gains=(0.001, .03), fullscale=((1, 5),))
        r = audit(self.baseline, self.read)
        self.assertEqual(r["status"], "inconclusive")
        self.assertIn("baseline too quiet", r["channels"][0]["problems"])
        self.assertIn("read contains full-scale samples", r["channels"][1]["problems"])
        self.assertIn("capture median differs from baseline", r["channels"][1]["problems"])

    def test_variable_baseline_is_refused_and_cli_exit_two_is_explicit(self):
        capture(self.baseline, gaps=((0, 9600, 24000),))
        capture(self.read)
        r = audit(self.baseline, self.read)
        self.assertEqual(r["status"], "inconclusive")
        self.assertIn("baseline not sustained", r["channels"][0]["problems"])
        reply = subprocess.run([sys.executable, str(ROOT / "tools/audit_h2_dropouts.py"),
                                str(self.baseline), str(self.read)],
                               capture_output=True, text=True)
        self.assertEqual(reply.returncode, 2)
        self.assertIn('"status": "inconclusive"', reply.stdout)

    def test_offsets_select_a_matched_region_and_report_absolute_read_time(self):
        capture(self.baseline, seconds=2, gaps=((0, 0, 12000),))
        capture(self.read, seconds=2, gaps=((0, 48000, 48960),))
        r = audit(self.baseline, self.read, baseline_start=.5, read_start=.5, duration=1)
        self.assertEqual(r["status"], "candidates")
        self.assertEqual(r["channels"][0]["spans"][0]["start_s"], 1.0)
        self.assertEqual(r["read_start_s"], .5)

    def test_reject_mismatched_capture_format_duration_and_bad_options(self):
        capture(self.baseline, rate=48000)
        capture(self.read, rate=44100)
        with self.assertRaisesRegex(ValueError, "same rate"):
            audit(self.baseline, self.read)
        capture(self.read, seconds=1.1)
        with self.assertRaisesRegex(ValueError, "matched duration"):
            audit(self.baseline, self.read)
        with self.assertRaisesRegex(ValueError, "duration"):
            audit(self.baseline, self.read, duration=2)
        with self.assertRaisesRegex(ValueError, "positive"):
            audit(self.baseline, self.read, window_ms=0)

    def test_cli_reports_candidates_without_writing_inputs(self):
        capture(self.baseline)
        capture(self.read, gaps=((0, 12000, 13200),))
        result = subprocess.run([sys.executable, str(ROOT / "tools/audit_h2_dropouts.py"),
                                 str(self.baseline), str(self.read), "--summary"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("candidate", result.stdout)
        self.assertIn("0.250", result.stdout)
        self.assertIn("does not establish", result.stdout)
