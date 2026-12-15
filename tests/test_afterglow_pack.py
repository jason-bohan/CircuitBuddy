import hashlib
import io
import json
import struct
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path

from tools import afterglow_pack as pack


# SHA-256 of the eight recovered WAVs in the original one-shots archive.
ORIGINAL = (
    "92ac7b864dcc1c2f1705020fd347ad455bd1fb912321a477cf9854039f19084f",
    "8f4cc3f2b29c8b2b8329b423528bd198e2c9ce91e8e8abf03604db1194a09627",
    "ca362a649c848ed66262bcffc0ab7b1f8926e7b426c8882d73eedccd52f7f876",
    "9afc2bb9da534adfe8e08e061a551625eb45a0d5764c1e9c28bd5f2da191059e",
    "403a7d574681f34ce58fb206037c01a72ccd554d717f0a28d377f3215dfdf8f8",
    "2b8d088c14dbcc57d1013fe33361ffdf8a5189f7d205d004e4591f50d0080e2c",
    "362134d47b4d4eee5bc136bac671576f2602a4aed0fb55f557fd0e4030ec34f5",
    "3fd310ed4eb3bf4973318f21328ceaf37ea56ed5646cc69f4520ad5e8925a85b",
)


class AfterglowPackTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((pack.SOUNDS / "manifest.json").read_text())
        self.zip = zipfile.ZipFile(pack.SOUNDS / self.manifest["pack"])
        self.addCleanup(self.zip.close)

    def test_native_slots_match_browser_originals(self):
        rows = self.manifest["presets"]
        self.assertEqual([r["slot"] for r in rows], list(range(1, 9)))
        self.assertEqual([r["root"] for r in rows], [60, 36, 60, 60, None, None, None, None])
        names = {"Modules/07bdplay.mod", "README.txt", "Original sound sketch.txt",
                 "licenses/Arrhythmia.txt", "licenses/MPL-2.0.txt"}
        names.update(pack.PACK + "/" + path for path in (
            "Sessions/00_Buddy Afterglow.ncs", "Sessions/01_Afterglow Demo.ncs",
            "GridFx/00_GRIDFX.ncg", "meta/00_META.ncm", "engine.cfg"))
        for index, row in enumerate(rows):
            wav_name = f"{pack.PACK}/PCM/{index:02}_{row['name']}.wav"
            names.add(wav_name)
            wav = self.zip.read(wav_name)
            self.assertEqual(hashlib.sha256(wav).hexdigest(), ORIGINAL[index], row["file"])
            self.assertEqual(wav, (pack.SOUNDS / row["file"]).read_bytes())
            with wave.open(io.BytesIO(wav)) as source:
                self.assertEqual(source.getparams()[:3], (1, 2, 48000))
                self.assertTrue(any(source.readframes(source.getnframes())))
        self.assertCountEqual(self.zip.namelist(), names)
        self.assertEqual(self.zip.read(pack.PACK + "/engine.cfg"), b"none\n")
        pack.verify_module("07bdplay.mod", self.zip.read("Modules/07bdplay.mod"))

    def test_native_projects_have_two_bars_and_an_open_keyboard_lane(self):
        for demo, name in enumerate(("00_Buddy Afterglow", "01_Afterglow Demo")):
            image = self.zip.read(f"{pack.PACK}/Sessions/{name}.ncs")
            self.assertEqual(len(image), 0x29484)
            self.assertEqual(struct.unpack_from("<4sII", image), (b"RUSE", len(image), 1))
            self.assertEqual(image[0x34], 96)
            self.assertEqual(image[0x28CEC:0x28CF4], bytes(range(8)))
            self.assertEqual(image[0x2909C:0x2910C], self.zip.read(pack.PACK + "/GridFx/00_GRIDFX.ncg"))
            for track in range(8):
                base = 0x2E4 + track * 0x5140
                self.assertEqual(image[base + 256:base + 260], bytes([31, 0, 3, 0]))
                active = [step for step in range(32) if image[base + 8 * step + 2] & 63]
                expected = [step for step, _, _ in pack.PARTS[track]] if track or demo else []
                self.assertEqual(active, expected)

    def test_rebuilt_pack_and_listening_demo(self):
        with tempfile.TemporaryDirectory() as folder:
            pack.build(Path(folder))
            for key in ("pack", "demo"):
                asset = self.manifest[key]
                self.assertEqual((Path(folder) / asset).read_bytes(), (pack.SOUNDS / asset).read_bytes())
        with wave.open(str(pack.SOUNDS / self.manifest["demo"])) as demo:
            self.assertEqual(demo.getparams()[:4], (2, 2, 24000, 288000))
            channels = list(struct.iter_unpack("<hh", demo.readframes(demo.getnframes())))
            self.assertLess(max(max(abs(a), abs(b)) for a, b in channels), 32767)
            self.assertTrue(any(abs(a - b) > 1000 for a, b in channels))
            for bar in range(4):
                self.assertGreater(max(abs(a) for a, _ in channels[bar * 60000:(bar + 1) * 60000]), 5000)
            self.assertEqual(channels[-1], (0, 0))
