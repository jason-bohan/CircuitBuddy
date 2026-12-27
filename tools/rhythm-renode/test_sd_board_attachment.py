"""A private card must use the Rhythm SD controller, not rewrite its stage."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import live_usb_bridge as live


class StopBeforeLaunch(Exception):
    pass


class SdBoardAttachmentTest(unittest.TestCase):
    def launch_lines(self, card_enabled, dsp_stand_in=None, extra=""):
        with tempfile.TemporaryDirectory() as workspace:
            root = Path(workspace)
            original = "sdmmc: SD.STM32FSDMMC @ sysbus 0x40012c00\n    IRQ -> nvic@49\n    DMAReceive -> dma2@3\n"
            original += extra
            (root / "panel-board.repl").write_text(original)
            panel = "spi2Idle: SPI.RhythmDspBusObserver @ spi2\n"
            (root / "rhythm-panel.repl").write_text(panel)
            image = root / "private.img"
            with image.open("wb") as output:
                output.truncate(64 << 20)
            bridge = live.LiveRhythmBridge(stage_dir=root, sd_image=image if card_enabled else None,
                                           dsp_stand_in=dsp_stand_in)
            try:
                with patch.object(live, "_is_windows", return_value=False), patch.object(
                    live.subprocess, "Popen", side_effect=StopBeforeLaunch
                ), self.assertRaises(StopBeforeLaunch):
                    bridge.start()
                temporary = Path(bridge._tmpdir.name)
                script = (temporary / "live_bridge.resc").read_text()
                self.assertEqual((root / "panel-board.repl").read_text(), original)
                self.assertEqual((root / "rhythm-panel.repl").read_text(), panel)
                stand_in = card_enabled if dsp_stand_in is None else dsp_stand_in
                if stand_in:
                    private_panel = (temporary / "dsp-panel.repl").read_text()
                    self.assertIn("spi2Idle: SPI.RhythmDspStandIn @ spi2", private_panel)
                    self.assertNotIn("RhythmDspBusObserver", private_panel)
                    self.assertIn("gpioPortD:\n    0 -> spi2Idle@0\n    9 -> spi2Idle@1", private_panel)
                    self.assertLess(script.index("RhythmDspStandIn.cs"), script.index("dsp-panel.repl"))
                    self.assertNotIn("/rhythm-panel.repl", script)
                else:
                    self.assertIn("/rhythm-panel.repl", script)
                    self.assertNotIn("RhythmDspStandIn.cs", script)
                    self.assertFalse((temporary / "dsp-panel.repl").exists())
                if card_enabled:
                    private_board = (temporary / "sd-panel-board.repl").read_text()
                    self.assertEqual(private_board.count("0x40023000"), 1)
                    if extra:
                        self.assertIn(extra, private_board)
                    else:
                        self.assertIn("crc: CRC.STM32_CRC @ sysbus 0x40023000", private_board)
                        self.assertIn("series: STM32Series.F0\n    configurablePoly: true", private_board)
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

    def test_existing_crc_is_preserved(self):
        self.launch_lines(True, extra="fileCRC: CRC.STM32_CRC @ sysbus 0x40023000\n")

    def test_no_card_keeps_original_controller(self):
        self.launch_lines(False)

    def test_card_without_sound_chip_stand_in_when_asked(self):
        self.launch_lines(True, dsp_stand_in=False)

    def test_sound_chip_stand_in_without_card_when_asked(self):
        self.launch_lines(False, dsp_stand_in=True)

    def test_card_guest_boots_past_the_card_load_unless_told(self):
        self.assertEqual(live.LiveRhythmBridge().boot_ms, live.DEFAULT_BOOT_MS)
        self.assertEqual(live.LiveRhythmBridge(sd_image="card.img").boot_ms, live.CARD_BOOT_MS)
        self.assertEqual(live.LiveRhythmBridge(sd_image="card.img", boot_ms=500).boot_ms, 500)
