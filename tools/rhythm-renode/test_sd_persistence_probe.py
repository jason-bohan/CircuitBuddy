"""Checks for #1231's opt-in storage-only control."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from live_usb_bridge import LiveRhythmBridge, sd_attachment
import sd_persistence_probe as probe


class StorageControl(unittest.TestCase):
    def test_only_persist_to_new_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            seed = Path(folder) / "seed.img"
            seed.write_bytes(b"seed" * 128)
            self.assertIn("persistent: false", sd_attachment(seed))
            out = seed.with_name("output.img")
            board = sd_attachment(seed, out)
            self.assertIn("persistent: true", board)
            self.assertIn("output.img", board)
            self.assertNotIn("seed.img", board)
            self.assertEqual(out.read_bytes(), seed.read_bytes())
            out.write_bytes(b"changed")
            for existing in (seed, out):
                with self.assertRaises(FileExistsError):
                    sd_attachment(seed, existing)
            self.assertEqual(out.read_bytes(), b"changed")
            self.assertEqual(seed.read_bytes(), b"seed" * 128)
            with self.assertRaises(ValueError):
                LiveRhythmBridge(sd_output=out)

    def test_unclean_shutdown_invalidates_export(self):
        for result in (0, 1, subprocess.TimeoutExpired("renode", 10)):
            bridge = LiveRhythmBridge(sd_image="seed.img", sd_output="output.img")
            bridge.request = Mock()
            bridge._sock = Mock()
            proc = bridge._proc = Mock()
            proc.wait.side_effect = [result, 0]
            proc.poll.return_value = None if isinstance(result, Exception) else result
            if result == 0:
                bridge.close()
                proc.terminate.assert_not_called()
            else:
                with self.assertRaisesRegex(RuntimeError, "discard"):
                    bridge.close()
            bridge.request.assert_called_once_with({"cmd": "quit"})

    def test_warm_only_is_insufficient(self):
        def sector(renode, root, seed, output=None, *, write=False):
            if output:
                sd_attachment(seed, output)
                with output.open("r+b") as f:
                    f.seek(probe.OFFSET)
                    f.write(probe.BLOCK)
            return probe.BLOCK if write else bytes(512)

        with patch.object(probe, "read_sector", side_effect=sector):
            with self.assertRaisesRegex(RuntimeError, "Fresh process"):
                probe.probe("unused")
