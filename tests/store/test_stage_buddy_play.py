# SPDX-License-Identifier: MPL-2.0
"""Category packs from a fake Play catalog: no Play install, no card."""
import re
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import array
import math

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import stage_buddy_play as sbp  # noqa: E402
from tools.rhythm_card import project  # noqa: E402


def stereo(path, seconds, rate=48000):
    frames = array.array("h")
    for i in range(round(seconds * rate)):
        value = round(8000 * math.sin(2 * math.pi * 261.6 * i / rate))
        frames.extend((value, value))
    with wave.open(str(path), "wb") as w:
        w.setparams((2, 2, rate, 0, "NONE", ""))
        w.writeframes(frames.tobytes())
    return path


class StageBuddyPlayTest(unittest.TestCase):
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

    def catalog(self):
        synths = [dict(id=f"bass-{i}", name=f"Bass {i}", category="Bass", kit=False, takes=[]) for i in range(15)]
        kits = [dict(id=f"kit-{i}", name=f"Kit {i}", category="Drums", kit=True, takes=[{}] * 12) for i in range(10)]
        return synths + kits

    def render_held(self, identity, seconds):
        self.held.append((identity, seconds))
        return stereo(self.renders / f"{identity}-held.wav", seconds + sbp.TAIL)

    def render_take(self, identity, index):
        return stereo(self.renders / f"{identity}-{index}.wav", 0.4)

    def stage(self):
        out = self.root / "staged"
        return out, sbp.stage(self.ref, out, self.catalog, self.render_held, self.render_take)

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


if __name__ == "__main__":
    unittest.main()
