"""The owner's downloadable Xcode copy must contain the current iPhone source."""
import re
import subprocess
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "downloads/CircuitBuddyDisplay-Xcode.zip"
PREFIX = "CircuitBuddyDisplay-Xcode/"


class IPhoneSourcePackage(unittest.TestCase):
    def test_portable_archive_matches_checkout(self):
        from tools.package_iphone_source import checkout_paths

        paths = checkout_paths(ROOT)
        paths += ["platform/fm1-base/assets/fonts/Barlow-OFL.txt",
                  "platform/fm1-base/assets/fonts/BarlowSemiCondensed-SemiBold.ttf"]
        with zipfile.ZipFile(ARCHIVE) as z:
            self.assertEqual(set(z.namelist()), {PREFIX + p for p in paths + ["SOURCE_COMMIT.txt", "START-HERE.txt"]})
            self.assertEqual(len(z.namelist()), len(set(z.namelist())))
            for path in paths:
                with self.subTest(path=path):
                    self.assertEqual(z.read(PREFIX + path), (ROOT / path).read_bytes(), path)
            self.assertRegex(z.read(PREFIX + "SOURCE_COMMIT.txt").decode().strip(), re.compile(r"^[0-9a-f]{40}$"))

    def test_verified_copy_builds_the_buddy_scene_outside_checkout(self):
        import tempfile

        from tools.package_iphone_source import verify

        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)
            source = verify(ROOT, ARCHIVE, ROOT / "downloads/README.md", target)
            extracted = target / PREFIX
            self.assertEqual((extracted / "SOURCE_COMMIT.txt").read_text().strip(), source)
            app = extracted / "ios/CircuitBuddyDisplay"
            binary = target / "scene"
            subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(app),
                            *map(str, app.glob("*.c")), str(ROOT / "tests/firmware/iphone_scene_dump.c"),
                            "-lm", "-o", str(binary)], cwd=target, check=True)

            def frame(cmd, *payload):
                return bytes([240, 125, 70, 83, cmd, *payload, 247])

            knobs = [81, 12, 1, 4, 0, 38, 127, 38, 15, 20, 1, 100, 95, 89, 127, 0, 127, 0, 127, 63]
            payload = [1, 0, 27, 3, 12, 3, 4, 12, 61, 5, 56, 0, *knobs,
                       0, 0, 0, 2, 3, 1, 0, 0, 0, 0, 0, 60, 64, 0, 0, 0]
            stream = frame(16, 1, 0) + frame(17, 18, 0, 9, 1, 0) + frame(18, 0, *b"Blunt") + frame(0x35, *payload)
            output = subprocess.check_output([binary], cwd=target, input=stream).decode()
            for label in ("BUDDY PLAY", "Blunt", "Cutoff", "Stereo Pairs", "Voices", "E4 · Tail"):
                self.assertIn(" " + label + "\n", output)
            self.assertIn("Loop · Poly · Pad · Pack 5", output)

            sample = frame(16, 1, 0) + frame(17, 8, 1, 1, 1, 0) + frame(21, 46, 5, 0, 0, 0, 2, 39, 7, 0, 0, 3, 0)
            output = subprocess.check_output([binary], cwd=target, input=sample).decode()
            self.assertIn("Rhythm WAV 935 ms · FM-1 misses +3", output)

    @unittest.skipUnless((ROOT / ".git").exists(), "Git metadata required for pinned-source generation")
    def test_deterministic_pack_and_refusal_of_stale_or_unsafe_zip(self):
        import hashlib
        import tempfile

        from tools.package_iphone_source import pack, verify

        with tempfile.TemporaryDirectory() as folder:
            temp = Path(folder)
            a, b = temp / "a.zip", temp / "b.zip"
            source, sha = pack(ROOT, "HEAD", a)
            self.assertEqual(pack(ROOT, "HEAD", b), (source, sha))
            self.assertEqual(a.read_bytes(), b.read_bytes())
            readme = temp / "README.md"

            def manifest(digest):
                readme.write_text(f"Source commit: `{source}`\nSHA-256: `{digest}`\n", encoding="utf-8")

            manifest(sha)
            verify(ROOT, a, readme)
            with zipfile.ZipFile(a) as original, zipfile.ZipFile(b, "w") as changed:
                for info in original.infolist():
                    data = original.read(info)
                    if info.filename == PREFIX + "ios/CircuitBuddyDisplay/LogicalScene.c":
                        data += b"\n/* stale or changed */\n"
                    changed.writestr(info, data)
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                verify(ROOT, b, readme)
            manifest(hashlib.sha256(b.read_bytes()).hexdigest())
            with self.assertRaisesRegex(ValueError, "Stale or modified.*LogicalScene"):
                verify(ROOT, b, readme)
            with zipfile.ZipFile(b, "a") as changed:
                changed.writestr("../../unwanted", "unsafe")
            manifest(hashlib.sha256(b.read_bytes()).hexdigest())
            with self.assertRaisesRegex(ValueError, "unexpected entries"):
                verify(ROOT, b, readme, temp / "extract")
            self.assertFalse((temp / "extract").exists())
