import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from tools.check_engine_pack import inspect_pack, main


class EnginePackTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.card = Path(self.temp.name) / "card"
        self.pack = self.card / "Rhythm" / "00_Test"
        self.sessions = self.pack / "sEssions"
        self.pcm = self.pack / "pCm"
        self.engines = self.card / "ENGINES"
        for folder in (self.sessions, self.pcm, self.engines):
            folder.mkdir(parents=True)
        self.candidate = self.card.parent / "formant.dse"
        self.candidate.write_bytes(b"candidate")
        self.project("00_First.NCS", 7, "07_Kick.WAV")

    def project(self, name, slot, wav):
        data = bytearray(0x29484)
        data[:4] = b"RUSE"
        data[0x28CF3] = slot
        (self.sessions / name).write_bytes(data)
        (self.pcm / wav).touch()

    def report(self):
        return "\n".join(inspect_pack(self.pack, self.candidate))

    def test_base_assignments_across_projects(self):
        self.project("01_Second.ncs", 127, "127_Long cymbal.wav")
        output = self.report()
        for item in ("Samples (no pack or card selection)", "card copy (formant.dse): absent",
                     "00_First.NCS: file slot 07 (07_Kick.WAV)",
                     "01_Second.ncs: file slot 127 (127_Long cymbal.wav)"):
            self.assertIn(item, output)

    def test_selection_precedence_and_card_engine_identity(self):
        (self.engines / "Default.CFG").write_bytes(b"FORMANT.DSE\r\n")
        self.assertIn("engine file missing", self.report())
        engine = self.engines / "Formant.DSE"
        engine.write_bytes(b"other")
        self.assertIn("engine file present", self.report())
        self.assertIn("same filename, different contents", self.report())
        engine.write_bytes(self.candidate.read_bytes())
        self.assertIn("matches candidate", self.report())
        (self.pack / "ENGINE.cfg").write_bytes(b"none\n")
        self.assertIn("Samples (ENGINE.cfg selects none)", self.report())

    def test_invalid_override_does_not_select_default(self):
        (self.engines / "default.cfg").write_text("formant.dse")
        for value in (b"../x.dse", b"default.dse", b"none\nother.dse", b"none\n" + b" " * 32):
            (self.pack / "engine.cfg").write_bytes(value)
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.report()

    def test_missing_or_ambiguous_source(self):
        (self.pcm / "07_Kick.WAV").unlink()
        with self.assertRaisesRegex(ValueError, "slot 07 has 0"):
            self.report()
        for name in ("07_A.wav", "07_B.wav"):
            (self.pcm / name).touch()
        with self.assertRaisesRegex(ValueError, "slot 07 has 2"):
            self.report()

    def test_damaged_and_empty_projects(self):
        project = self.sessions / "00_First.NCS"
        for data, error in [(b"RUSE", "size"), (bytes(0x29484), "image")]:
            project.write_bytes(data)
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                self.report()
        project.unlink()
        with self.assertRaisesRegex(ValueError, "No saved"):
            self.report()

    def test_invokes_only_offline_checker_and_propagates_result(self):
        sdk = self.card.parent / "sdk"
        (sdk / "tools").mkdir(parents=True)
        checker = sdk / "tools" / "module.py"
        checker.write_text("import sys\nfrom pathlib import Path\n"
                           "assert sys.argv[1:4] == ['card','engine-put','--check=7474']\n"
                           "assert sys.flags.isolated and sys.dont_write_bytecode\n"
                           "sys.exit(0 if Path(sys.argv[4]).read_bytes()==b'candidate' else 3)\n")
        args = [str(self.pack), str(self.candidate), "--sdk", str(sdk), "--build", "7474"]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(args), 0)
            self.candidate.write_bytes(b"other")
            self.assertEqual(main(args), 3)
