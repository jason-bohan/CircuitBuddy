# SPDX-License-Identifier: MPL-2.0
"""Category packs from a fake Play catalog: no Play install, no card."""
import re
import sys
import tempfile
import types
import unittest
import wave
from pathlib import Path
from unittest import mock

import array
import functools
import math

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import play_presets  # noqa: E402
import stage_buddy_play as sbp  # noqa: E402
from tools.rhythm_card import project  # noqa: E402


@functools.lru_cache(maxsize=None)
def tone_frames(frames, rate, level, right, left):
    """The interleaved 16-bit samples stereo() writes. Most takes repeat a shape, so they are made
    once per run and copied (the sample-by-sample loop was most of this suite's CI time)."""
    out = array.array("h")
    for i in range(frames):
        value = round(level * math.sin(2 * math.pi * left * i / rate))
        out.extend((value, round(level * math.sin(2 * math.pi * right * i / rate))))
    return out.tobytes()


def stereo(path, seconds, rate=48000, level=8000, right=261.6, left=261.6):
    """`left` Hz (middle C) on the left; the right plays `right` Hz (the same note unless it differs)."""
    with wave.open(str(path), "wb") as w:
        w.setparams((2, 2, rate, 0, "NONE", ""))
        w.writeframes(tone_frames(round(seconds * rate), rate, level, right, left))
    return path


class PackFixture(unittest.TestCase):
    """A card with 00_Buddy and a fake catalog: fifteen bass presets and ten kits."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        rhythm = self.root / "card/Rhythm"
        self.ref = rhythm / "00_Buddy"
        (self.ref / "Sessions").mkdir(parents=True)
        (self.ref / "PCM").mkdir()
        (rhythm / "01_Other").mkdir()
        (self.ref / "Sessions/03_Buddy Backbeat.ncs").write_bytes(project("Buddy Backbeat", (0, 1, 1, 0, 2, 2, 2, 2)))
        for slot, name in ((0, "Kick"), (1, "Snare"), (2, "Hat"), (9, "Unused")):
            with wave.open(str(self.ref / f"PCM/{slot:02}_{name}.wav"), "wb") as w:
                w.setparams((1, 2, 48000, 0, "NONE", ""))
                w.writeframes(b"\x10\x00" * 48000 * 5)   # 5 s each
        self.renders = self.root / "renders"
        self.renders.mkdir()
        self.held = []
        self.shapes = {}   # identity -> stereo() keywords for its held take
        self.zoned = []    # (identity, seconds, note) captured away from middle C
        self.layered = []  # (identity, note, velocity, round robin) layer takes (#639)
        # Most tests stage middle C only; WidthAndLevel.test_zones... lets the zones in.
        zones = mock.patch.object(sbp, "ZONE_MIN", 1000.0)
        zones.start()
        self.addCleanup(zones.stop)

    def catalog(self):
        synths = [dict(id=f"bass-{i}", name=f"Bass {i}", category="Bass", kit=False, takes=[]) for i in range(15)]
        kits = [dict(id=f"kit-{i}", name=f"Kit {i}", category="Drums", kit=True, takes=[{}] * 12) for i in range(10)]
        return synths + kits

    def render_held(self, identity, seconds, note=60, velocity=127, round_robin=0):
        shape = dict(self.shapes.get(identity, {}))
        if velocity != 127 or round_robin:
            self.layered.append((identity, note, velocity, round_robin))
            shape["level"] = shape.get("level", 8000) * velocity // 127
            return stereo(self.renders / f"{identity}-held-{note}-{velocity}-{round_robin}.wav",
                          seconds + sbp.TAIL, **shape)
        if note == 60:
            self.held.append((identity, seconds))
        else:
            self.zoned.append((identity, seconds, note))
            hz = 261.6 * 2 ** ((note - 60) / 12)     # the tone follows the root
            shape.update(left=hz, right=shape.get("right", 261.6) * hz / 261.6)
        return stereo(self.renders / f"{identity}-held-{note}.wav", seconds + sbp.TAIL, **shape)

    def render_take(self, identity, index):
        return stereo(self.renders / f"{identity}-{index}.wav", 0.4)

    def stage(self):
        out = self.root / "staged"
        return out, sbp.stage(self.ref, out, self.catalog, self.render_held, self.render_take)


class StageBuddyPlayTest(PackFixture):
    def test_category_packs_share_free_time_and_keep_backbeat(self):
        out, report = self.stage()
        packs = sorted(p.name for p in (out / "Rhythm").iterdir())
        self.assertEqual(packs, ["02_Bass", "03_Drums"])   # 01 is taken on the card
        bass = out / "Rhythm/02_Bass"
        self.assertTrue((bass / "Sessions/03_Buddy Backbeat.ncs").is_file())
        names = sorted(p.name for p in (bass / "PCM").iterdir())
        self.assertIn("00_Kick.wav", names)
        self.assertNotIn("09_Unused.wav", names)
        self.assertIn("03_Bass 0.wav", names)
        self.assertEqual(len(names), 3 + 15)
        share = (sbp.PACK_SECONDS - sbp.MARGIN - 15) / 15
        self.assertTrue(all(abs(s - (share - sbp.TAIL)) < 1e-9 for _, s in self.held))
        total = 0
        for path in (bass / "PCM").iterdir():
            with wave.open(str(path)) as w:
                self.assertEqual(w.getparams()[:3], (1, 2, 48000))
                total += w.getnframes() / 48000
        self.assertLessEqual(total, sbp.PACK_SECONDS)
        self.assertGreater(total, sbp.PACK_SECONDS - sbp.MARGIN - 0.1)
        self.assertIn("02_Bass: 15 samples", report[0])

    def test_drum_pack_has_twelve_hits_per_kit_and_no_project(self):
        out, _ = self.stage()
        drums = out / "Rhythm/03_Drums"
        self.assertFalse((drums / "Sessions").exists())
        names = sorted(p.name for p in (drums / "PCM").iterdir())
        self.assertEqual(len(names), 120)
        self.assertTrue(all(re.fullmatch(r"\d\d\d?_Kit \d \d\d\.wav", n) for n in names))

    def test_refuses_existing_output_and_missing_backbeat_sample(self):
        out, _ = self.stage()
        with self.assertRaises(FileExistsError):
            sbp.stage(self.ref, out, self.catalog, self.render_held, self.render_take)
        (self.ref / "PCM/02_Hat.wav").unlink()
        with self.assertRaisesRegex(ValueError, "track sample is missing"):
            sbp.stage(self.ref, self.root / "again", self.catalog, self.render_held, self.render_take)

    def test_converts_44100_hz_kit_hits_to_48000_hz(self):
        path = stereo(self.renders / "tape.wav", 0.5, rate=44100)
        out = sbp.mono(path)
        self.assertEqual(len(out), 24000)
        # Same pitch, level and timing as the source tone, away from the edges.
        for i in range(100, 23000):
            self.assertAlmostEqual(out[i], 8000 * math.sin(2 * math.pi * 261.6 * i / 48000), delta=12)
        with self.assertRaisesRegex(ValueError, "44.1 or 48 kHz"):
            sbp.mono(stereo(self.renders / "low.wav", 0.1, rate=22050))


def rms_db(path):
    with wave.open(str(path)) as w:
        pcm = array.array("h", w.readframes(w.getnframes()))
    held = pcm[:len(pcm) - round(sbp.TAIL * 48000)]
    return sbp.db(math.sqrt(sum(v * v for v in held) / len(held)) / 32768), sbp.db(max(map(abs, pcm)) / 32768)


class WidthAndLevel(PackFixture):
    """Wide presets keep their stereo as a left/right pair (#637); takes share one loudness (#638)."""

    def test_wide_preset_is_staged_as_a_left_right_pair_and_reported(self):
        self.shapes["bass-1"] = dict(right=329.6)            # unrelated sides: correlation near 0
        out, report = self.stage()
        pcm = out / "Rhythm/02_Bass/PCM"
        left, right = next(pcm.glob("*_Bass 1.wav")), next(pcm.glob("*_Bass 1 R.wav"))
        self.assertEqual((left.name[3:], right.name[3:]), ("Bass 1.wav", "Bass 1 R.wav"))
        with wave.open(str(left)) as l, wave.open(str(right)) as r:
            self.assertEqual(l.getnframes(), r.getnframes())
            self.assertEqual(l.getnchannels(), 1)
        self.assertEqual(len(list(pcm.iterdir())), 3 + 16)
        # Sixteen takes share the free time, so every preset was captured again at the shorter share.
        share = (sbp.PACK_SECONDS - sbp.MARGIN - 15) / 16
        self.assertTrue(all(abs(s - (share - sbp.TAIL)) < 1e-9 for _, s in self.held[15:]))
        self.assertEqual(len(self.held), 30)
        line = next(l for l in report if l.startswith("  Bass 1:"))
        self.assertIn("left/right pair", line)
        self.assertRegex(next(l for l in report if l.startswith("  Bass 0:")), r"correlation \+1\.00, fold loses 0\.0 dB, mono")

    def test_cancelling_sides_lose_more_than_3_db_and_are_flagged(self):
        left = [math.sin(i / 7) for i in range(4800)]
        right = [-0.8 * v for v in left]
        correlation, lost = sbp.width(left, right)
        self.assertAlmostEqual(correlation, -1.0, places=6)
        self.assertGreater(lost, sbp.FOLD_REPORT_DB)
        self.shapes["bass-2"] = dict(right=-261.6)            # the right side inverted
        _, report = self.stage()
        self.assertIn("(over 3 dB), left/right pair", next(l for l in report if l.startswith("  Bass 2:")))

    def test_quiet_and_loud_takes_come_out_at_one_loudness_under_the_ceiling(self):
        self.shapes["bass-3"] = dict(level=800)               # 20 dB quieter
        self.shapes["bass-4"] = dict(level=32000)
        out, report = self.stage()
        pcm = out / "Rhythm/02_Bass/PCM"
        levels = [rms_db(next(pcm.glob(f"*_Bass {i}.wav"))) for i in (0, 3, 4)]
        for rms, peak in levels:
            self.assertAlmostEqual(rms, sbp.TARGET_RMS_DB, delta=0.1)
            self.assertLessEqual(peak, sbp.CEILING_DB)
        self.assertIn("gain +17.3 dB", next(l for l in report if l.startswith("  Bass 3:")))
        # The Backbeat samples are copied untouched.
        self.assertEqual((pcm / "00_Kick.wav").read_bytes(), (self.ref / "PCM/00_Kick.wav").read_bytes())

    def test_a_peaky_take_stops_at_the_ceiling(self):
        level = 32767 * 10 ** (sbp.CEILING_DB / 20)
        channels = [[0.0] * 9600 + [1000.0] + [0.0] * 9600]
        gain = sbp.level_gain(channels, len(channels[0]))
        self.assertAlmostEqual(1000 * gain, level, places=3)

    def test_a_kit_keeps_its_hits_relative_levels(self):
        hits = {0: 2000, 1: 500}
        self.render_take = lambda identity, i: stereo(self.renders / f"{identity}-{i}.wav", 0.4,
                                                      level=hits.get(i, 1000))
        out, _ = self.stage()
        pcm = out / "Rhythm/03_Drums/PCM"
        first, second = (rms_db(next(pcm.glob(f"*_Kit 0 {n:02}.wav")))[1] for n in (1, 2))
        self.assertAlmostEqual(first, sbp.CEILING_DB, delta=0.05)
        self.assertAlmostEqual(first - second, 20 * math.log10(4), delta=0.1)


class Zones(PackFixture):
    """Low and high C takes when the pack has room (#635)."""

    def catalog(self):
        synths = [dict(id=f"pad-{i}", name=f"Pad {i}", category="Pads", kit=False, takes=[]) for i in range(4)]
        return synths

    def test_small_pack_stages_three_roots_and_their_pairs(self):
        sbp.ZONE_MIN = 4.0
        self.shapes["pad-1"] = dict(right=329.6)           # wide: a pair in every zone
        out, report = self.stage()
        pcm = out / "Rhythm/02_Pads/PCM"
        names = sorted(p.name[3:] for p in pcm.iterdir() if "Pad" in p.name)
        self.assertEqual(names, sorted([f"Pad {i}{z}.wav" for i in (0, 2, 3) for z in ("", " lo", " hi")] +
                                       [f"Pad 1{z}{s}.wav" for z in ("", " lo", " hi") for s in ("", " R")]))
        # Five takes (four presets, one wide) times three roots share the free time.
        share = (sbp.PACK_SECONDS - sbp.MARGIN - 15) / 15
        self.assertTrue(all(abs(s - (share - sbp.TAIL)) < 1e-9 for _, s, _ in self.zoned))
        self.assertEqual(sorted({n for _, _, n in self.zoned}), [36, 84])
        self.assertIn("zones at C2, C4, C6", report[1])
        # Low C holds the low tone: about 65 Hz, two octaves under middle C.
        with wave.open(str(next(pcm.glob("*_Pad 0 lo.wav")))) as w:
            pcm16 = array.array("h", w.readframes(48000))
        crossings = sum(1 for a, b in zip(pcm16, pcm16[1:]) if a < 0 <= b)
        self.assertAlmostEqual(crossings, 65.4, delta=2)

    def test_zones_share_middle_c_gain(self):
        sbp.ZONE_MIN = 4.0
        out, report = self.stage()
        pcm = out / "Rhythm/02_Pads/PCM"
        levels = [rms_db(next(pcm.glob(f"*_Pad 0{z}.wav")))[0] for z in ("", " lo", " hi")]
        self.assertAlmostEqual(max(levels) - min(levels), 0, delta=0.1)

    def test_a_crowded_pack_stays_at_middle_c(self):
        sbp.ZONE_MIN = 20.0
        out, report = self.stage()
        self.assertEqual(self.zoned, [])
        self.assertFalse([p for p in (out / "Rhythm/02_Pads/PCM").iterdir() if " lo" in p.name or " hi" in p.name])
        self.assertFalse([l for l in report if "zones at" in l])


class Layers(PackFixture):
    """A mono preset's soft layer and second round robin at middle C (#639)."""

    def catalog(self):
        def take(velocity, rr, start=48, end=72):
            return dict(velocity=velocity, rr=rr, noteStart=start, noteEnd=end)
        return [dict(id="pad-0", name="Pad 0", category="Pads", kit=False,
                     takes=[take(40, 0), take(127, 0), take(127, 1), take(127, 0, 73, 96)]),
                dict(id="pad-1", name="Pad 1", category="Pads", kit=False, takes=[take(127, 0)]),
                dict(id="pad-2", name="Pad 2", category="Pads", kit=False,
                     takes=[take(50, 0), take(127, 0), take(127, 1)])]

    def names(self, out):
        return sorted(p.name[3:] for p in (out / "Rhythm/02_Pads/PCM").iterdir() if "Pad" in p.name)

    def test_presets_with_layers_get_soft_and_round_robin_takes(self):
        sbp.ZONE_MIN = 4.0
        self.shapes["pad-2"] = dict(right=329.6)            # wide: no layers
        out, report = self.stage()
        zones = [f"Pad {i}{z}.wav" for i in (0, 1) for z in ("", " lo", " hi")]
        pair = [f"Pad 2{z}{s}.wav" for z in ("", " lo", " hi") for s in ("", " R")]
        self.assertEqual(self.names(out), sorted(zones + pair + ["Pad 0 soft.wav", "Pad 0 rr.wav"]))
        self.assertEqual(sorted(self.layered), [("pad-0", 60, 40, 0), ("pad-0", 60, 127, 1)])
        self.assertIn("  2 layer takes at middle C (soft, second round robin)", report)
        # Twelve takes (three presets, one wide, three zones) plus two layers share the time.
        share = (sbp.PACK_SECONDS - sbp.MARGIN - 15) / 14
        # Middle C is captured again at the fitted share, after its first, measuring pass.
        self.assertTrue(all(abs(s - (share - sbp.TAIL)) < 1e-9 for _, s in self.held[3:]))

    def test_the_soft_take_comes_out_at_the_common_loudness(self):
        sbp.ZONE_MIN = 4.0
        out, _ = self.stage()
        pcm = out / "Rhythm/02_Pads/PCM"
        loud, soft = (rms_db(next(pcm.glob(f"*_Pad 0{z}.wav")))[0] for z in ("", " soft"))
        self.assertAlmostEqual(loud, soft, delta=0.1)

    def test_no_layers_without_zones_or_room(self):
        sbp.ZONE_MIN = 18.0      # zones fit (20 s a take) but not with four layers (15.7 s)
        out, report = self.stage()
        self.assertEqual(self.layered, [])
        self.assertIn("Pad 0 lo.wav", self.names(out))
        self.assertFalse([l for l in report if "layer takes" in l])


class RenderHeldTest(unittest.TestCase):
    def test_host_rounding_one_frame_short_still_fills_the_take(self):
        class Audio:
            def __init__(self, frames):
                self.shape = (2, frames)

            def __getitem__(self, key):
                return Audio(len(range(self.shape[1])[key[1]]))

        def plugin(messages, sample_rate, duration, **_):
            return Audio(round(duration * sample_rate) - 1)

        written = []
        with tempfile.TemporaryDirectory() as temp, \
                mock.patch.dict(sys.modules, pedalboard=types.SimpleNamespace(load_plugin=lambda path: plugin)), \
                mock.patch.multiple(play_presets, CACHE=Path(temp), catalog=lambda: [dict(id="pad")],
                                    preset_files=lambda: [Path("01_Pad.sampreset")], apply_preset=lambda *a: None,
                                    write_wav=lambda path, pcm, rate: written.append(pcm.shape)):
            seconds = 488881 / 48000 - 0.6      # the Pad pack's share, which came back one frame short
            play_presets.render_held("pad", seconds)
        self.assertEqual(written, [(2, 488881)])

    def test_a_round_robin_take_steps_the_counter_first_and_keeps_only_the_held_note(self):
        calls, written = [], []

        class Audio:
            def __init__(self, frames, start=0):
                self.shape, self.start = (2, frames), start

            def __getitem__(self, key):
                return Audio(len(range(self.shape[1])[key[1]]), key[1].start)

        def plugin(messages, sample_rate, duration, **_):
            calls.append(messages)
            return Audio(round(duration * sample_rate))

        with tempfile.TemporaryDirectory() as temp, \
                mock.patch.dict(sys.modules, pedalboard=types.SimpleNamespace(load_plugin=lambda path: plugin)), \
                mock.patch.multiple(play_presets, CACHE=Path(temp), catalog=lambda: [dict(id="pad")],
                                    preset_files=lambda: [Path("01_Pad.sampreset")], apply_preset=lambda *a: None,
                                    write_wav=lambda path, pcm, rate: written.append((path.name, pcm.start, pcm.shape))):
            play_presets.render_held("pad", 2.0, round_robin=1)
        self.assertEqual([m[1] for m in calls[0]], [0.0, 0.2, play_presets.RR_GAP, play_presets.RR_GAP + 2.0])
        self.assertEqual(written, [("held-60-127-2000-rr1.wav", 4 * 48000, (2, round(2.6 * 48000)))])


if __name__ == "__main__":
    unittest.main()


class SustainLoop(unittest.TestCase):
    """A looping preset becomes a seamless sustain loop (tools/stage_buddy_play.py loop_take)."""

    def test_loop_skips_the_attack_and_wraps_without_a_jump(self):
        import array, math
        rate = sbp.RATE
        # A swell into a steady 220 Hz tone, then silence after the note-off.
        pcm = array.array("h", [round(12000 * min(1, i / (0.5 * rate)) * math.sin(2 * math.pi * 220.7 * i / rate))
                                if i < 4 * rate else 0 for i in range(5 * rate)])
        loop = sbp.loop_take(pcm, sbp.loop_points(pcm, settle=0.5, held=4.0))
        self.assertGreater(len(loop), 4 * rate - round(0.65 * rate))
        self.assertGreater(min(abs(v) for v in loop[:200]) + max(abs(v) for v in loop[:200]), 8000)
        step = max(abs(loop[i + 1] - loop[i]) for i in range(len(loop) - 1))
        self.assertLessEqual(abs(loop[0] - loop[-1]), step * 1.5)   # the wrap is no bigger than a normal step
        self.assertGreater(min(max(abs(v) for v in loop[i:i + 480]) for i in range(0, len(loop) - 480, 480)), 8000)

    def test_only_flagged_presets_loop(self):
        test = StageBuddyPlayTest("test_category_packs_share_free_time_and_keep_backbeat")
        test.setUp()
        try:
            base = test.catalog
            test.catalog = lambda: [dict(p, loop=p["id"] == "bass-0", settle=0.2) for p in base()]
            out, _ = test.stage()
            pack = next(p for p in (out / "Rhythm").iterdir() if p.name.endswith("Bass"))
            lengths = {w.name: wave.open(str(w)).getnframes() for w in (pack / "PCM").glob("*Bass *.wav")}
            looped = [n for n in lengths if "Bass 0." in n]
            self.assertEqual(len(looped), 1)
            self.assertLess(lengths[looped[0]], min(v for n, v in lengths.items() if n not in looped))
        finally:
            test.tearDown()
