# SPDX-License-Identifier: MPL-2.0
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import wave
import zipfile

from tools import afterglow_pack, inspect_legacy_kit as kit

ROOT = Path(__file__).resolve().parents[1]


def write_sample(path, frames, rate=48000):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(bytes(frames * 2))


class LegacyKitPreflight(unittest.TestCase):
    def test_bundled_drums_exceed_the_real_firmware_budget_and_leave_rim_out(self):
        with tempfile.TemporaryDirectory() as temp, zipfile.ZipFile(
            ROOT / "web/afterglow-sounds/Buddy-Afterglow-Rhythm.zip"
        ) as pack:
            directory = Path(temp)
            project = directory / "COPY.ncs"
            project.write_bytes(pack.read(afterglow_pack.PACK + "/Sessions/01_Afterglow Demo.ncs"))
            for name in pack.namelist():
                if "/PCM/" in name:
                    (directory / Path(name).name).write_bytes(pack.read(name))
            before = {p.name: p.read_bytes() for p in directory.iterdir()}
            result = subprocess.run(
                [sys.executable, str(ROOT / "tools/inspect_legacy_kit.py"),
                 str(project), str(directory), "--tracks", "5", "6", "7"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual([t["hits"] for t in report["tracks"]], [6, 5, 16])
            self.assertEqual([s["slot"] for s in report["samples"]], [4, 5, 6])
            self.assertEqual(sum(s["source_frames"] for s in report["samples"]), 45600)
            self.assertEqual(report["required_frames"], 41895)
            self.assertEqual(report["rate_hz"], 44100)
            self.assertEqual(report["over_budget_frames"], 25511)
            self.assertFalse(report["fits_pcm"])
            self.assertEqual({p.name: p.read_bytes() for p in directory.iterdir()}, before)

    def test_sample_references_are_deduplicated_and_exact_limits_are_admitted(self):
        image = bytearray(afterglow_pack.session(96, demo=True))
        image[0x28CEC + 5] = 4
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            write_sample(folder / "04_Kick.wav", 17833)
            report = kit.inspect(image, folder, (5, 6))
            self.assertEqual(report["required_frames"], 16384)
            self.assertTrue(report["fits_pcm"])
            self.assertEqual(len(report["samples"]), 1)
            write_sample(folder / "04_Kick.wav", 17834)
            self.assertFalse(kit.inspect(image, folder, (5, 6))["fits_pcm"])
            write_sample(folder / "04_different.wav", 1)
            self.assertEqual(kit.inspect(image, folder, (5,))["samples"][0]["error"], "ambiguous sample slot")

    def test_device_rate_pcm_keeps_its_original_frame_count(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            write_sample(folder / "04_Kick.wav", 16384, 44100)
            report = kit.inspect(afterglow_pack.session(96, demo=True), folder, (5,))
            self.assertEqual(report["required_frames"], 16384)
            self.assertEqual(report["samples"][0]["source_rate_hz"], 44100)
            self.assertTrue(report["fits_pcm"])

    def test_missing_and_truncated_pcm_never_pretend_to_fit(self):
        image = afterglow_pack.session(96, demo=True)
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            report = kit.inspect(image, folder, (5,))
            self.assertIsNone(report["required_frames"])
            self.assertFalse(report["fits_pcm"])
            self.assertEqual(report["samples"][0]["error"], "sample file missing")
            sample = folder / "04_Kick.wav"
            write_sample(sample, 7)
            sample.write_bytes(sample.read_bytes()[:-2])
            self.assertFalse(kit.inspect(image, folder, (5,))["fits_pcm"])

    def test_report_separates_memory_from_unverified_pattern_behavior(self):
        image = bytearray(afterglow_pack.session(96, demo=True))
        kick = kit.PATTERN_START + 4 * kit.TRACK_STRIDE
        image[kick] = 73  # non-root pitch is not in the authored drum subset
        image[kick + 0x128] = 1
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            sample = folder / "04_Kick.wav"
            write_sample(sample, 64)
            wav = bytearray(sample.read_bytes())
            wav[4:8] = bytes(4)  # valid Rhythm recording with an unspecified RIFF length
            sample.write_bytes(wav)
            report = kit.inspect(image, folder, (5,))
            self.assertTrue(report["fits_pcm"])
            self.assertEqual(report["required_frames"], 59)
            self.assertEqual(report["tracks"][0]["patterns"], [{
                "pattern": 1, "hits": 6, "parameter_lock_data": True,
                "steps_outside_authored_subset": 1,
            }])
            self.assertIn("not converted or validated", report["scope"])

    def test_track_eight_duplicates_and_bad_project_header_are_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            good = afterglow_pack.session(96, demo=True)
            for tracks in ((8,), (5, 8), (5, 5), (0,), ()):
                with self.assertRaisesRegex(ValueError, "tracks"):
                    kit.inspect(good, folder, tracks)
            for image in (good[1:], b"FAIL" + good[4:]):
                with self.assertRaisesRegex(ValueError, "RUSE"):
                    kit.inspect(image, folder, (5,))

    def test_limits_match_the_current_firmware_source(self):
        source = (ROOT / "firmware/fm1-kit.h").read_text()
        frames = re.search(r"#define KIT_POOL_FRAMES (\d+)u", source)
        self.assertEqual(kit.POOL_FRAMES, int(frames[1]))


if __name__ == "__main__":
    unittest.main()
