"""A private card must use the Rhythm SD controller, not rewrite its stage."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import live_usb_bridge as live


class StopBeforeLaunch(Exception):
    pass


class SdBoardAttachmentTest(unittest.TestCase):
    def launch_lines(self, card_enabled):
        with tempfile.TemporaryDirectory() as workspace:
            root = Path(workspace)
            original = "sdmmc: SD.STM32FSDMMC @ sysbus 0x40012c00\n    IRQ -> nvic@49\n    DMAReceive -> dma2@3\n"
            (root / "panel-board.repl").write_text(original)
            image = root / "private.img"
            with image.open("wb") as output:
                output.truncate(64 << 20)
            bridge = live.LiveRhythmBridge(stage_dir=root, sd_image=image if card_enabled else None)
            try:
                with patch.object(live, "_is_windows", return_value=False), patch.object(
                    live.subprocess, "Popen", side_effect=StopBeforeLaunch
                ), self.assertRaises(StopBeforeLaunch):
                    bridge.start()
                temporary = Path(bridge._tmpdir.name)
                script = (temporary / "live_bridge.resc").read_text()
                self.assertEqual((root / "panel-board.repl").read_text(), original)
                if card_enabled:
                    private_board = (temporary / "sd-panel-board.repl").read_text()
                    self.assertIn("SD.RhythmSDMMC", private_board)
                    self.assertIn("DMAReceive -> sdDmaRequest@0", private_board)
                    self.assertIn("sdDmaRequest: SD.RhythmSdDmaRequest", private_board)
                    self.assertIn("    dma: dma2\n    sd: sdmmc", private_board)
                    self.assertNotIn("DMAReceive -> dma2@3", private_board)
                    self.assertEqual(script.count("STM32F7_QuadSPI.cs"), 1)
                    self.assertLess(script.index("STM32F7_QuadSPI.cs"), script.index("sd-panel-board.repl"))
                    self.assertLess(script.index("RhythmSDMMC.cs"), script.index("sd-panel-board.repl"))
                    self.assertLess(script.index("sd-panel-board.repl"), script.index("sd.repl"))
                    self.assertIn("persistent: false", (temporary / "sd.repl").read_text())
                else:
                    self.assertIn("/panel-board.repl", script)
                    self.assertNotIn("RhythmSDMMC.cs", script)
                    self.assertFalse((temporary / "sd.repl").exists())
            finally:
                bridge.close()

    def test_existing_stage_is_unchanged_when_card_uses_rhythm_controller(self):
        self.launch_lines(True)

    def test_no_card_keeps_original_controller(self):
        self.launch_lines(False)
