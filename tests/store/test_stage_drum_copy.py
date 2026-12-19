# SPDX-License-Identifier: MPL-2.0
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
import zipfile

from tools.afterglow_pack import session

ROOT = Path(__file__).resolve().parents[2]
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Node is required by the offline exporter")
class StageDrumCopyTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pack = self.root / "03_Test Rings"
        self.out = self.root / "Staged copy.zip"
        self.overlay = self.root / "Overlay.zip"
        (self.pack / "Sessions").mkdir(parents=True)
        (self.pack / "PCM").mkdir()
        (self.pack / "meta").mkdir()
        self.native_name = "Sessions/00_Legacy.ncs"
        self.original = session(120, demo=True)
        (self.pack / self.native_name).write_bytes(self.original)
        self.archive_name = "PCM/10_JQ1-current.wav"
        j = """import {phraseWave} from './web/jacquard-live.js';
import {blankPhrase} from './web/jacquard-take.js';
process.stdout.write(phraseWave({...blankPhrase(), rackOnly:true, engineSlots:[null]}));"""
        archive = subprocess.check_output([NODE, "--input-type=module", "-e", j], cwd=ROOT)
        (self.pack / self.archive_name).write_bytes(archive)
        with wave.open(str(self.pack / "PCM/04_Kick.wav"), "wb") as wav:
            wav.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            wav.writeframes(bytes(1024))
        (self.pack / "engine.cfg").write_bytes(b"rings.dse\n")
        (self.pack / "meta/00_META.ncm").write_bytes(b"\x01\x00")
        subprocess.run([NODE, "tools/export_drum_copy.mjs", "--pack-copy", str(self.pack),
                        "--pack", "4", "--source-project", "1", "--archive", "10_JQ1-current.wav",
                        "--track", "5", "--fresh-browser", "--output", str(self.overlay)],
                       cwd=ROOT, check=True, capture_output=True)

    def stage(self, *args):
        return subprocess.run([sys.executable, "tools/stage_drum_copy.py", str(self.pack),
                               str(self.overlay), "--pack", "4", "--output", str(self.out),
                               *args], cwd=ROOT, capture_output=True, text=True)

    def test_exact_copied_pack_includes_both_files_and_preserves_original(self):
        before = {p.relative_to(self.pack).as_posix(): p.read_bytes()
                  for p in self.pack.rglob("*") if p.is_file()}
        result = self.stage("--fresh-browser")
        self.assertEqual(result.returncode, 0, result.stderr)
        pack_prefix = "Rhythm/03_Test Rings/"
        with zipfile.ZipFile(self.out) as z, zipfile.ZipFile(self.overlay) as patch:
            self.assertIsNone(z.testzip())
            paired = set(patch.namelist()) - {"manifest.json"}
            self.assertEqual(set(z.namelist()), {pack_prefix + p for p in before.keys() | paired})
            for name, data in before.items():
                self.assertEqual(z.read(pack_prefix + name), data)
            for name in paired:
                self.assertEqual(z.read(pack_prefix + name), patch.read(name))
        self.assertEqual(json.loads(result.stdout)["destination"], {"project": 2, "sample_slot": 0})
        self.assertEqual({p.relative_to(self.pack).as_posix(): p.read_bytes()
                          for p in self.pack.rglob("*") if p.is_file()}, before)
        contents = self.out.read_bytes()
        self.assertNotEqual(self.stage("--fresh-browser").returncode, 0)
        self.assertEqual(self.out.read_bytes(), contents)

    def refuse(self, expected, *args):
        result = self.stage(*(args or ("--fresh-browser",)))
        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stderr, expected)
        self.assertFalse(self.out.exists())

    def test_refuses_stale_slots_and_changed_sources(self):
        path = self.pack / "Sessions/01_Other.ncs"
        path.write_bytes(self.original)
        self.refuse("does not match")
        path.unlink()
        occupied = self.root / "draft-keys.json"
        occupied.write_text('["CircuitBuddy.Jacquard.4.1"]')
        self.refuse("does not match", "--draft-keys", str(occupied))
        sample = self.pack / "PCM/04_Kick.wav"
        sample.write_bytes(sample.read_bytes()[:-1] + b"\x7f")
        self.refuse("does not match")

    def test_refuses_unexpected_zip_member_without_extracting_it(self):
        with zipfile.ZipFile(self.overlay, "a") as z:
            z.writestr("../outside.txt", b"not part of the overlay")
        self.refuse("unexpected member")
        self.assertFalse((self.root / "outside.txt").exists())

    def test_refuses_a_modified_pair_even_if_the_manifest_hash_was_updated(self):
        with zipfile.ZipFile(self.overlay) as z:
            members = {name: z.read(name) for name in z.namelist()}
        manifest = json.loads(members["manifest.json"])
        native = next(name for name in members if name.startswith("Sessions/"))
        wrong = bytearray(members[native])
        wrong[0x2e4 + 7 * 0x5140 + 3] ^= 1  # Unrelated native Track 8.
        members[native] = wrong
        manifest["output"][native] = sha256(wrong).hexdigest()
        members["manifest.json"] = json.dumps(manifest, indent=2).encode() + b"\n"
        with zipfile.ZipFile(self.overlay, "w") as z:
            for name, data in members.items():
                z.writestr(name, data)
        self.refuse("does not match")

    def test_refuses_links_in_pack_snapshot(self):
        path = self.pack / "meta/link"
        try:
            path.symlink_to(self.pack / "engine.cfg")
        except (NotImplementedError, OSError):
            self.skipTest("symlink creation unavailable")
        self.refuse("not a regular file or directory")


if __name__ == "__main__":
    unittest.main()
