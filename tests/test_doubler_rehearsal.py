import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from rehearse_doubler import Doubler, RAMP, SIZE, SR, pcm, render, rms


class DoublerRehearsalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tone = [.16 * math.sin(2 * math.pi * 233 * n / SR) for n in range(SR)]
        cls.synth = [(v, v) for v in tone]
        cls.left = [(v, 0.) for v in tone]
        cls.zero = [(0., 0.)] * SR
        cls.drums = [(.12 * math.sin(2 * math.pi * 71 * n / SR) *
                      (1 - (n % 6000) / 6000),) * 2 for n in range(SR)]

    def test_zero_send_and_drum_only_preserve_pcm(self):
        dry = [(a + d, b + e) for (a, b), (d, e) in zip(self.synth, self.drums)]
        self.assertEqual(pcm(render(self.synth, self.drums, 0)[0]), pcm(dry))
        self.assertEqual(pcm(render(self.zero, self.drums, 1)[0]), pcm(self.drums))

    def test_wet_return_is_stereo_and_has_no_crossfeed(self):
        _, left = render(self.left, self.zero, 1)
        self.assertGreater(rms([a for a, b in left]), .03)
        self.assertTrue(all(b == 0 for a, b in left))
        _, wet = render(self.synth, self.zero, 1)
        l, r = zip(*wet[SIZE:])
        correlation = sum(a * b for a, b in zip(l, r)) / (len(l) * rms(l) * rms(r))
        fold = rms([(a + b) / 2 for a, b in zip(l, r)])
        self.assertLess(abs(correlation), .95)
        self.assertGreater(fold, .22 * rms(l))

    def test_drum_bus_is_not_processed_and_repeat_pcm_matches(self):
        first, wet = render(self.synth, self.drums, 1)
        self.assertEqual(render(self.synth, self.zero, 1)[1], wet)
        self.assertEqual(pcm(first), pcm(render(self.synth, self.drums, 1)[0]))
        self.assertLess(max(abs(x) for pair in first for x in pair), .5)

    def test_bypass_reaches_exact_zero_by_five_ms(self):
        db = Doubler()
        for sample in self.synth[:SIZE * 2]:
            db.wet(sample)
        faded = [db.wet((.1, .1), bypass=True) for _ in range(RAMP + 32)]
        self.assertTrue(any(x != (0., 0.) for x in faded[:RAMP - 1]))
        self.assertTrue(all(x == (0., 0.) for x in faded[RAMP - 1:]))
        self.assertEqual(RAMP / SR, .005)

    def test_reset_clears_wet_history(self):
        db = Doubler()
        for _ in range(SIZE * 2):
            db.wet((.2, .2))
        self.assertNotEqual(db.wet((.2, .2)), (0., 0.))
        db.reset()
        self.assertTrue(all(db.wet((0., 0.)) == (0., 0.)
                            for _ in range(SIZE + RAMP)))

    def test_rejects_invalid_send_or_incomplete_frames(self):
        for send in (-1, 2, float("nan"), True):
            with self.subTest(send=send), self.assertRaises(ValueError):
                render([(0., 0.)], [(0., 0.)], send)
        with self.assertRaises(ValueError):
            render([(0.,)], [(0., 0.)], 1)
        with self.assertRaises(ValueError):
            render([(0., 0.)], [(0., float("inf"))], 1)
        with self.assertRaises(ValueError):
            render([(0., 0.)], [], 1)


if __name__ == "__main__":
    unittest.main()

