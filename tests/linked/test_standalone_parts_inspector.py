"""Read the actual compiled hub's CB Parts SAVE through the offline inspector."""
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_rack_save as rack_fixture
from chain import Chain, build_serve_host
from hub_walkthrough import CARD

ROOT = Path(__file__).resolve().parents[2]


class StandalonePartsInspector(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def test_inspects_and_compares_actual_standalone_saves(self):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        c.pump(1500)
        c._hub_in([0xcf, 5]); c.pump(100)
        rack_fixture.HubRackSave.pick(c, 4, 4)
        c.fm1_turn("K1", 2); c.pump(100)
        c.rhythm_tap(9); c.pump(250)
        c.rhythm_pad(24); c.pump(60); c.rhythm_pad(24, 0); c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        c.fm1_tap("SAVE"); c.pump(4000)
        self.assertEqual(len(c.card.written), 1)
        paths = []
        with tempfile.TemporaryDirectory() as folder:
            pcm = Path(folder, "PCM")
            pcm.mkdir()

            def copy_saved():
                slot, name, verified = c.card.written[-1]
                self.assertTrue(verified)
                path = pcm / name
                path.write_bytes(c.card.samples[slot][1])
                paths.append(path)
                return path

            def cli(*args):
                return subprocess.run(["node", str(ROOT/"tools/inspect_buddy_archive.mjs"),
                                       *[str(a) for a in args]], capture_output=True,
                                      text=True, timeout=10, check=False)

            first = copy_saved()
            original = first.read_bytes()
            result = cli(first)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Standalone CB Parts", result.stdout)
            self.assertIn("Generation: 1", result.stdout)
            self.assertIn("Track 4: FM", result.stdout)
            self.assertIn("Verse Track 4: 1 bar, 1 note", result.stdout)
            c.rhythm_tap(8); c.rhythm_tap(3); c.pump(300)
            c.fm1_turn("K1", 3); c.pump(100)
            c.fm1_tap("SAVE"); c.pump(4000)
            second = copy_saved()
            result = cli("compare", first, second)
            self.assertEqual(result.returncode, 3, result.stdout+result.stderr)
            self.assertIn("Track 4: rack changed", result.stdout)
            self.assertEqual(first.read_bytes(), original)
            self.assertEqual(set(pcm.iterdir()), set(paths))
            result = cli("verify-pack", pcm)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            self.assertIn("2 present CB Parts generations in 1 project", result.stdout)
            self.assertIn("Project 06 · generation 0001", result.stdout)
            self.assertIn("Project 06 · generation 0002", result.stdout)
            # One good latest archive alone does not verify the retained rollback.
            first.write_bytes(original[:-1])
            result = cli("verify-pack", pcm)
            self.assertEqual(result.returncode, 1, result.stdout+result.stderr)
            self.assertIn("Invalid standalone CB Parts", result.stdout)
            self.assertIn("Archive: decoded, matching generation", result.stdout)
            self.assertEqual(first.read_bytes(), original[:-1])
            self.assertEqual(set(pcm.iterdir()), set(paths))

    def test_inspector_reads_actual_verified_resample_reference(self):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        c.pump(1500)
        c._hub_in([0xcf, 5]); c.pump(100)
        rack_fixture.HubRackSave.pick(c, 3, 1); c.pump(500)
        self.assertEqual(c.fm1_value("track_kind3"), 3)
        # Single test tone through the real capture route; no music fixture.
        c.fm1_tap("ENV"); c.pump(70)
        c.fm1_key(0, 96); c.pump(350); c.fm1_key(0, 0)
        c.fm1_tap("ENV"); c.pump(100)
        self.assertGreater(c.fm1_value("take_frames"), 100)
        c.fm1_tap("SAVE"); c.pump(700)
        self.assertEqual(c.fm1_value("take_phase"), 2)
        c.fm1_tap("SAVE"); c.pump(5000)
        self.assertEqual(len(c.card.written), 1, c.hub_log_text())
        take_slot, take_name, verified = c.card.written[0]
        self.assertTrue(verified)
        wav = c.card.samples[take_slot][1]
        c.rhythm_tap(9); c.pump(250)
        c.fm1_tap("SAVE"); c.pump(4000)
        self.assertEqual(len(c.card.written), 2)
        parts_slot, name, verified = c.card.written[1]
        self.assertTrue(verified)
        self.assertIn("CB Parts", name)
        with tempfile.TemporaryDirectory() as folder:
            pcm = Path(folder, "PCM")
            pcm.mkdir()
            path = pcm / name
            path.write_bytes(c.card.samples[parts_slot][1])
            result = subprocess.run(["node", str(ROOT/"tools/inspect_buddy_archive.mjs"), str(path)],
                                    capture_output=True, text=True, timeout=10, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Track 3: Resample", result.stdout)
            self.assertIn(f"slot {take_slot}, {len(wav)} bytes, CRC32 {zlib.crc32(wav):08x}", result.stdout)
            self.assertIn("their audio files and CRCs are not checked", result.stdout)
            self.assertEqual(path.read_bytes(), c.card.samples[parts_slot][1])
            def verify():
                return subprocess.run(["node", str(ROOT/"tools/inspect_buddy_archive.mjs"),
                                       "verify-takes", str(path)], capture_output=True,
                                      text=True, timeout=10, check=False)

            take = pcm / take_name
            result = verify()
            self.assertEqual(result.returncode, 1, result.stdout+result.stderr)
            self.assertIn("MISSING", result.stdout)
            take.write_bytes(wav)
            result = verify()
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            self.assertIn(f"slot {take_slot}: OK", result.stdout)
            self.assertEqual(take.read_bytes(), wav)
            # Same name and length, different PCM bytes: not a verified backup.
            altered = bytearray(wav)
            altered[-1] ^= 1
            take.write_bytes(altered)
            result = verify()
            self.assertEqual(result.returncode, 1, result.stdout+result.stderr)
            self.assertIn("CHANGED · CRC32 differs", result.stdout)
            result = subprocess.run(["node", str(ROOT/"tools/inspect_buddy_archive.mjs"),
                                     "verify-pack", str(pcm)], capture_output=True,
                                    text=True, timeout=10, check=False)
            self.assertEqual(result.returncode, 1, result.stdout+result.stderr)
            self.assertIn("CHANGED · CRC32 differs", result.stdout)
            self.assertEqual(take.read_bytes(), altered)
            self.assertEqual(path.read_bytes(), c.card.samples[parts_slot][1])
            self.assertEqual(set(pcm.iterdir()), {path, take})



if __name__ == "__main__":
    unittest.main()
