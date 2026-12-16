"""Offline preflight checks for an independently recorded Rhythm exchange."""
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / "docs/evidence/rhythm-7474/version-capture.json"
spec = importlib.util.spec_from_file_location("preflight", ROOT / "tools/emulation_dashboard/preflight.py")
preflight = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preflight)
FM1_CHECKS = dict(mixer_frame_matches_reference=True, usb_name_seen=True,
                  mixer_status_seen=True, mixer_trim_seen=True)


class RhythmCapture(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.out = self.root / "run"
        self.image = self.root / "rhythm.bin"
        self.image.write_bytes(b"test firmware")
        # Only substitute the unavailable application. Exercise the production
        # capture pin, endpoint decoder and version validator on the real recording.
        image_pin = patch.object(preflight, "RHYTHM_HASH", hashlib.sha256(self.image.read_bytes()).hexdigest())
        image_pin.start()
        self.addCleanup(image_pin.stop)

    def run_preflight(self, capture=CAPTURE):
        argv = ["preflight", "--rhythm", str(self.image), "--out", str(self.out),
                "--fm1-live", str(self.root / "missing-live"), "--fwsc", str(self.root / "missing-fwsc")]
        if capture is None:
            argv.extend(["--renode", str(self.root / "renode")])
        else:
            argv.extend(["--rhythm-capture", str(capture)])
        with patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()):
            code = preflight.main()
        result = json.loads((self.out / "result.json").read_bytes())
        self.assertIs(result["bridge_traffic_verified"], False)
        return code, result

    def test_independent_device_checks_leave_paired_packs_blocked(self):
        with patch.object(preflight, "fm1_probe", return_value=FM1_CHECKS):
            code, report = self.run_preflight()
        self.assertEqual((code, report["status"]), (2, "BLOCKED_PAIRED_PACKS"))
        rhythm = report["checks"]["rhythm"]
        self.assertIs(rhythm["pad_or_midi_ready_verified"], True)
        self.assertEqual(rhythm["application_build"], 7474)
        self.assertEqual(rhythm["version_exchanges"], 1)
        self.assertEqual((rhythm["usb_midi_out_endpoint"], rhythm["usb_midi_in_endpoint"]), (1, 129))
        self.assertEqual(rhythm["readiness_source"], "pinned_renode_usb_capture")
        self.assertEqual(rhythm["capture_sha256"], hashlib.sha256(CAPTURE.read_bytes()).hexdigest())
        self.assertEqual((self.out / "rhythm/version-capture.json").read_bytes(), CAPTURE.read_bytes())
        self.assertNotIn("pc_after_each_window", rhythm)

    def test_missing_fm1_preserves_verified_rhythm(self):
        code, report = self.run_preflight()
        self.assertEqual((code, report["status"]), (1, "FAIL_PREFLIGHT"))
        self.assertIn("error", report["checks"]["fm1"])
        self.assertIs(report["checks"]["rhythm"]["pad_or_midi_ready_verified"], True)

    def test_different_raw_capture_cannot_reuse_a_valid_transcript(self):
        altered = self.root / "altered.json"
        recording = json.loads(CAPTURE.read_bytes())
        recording["usb"] = []
        altered.write_text(json.dumps(recording))
        with patch.object(preflight, "fm1_probe", return_value=FM1_CHECKS):
            code, report = self.run_preflight(altered)
        self.assertEqual((code, report["status"]), (1, "FAIL_PREFLIGHT"))
        self.assertIn("capture SHA-256", report["checks"]["rhythm"]["error"])
        self.assertFalse((self.out / "rhythm/version-capture.json").exists())

    def test_raw_endpoint_must_corroborate_version_frames_even_if_pinned(self):
        altered = self.root / "altered.json"
        recording = json.loads(CAPTURE.read_bytes())
        recording["usb"][-1][2] = 0x82
        altered.write_text(json.dumps(recording))
        with patch.object(preflight, "RHYTHM_CAPTURE_HASH", preflight.sha(altered)):
            code, report = self.run_preflight(altered)
        self.assertEqual(code, 1)
        self.assertIn("raw USB endpoint", report["checks"]["rhythm"]["error"])

    def test_verified_capture_with_wrong_firmware_fails(self):
        self.image.write_bytes(b"different firmware")
        with patch.object(preflight, "fm1_probe", return_value=FM1_CHECKS):
            code, report = self.run_preflight()
        self.assertEqual((code, report["status"]), (1, "FAIL_PREFLIGHT"))
        self.assertIn("firmware SHA-256", report["checks"]["rhythm"]["error"])
        self.assertFalse((self.out / "rhythm/version-capture.json").exists())

    def test_live_boot_only_keeps_previous_blocker(self):
        live = {"executed_application": True, "pad_or_midi_ready_verified": False}
        with patch.object(preflight, "fm1_probe", return_value=FM1_CHECKS), \
                patch.object(preflight, "rhythm_probe", return_value=live):
            code, report = self.run_preflight(None)
        self.assertEqual((code, report["status"]), (2, "BLOCKED_RHYTHM_READY"))
        self.assertEqual(report["checks"]["rhythm"], live)


if __name__ == "__main__":
    unittest.main()
