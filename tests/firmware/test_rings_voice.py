"""Build and run the isolated native FM-1 Modal voice acceptance test."""
import pathlib
import subprocess
import tempfile
import unittest


class RingsVoiceTest(unittest.TestCase):
    def test_modal_voice(self):
        source = pathlib.Path(__file__).with_name("rings_voice_test.c")
        with tempfile.TemporaryDirectory() as out:
            binary = pathlib.Path(out) / "rings_voice"
            subprocess.run(
                ["cc", "-std=c11", "-O2", "-pedantic", "-Wall", "-Wextra", "-Werror",
                 str(source), "-lm", "-o", str(binary)],
                check=True, timeout=30,
            )
            subprocess.run([str(binary)], check=True, timeout=30)


if __name__ == "__main__":
    unittest.main()
