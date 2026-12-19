"""Compare the checked-in Bass WASM PCM to native-compiled identical firmware DSP."""
import base64
import ctypes
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
FAST_MATH = ROOT / "platform/fm1-base/include"


@unittest.skipUnless(sys.platform == "linux" and shutil.which("cc") and shutil.which("node")
                     and (FAST_MATH / "fastmath.h").is_file(),
                     "Needs Linux C compiler, Node, and the pinned FM-1 submodule")
class BassWasmParity(unittest.TestCase):
    def test_real_pcm_matches_native_core_for_identical_gates_and_cutoff(self):
        vector = json.loads(subprocess.check_output(
            ["node", str(ROOT / "tests/engines/bass-wasm.mjs"), "--parity"], text=True))
        frames = base64.b64decode(vector["pcm"])
        wasm = struct.unpack(f"={len(frames)//4}f", frames)
        with tempfile.TemporaryDirectory() as scratch:
            library = Path(scratch, "bass.so")
            subprocess.run(["cc", "-std=c11", "-O2", "-fPIC", "-shared", "-ffp-contract=off",
                            "-I", str(FAST_MATH), str(ROOT / "tools/bass_wasm.c"), "-o", str(library)],
                           check=True)
            core = ctypes.CDLL(str(library))
            core.bass_web_render.argtypes = [ctypes.c_uint]
            core.bass_web_render.restype = ctypes.POINTER(ctypes.c_float)
            self.assertEqual(core.bass_web_init(), 44100)
            pcm = []
            for op, *args in vector["events"]:
                if op == "render":
                    for _ in range(args[0]):
                        pcm.extend(core.bass_web_render(128)[:128])
                else:
                    call = getattr(core, "bass_web_" + op)
                    call.argtypes = [ctypes.c_uint] * len(args)
                    self.assertEqual(call(*args), 1, op)
        self.assertEqual(len(pcm), len(wasm))
        self.assertTrue(all(map(math.isfinite, pcm)))
        self.assertGreater(max(map(abs, pcm)), 0.1, "sequence must really sound")
        peak_error = max(abs(a-b) for a, b in zip(pcm, wasm))
        self.assertLessEqual(peak_error, 2e-6, f"Native versus WASM peak error: {peak_error}")
