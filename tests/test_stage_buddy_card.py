"""Disposable image tests. The source pack and any existing destination stay intact."""
import hashlib
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/emulation_dashboard"))
import stage_buddy_card as card


class BuddyMediaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        # Put the test pack in a private build directory so the overlap test exercises both guards.
        self.pack = root / "build/source/00_Buddy"
        self.project = self.pack / "Sessions/00_Buddy Backbeat.ncs"
        self.project.parent.mkdir(parents=True)
        self.project.write_bytes(b"test project contents")
        self.build = root / "build"
        self.target = self.build / "test.img"
        self.enter_build = patch.object(card, "BUILD", self.build)
        self.enter_build.start()
        self.addCleanup(self.enter_build.stop)

    def test_preserve_existing_image_and_source(self):
        self.target.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            card.stage(self.pack, None, self.target)
        self.assertEqual(self.target.read_bytes(), b"existing")
        with self.assertRaisesRegex(ValueError, "outside"):
            card.stage(self.pack, None, self.pack / "nested.img")
        self.assertFalse((self.pack / "nested.img").exists())
        with self.assertRaisesRegex(ValueError, "ignored build"):
            card.stage(self.pack, None, self.build.parent / "outside.img")

    @unittest.skipUnless(all(shutil.which(t) for t in ("mcopy", "mkfs.fat", "fsck.fat")),
                         "Linux dosfstools and mtools required")
    def test_fat32_image_matches_project_sample_and_selected_engine(self):
        (self.pack / "PCM").mkdir()
        (self.pack / "PCM/00_Test Kick.wav").write_bytes(b"test sample bytes")
        (self.pack / "engine.cfg").write_text("formant.dse\n", encoding="ascii")
        with self.assertRaisesRegex(ValueError, "formant.dse"):
            card.stage(self.pack, None, self.target)
        self.assertFalse(self.target.exists())
        engines = self.build / "engines"
        engines.mkdir()
        (engines / "formant.dse").write_bytes(b"configured engine")
        (engines / "unused.dse").write_bytes(b"unused")
        source = card.inventory(self.pack)
        count, digest = card.stage(self.pack, engines, self.target)
        self.assertEqual(count, 4)
        self.assertEqual(digest, hashlib.sha256(self.project.read_bytes()).hexdigest())
        self.assertEqual(card.inventory(self.pack), source)
        self.assertEqual(self.target.stat().st_size, 64 << 20)
