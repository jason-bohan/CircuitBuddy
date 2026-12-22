"""Unit tests for dsp_trace.py on synthetic traces (no Renode, no firmware)."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dsp_trace  # noqa: E402


def byte_lines(us, data, miso=None):
    miso = miso or [0] * len(data)
    return [f"B {us} {m:02x} {r:02x}" for m, r in zip(data, miso)]


def words(*ws):
    out = []
    for w in ws:
        out += [w >> 16 & 255, w >> 8 & 255, w & 255]
    return out


class DecodeTest(unittest.TestCase):
    def test_markers_bursts_and_frames(self):
        lines = ["# header", "M 0 boot"]
        lines += byte_lines(10, words(0x80802B, 0x400000), [0, 0, 0, 0, 0, 1])
        lines += ["F 12"]
        lines += byte_lines(100, words(0x123456))
        lines += ["M 200 note on track 1", "G 201 B 18 10000"]
        lines += byte_lines(210, words(0xABCDEF, 0x000001))
        report = dsp_trace.decode_events(list(dsp_trace.parse(lines)))
        self.assertEqual([r["marker"] for r in report], ["boot", "note on track 1"])
        boot, note = report
        self.assertEqual(boot["bytes"], 9)
        self.assertEqual(boot["bursts"], 2)
        self.assertEqual(boot["sample_bursts"][0], "80802b/000000 400000/000001")
        self.assertEqual(boot["first_byte_of_burst"], {"80": 1, "12": 1})
        self.assertEqual(note["gpio"], {"PB0 reset": 1})
        self.assertEqual(note["sample_bursts"], ["abcdef/000000 000001/000000"])

    def test_time_gap_splits_bursts(self):
        lines = ["M 0 x"] + byte_lines(0, [1, 2, 3]) + byte_lines(100, [4, 5, 6])
        report = dsp_trace.decode_events(list(dsp_trace.parse(lines)))
        self.assertEqual(report[0]["bursts"], 2)

    def test_bootstrap_block_found(self):
        body = list(range(1, 1101))
        ws = [0x40, 1100, 0x0000] + body + [0x55]
        lines = ["M 0 boot"] + byte_lines(5, words(*ws))
        report = dsp_trace.decode_events(list(dsp_trace.parse(lines)))
        self.assertEqual(report[0]["bootstrap_blocks"], [{"count": 1100, "address": "0000"}])

    def test_bsrr_and_odr(self):
        events = list(dsp_trace.parse(["G 0 C 18 00000004", "G 1 C 18 00040000", "G 2 A 14 ff"]))
        self.assertEqual(dict(dsp_trace.gpio_edges(events)), {"PC2 set": 1, "PC2 reset": 1, "PA ODR write": 1})

    def test_unknown_line_rejected(self):
        with self.assertRaises(ValueError):
            list(dsp_trace.parse(["X 1 2"]))


class StageTest(unittest.TestCase):
    def test_recorder_swap(self):
        stock = (Path(__file__).resolve().parent / "rhythm-panel.repl").read_text(encoding="utf-8")
        swapped = dsp_trace.recorder_panel_repl(stock)
        self.assertIn(dsp_trace.RECORDER_SPI2, swapped)
        self.assertNotIn(dsp_trace.STOCK_SPI2, swapped)
        with self.assertRaises(ValueError):
            dsp_trace.recorder_panel_repl(swapped)

    def test_gpio_ports(self):
        self.assertEqual(dsp_trace.gpio_ports("gpioPortB: GPIOPort.STM32_GPIOPort @ sysbus <0x40020400, +0x400>\n"
                                              "gpioPortA: GPIOPort.STM32_GPIOPort @ sysbus 0x40020000\n"), "AB")
        self.assertEqual(dsp_trace.gpio_ports('using "platforms/cpus/stm32f746.repl"'), "ABCDEFGHIJK")
        self.assertEqual(dsp_trace.gpio_ports("cpu: CPU.CortexM @ sysbus"), "")

    def test_resc_uses_recorder_and_hooks(self):
        resc = dsp_trace.build_resc(Path("/stage"), Path("/out"), 1234, "AC", False)
        self.assertIn("RhythmDspRecorder.cs", resc)
        self.assertIn("@/out/rhythm-panel-recorder.repl", resc)
        self.assertIn("boot_ms=1234", resc)
        self.assertIn("SetHookBeforePeripheralWrite gpioPortC", resc)
        self.assertNotIn("gpioPortB", resc)


if __name__ == "__main__":
    unittest.main()
