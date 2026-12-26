"""Unit tests for dsp_trace.py on synthetic traces (no Renode, no firmware)."""
from pathlib import Path, PurePosixPath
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
        lines = ["# header", "M 0 start"]
        lines += byte_lines(10, words(0x80802B, 0x400000), [0, 0, 0, 0, 0, 1])
        lines += ["F 12"]
        lines += byte_lines(100, words(0x123456))
        lines += ["M 200 note on track 1", "G 201 B 18 10000"]
        lines += byte_lines(210, words(0xABCDEF, 0x000001))
        report = dsp_trace.decode_events(list(dsp_trace.parse(lines)))
        self.assertEqual([r["marker"] for r in report], ["start", "note on track 1"])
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
        self.assertEqual(report[0]["bootstrap_blocks"], [{"count": 1100, "address": "0000", "select": None}])

    def test_bootstrap_load_on_a_select_line(self):
        body = list(range(1, 65))
        lines = ["M 0 boot", "G 1 D 18 1000000"]                   # PD8 low: the second core
        data = byte_lines(5, words(64, 0x0000, *body))
        data.insert(40, "G 5 E 18 2")                               # a panel-scan write in the middle
        lines += data + ["G 9 D 18 100"]
        report = dsp_trace.decode_events(list(dsp_trace.parse(lines)))
        self.assertEqual(report[0]["bursts"], 1)
        self.assertEqual(report[0]["bootstrap_blocks"], [{"count": 64, "address": "0000", "select": "PD8"}])

    def test_bsrr_and_odr(self):
        events = list(dsp_trace.parse(["G 0 C 18 00000004", "G 1 C 18 00040000", "G 2 A 14 ff"]))
        self.assertEqual(dict(dsp_trace.gpio_edges(events)), {"PC2 set": 1, "PC2 reset": 1, "PA ODR write": 1})

    def test_unknown_line_rejected(self):
        with self.assertRaises(ValueError):
            list(dsp_trace.parse(["X 1 2"]))


def frame(us, word, strobe, miso=0):
    """One CS-framed transfer as the 7474 makes it: PD9 low, PD0 pulse for a command frame, bytes, PD9 high."""
    out = [f"G {us} D 18 {1 << 25:x}"]
    if strobe:
        out += [f"G {us} D 18 1", f"G {us} D 18 {1 << 16:x}"]
    out += byte_lines(us, words(*word), miso)
    out += [f"G {us + 1} D 18 {1 << 9:x}"]
    return out


class OperationsTest(unittest.TestCase):
    def trace(self):
        lines = ["M 0 note on"]
        us = 0
        for _ in range(10):                                   # the background poll: a read of 80802f
            lines += frame(us, (0x80802F, 0x400000), True)
            us += 10
        lines += frame(us, (0x000095,), True) + frame(us + 10, (0x0000FF,), False)
        lines += frame(us + 20, (0x0B0420,), True) + frame(us + 30, (0x906400,), False)
        lines += frame(us + 40, (0x000000,), False)
        lines += frame(us + 50, (0x0B07B5,), True) + frame(us + 60, (0x000009,), False)
        lines += frame(us + 70, (0x8B07B6, 0x400000), True, [0, 0, 0, 0, 0, 5])
        lines += frame(us + 80, (0x80802F,), True) + frame(us + 90, (0x400000,), False, [0, 0, 7])
        return lines

    def test_strobe_found_and_ops(self):
        events = list(dsp_trace.parse(self.trace()))
        fb = dsp_trace.framed_bursts(events)
        strobe = dsp_trace.find_strobe(fb)
        self.assertEqual(strobe, "D0+")
        ops = dsp_trace.operations(fb, strobe)
        self.assertEqual(ops[10:], [("W", 0x000095, [0xFF]), ("W", 0x0B0420, [0x906400, 0]),
                                     ("W", 0x0B07B5, [9]), ("R", 0x8B07B6, 5), ("R", 0x80802F, 7)])
        summary = dsp_trace.summarize_ops(ops)
        self.assertEqual(summary["reads"], {"00:802f": 11, "0b:07b6": 1})
        self.assertEqual(summary["reads_nonzero"], {"0b:07b6": 1, "00:802f": 1})
        self.assertEqual(summary["writes"], ["00:0095 = 0000ff", "0b:0420 = 906400 000000", "0b:07b5 = 000009"])
        self.assertEqual(dsp_trace.summarize_ops(ops, values=False)["writes"][1], "0b:0420 x2")

    def test_extract_boot_streams_and_frames(self):
        boot0, boot1 = list(range(1, 33)), list(range(100, 140))
        lines = ["M 0 boot", f"G 1 D 18 {1 << 25:x}"] + byte_lines(2, words(32, 0, *boot0)) + [f"G 3 D 18 {1 << 9:x}"]
        lines += [f"G 4 D 18 {1 << 24:x}"] + byte_lines(5, words(40, 0, *boot1)) + [f"G 6 D 18 {1 << 8:x}"]
        lines += self.trace()
        boots, after, times = dsp_trace.extract(list(dsp_trace.parse(lines)))
        self.assertEqual(boots, {0: [32, 0, *boot0], 1: [40, 0, *boot1]})
        self.assertEqual(times, {0: [2] * 34, 1: [5] * 42})
        self.assertEqual(after[:2], [(0, True, 0x80802F), (0, False, 0x400000)])
        self.assertEqual(after[20:24], [(100, True, 0x000095), (110, False, 0x0000FF),
                                        (120, True, 0x0B0420), (130, False, 0x906400)])
        self.assertEqual(len(after), 20 + 2 + 2 + 1 + 2 + 2 + 2)

    def test_extract_joins_a_load_split_after_its_count(self):
        boot1 = list(range(100, 140))
        lines = ["M 0 boot", f"G 1 D 18 {1 << 24:x}"] + byte_lines(2, words(40))
        lines += byte_lines(30, words(0, *boot1)) + [f"G 31 D 18 {1 << 8:x}"]
        boots, _, times = dsp_trace.extract(list(dsp_trace.parse(lines)))
        self.assertEqual(boots[1], [40, 0, *boot1])
        self.assertEqual(times[1], [2] + [30] * 41)

    def test_boot_spans_gaps_inside_words_and_preserves_replay(self):
        block = [8, 0x1234, *range(8)]
        data = words(*block)
        lines = ["M 0 boot", "G 1 D 18 2000000"] + byte_lines(2, data[:2])
        lines += byte_lines(30, data[2:10]) + byte_lines(60, data[10:])
        lines += ["G 61 D 18 200", "M 70 play"] + byte_lines(80, words(0x123456))
        events = list(dsp_trace.parse(lines))
        boots, after, times, transfers = dsp_trace.extract(events, with_transfers=True)
        self.assertEqual(boots, {0: block, 1: []})
        self.assertEqual(times[0], [2, 30, 30, 30] + [60] * 6)
        self.assertEqual(after, [(80, False, 0x123456)])
        self.assertEqual(transfers, [(80, 80, False, bytes(words(0x123456)))])
        self.assertEqual(dsp_trace.decode_events(events)[0]["bootstrap_blocks"],
                         [{"count": 8, "address": "1234", "select": "PD9"}])

    def test_split_payload_is_not_decoded_as_another_load(self):
        lines = ["M 0 boot", "G 1 D 18 2000000"] + byte_lines(2, words(10, 0))
        lines += byte_lines(30, words(8, 0, *range(8)))
        report = dsp_trace.decode_events(list(dsp_trace.parse(lines)))
        self.assertEqual(report[0]["bootstrap_blocks"], [{"count": 10, "address": "0000", "select": "PD9"}])

    def test_split_load_cannot_cross_select_release_or_command_strobe(self):
        for edge in ("100", "2000000", "1", "10000"):
            with self.subTest(edge=edge):
                lines = ["M 0 boot", "G 1 D 18 1000000"] + byte_lines(2, words(8))
                lines += [f"G 3 D 18 {edge}"] + byte_lines(4, words(0, *range(8)))
                boots, after, _ = dsp_trace.extract(list(dsp_trace.parse(lines)))
                self.assertEqual(boots, {0: [], 1: []})
                self.assertEqual(len(after), 10)

    def test_large_truncated_load_does_not_trigger_unframed_fallback(self):
        lines = ["M 0 boot", "G 1 D 18 1000000"] + byte_lines(2, words(1100, 0, *range(500)))
        lines += ["G 3 D 18 100"] + byte_lines(4, words(*range(500, 1100)))
        report = dsp_trace.decode_events(list(dsp_trace.parse(lines)))
        self.assertEqual(report[0]["bootstrap_blocks"], [])

    def test_boot_values_hidden(self):
        lines = [l.replace("M 0 note on", "M 0 boot") for l in self.trace()]
        report = dsp_trace.decode_events(list(dsp_trace.parse(lines)))
        self.assertEqual(report[0]["sample_bursts"], [])
        self.assertTrue(all("=" not in w for w in report[0]["ops"]["writes"]))

    def test_no_gpio_leaves_frames_unclassified(self):
        lines = ["M 0 x"] + byte_lines(0, words(0x0B0420)) + byte_lines(100, words(0x906400))
        ops = dsp_trace.operations(dsp_trace.framed_bursts(list(dsp_trace.parse(lines))), None)
        self.assertEqual(ops, [("?", [0x0B0420]), ("?", [0x906400])])


class StageTest(unittest.TestCase):
    def test_recorder_swap(self):
        stock = (Path(__file__).resolve().parent / "rhythm-panel.repl").read_text(encoding="utf-8")
        swapped = dsp_trace.recorder_panel_repl(stock)
        self.assertIn(dsp_trace.RECORDER_SPI2, swapped)
        self.assertNotIn(dsp_trace.STOCK_SPI2, swapped)
        with self.assertRaises(ValueError):
            dsp_trace.recorder_panel_repl(swapped)

    def test_stand_in_swap_and_wiring(self):
        stock = (Path(__file__).resolve().parent / "rhythm-panel.repl").read_text(encoding="utf-8")
        swapped = dsp_trace.recorder_panel_repl(stock, stand_in=True)
        self.assertIn(dsp_trace.STAND_IN_SPI2, swapped)
        self.assertTrue(swapped.endswith("gpioPortD:\n    0 -> spi2Idle@0\n    9 -> spi2Idle@1\n"))
        resc = dsp_trace.build_resc(PurePosixPath("/stage"), PurePosixPath("/out"), 10, "", False, stand_in=True)
        self.assertIn("RhythmDspStandIn.cs", resc)
        self.assertIn("/out/stand-in.txt", resc)
        self.assertIn("scenario='default'", resc)
        self.assertIn("scenario='catalogue'", dsp_trace.build_resc(PurePosixPath("/s"), PurePosixPath("/o"), 1, "", False,
                                                                 True, "catalogue"))

    def test_stand_in_report(self):
        import tempfile
        log = "\n".join(["# v1", "0 M boot", "1 W 0b:0410 123456", "2 R 00:802b 000001", "3 M note on track 1",
                         "4 R 00:802f 000000", "5 R 00:802f 000000", "6 W 0b:0420 906400", "7 RING 8 906400 000000"])
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "stand-in.txt"
            path.write_text(log + "\n", encoding="utf-8")
            report = dsp_trace.stand_in_report(path)
        boot, note = report
        self.assertEqual(boot["writes"], ["0b:0410"])
        self.assertEqual(boot["reads"], {"00:802b=000001": 1})
        self.assertEqual(note["reads"], {"00:802f": 2})
        self.assertEqual(note["writes"], ["0b:0420=906400"])
        self.assertEqual(note["ring"], ["8 906400 000000"])
        self.assertIn("RING 8 906400 000000", dsp_trace.render_stand_in(report))

    def test_card_wiring(self):
        board = ("sdmmc: SD.STM32FSDMMC @ sysbus 0x40012C00\n    DMAReceive -> dma2@3\n")
        swapped = dsp_trace.card_board(board)
        self.assertIn("sdmmc: SD.RhythmSDMMC @", swapped)
        self.assertIn("sdDmaRequest: SD.RhythmSdDmaRequest @ none", swapped)
        with self.assertRaises(ValueError):
            dsp_trace.card_board(swapped)
        self.assertIn("persistent: false", dsp_trace.card_repl("/c/card.img", 0x4000000))
        resc = dsp_trace.build_resc(PurePosixPath("/s"), PurePosixPath("/o"), 1, "", False, True, "files", card=True)
        self.assertIn("@/o/sd-panel-board.repl", resc)
        self.assertIn("@/o/sd.repl", resc)
        self.assertNotIn("@/s/panel-board.repl", resc)

    def test_gpio_ports(self):
        self.assertEqual(dsp_trace.gpio_ports("gpioPortB: GPIOPort.STM32_GPIOPort @ sysbus <0x40020400, +0x400>\n"
                                              "gpioPortA: GPIOPort.STM32_GPIOPort @ sysbus 0x40020000\n"), "AB")
        self.assertEqual(dsp_trace.gpio_ports('using "platforms/cpus/stm32f746.repl"'), "ABCDEFGHIJK")
        self.assertEqual(dsp_trace.gpio_ports("cpu: CPU.CortexM @ sysbus"), "")

    def test_resc_uses_recorder_and_hooks(self):
        resc = dsp_trace.build_resc(PurePosixPath("/stage"), PurePosixPath("/out"), 1234, "AC", False)
        self.assertIn("RhythmDspRecorder.cs", resc)
        self.assertIn("@/out/rhythm-panel-recorder.repl", resc)
        self.assertIn("boot_ms=1234", resc)
        self.assertIn("SetHookBeforePeripheralWrite gpioPortC", resc)
        self.assertNotIn("gpioPortB", resc)

    def test_stand_in_raw_trace(self):
        resc = dsp_trace.build_resc(PurePosixPath("/stage"), PurePosixPath("/out"), 1, "D", False, stand_in=True, raw=True)
        self.assertIn("RhythmDspStandIn.cs", resc)
        self.assertIn("'/out/stand-in.txt'", resc)
        self.assertIn("raw_path='/out/trace.txt'", resc)
        self.assertIn("SetHookBeforePeripheralWrite gpioPortD", resc)
        plain = dsp_trace.build_resc(PurePosixPath("/stage"), PurePosixPath("/out"), 1, "", False, stand_in=True)
        self.assertNotIn("raw_path", plain)


class SessionTest(unittest.TestCase):
    def test_sysex_packets_and_scenarios(self):
        import types
        sys.modules.setdefault("renode_usb_server", types.SimpleNamespace(LiveRhythmUsbServer=object))
        import dsp_trace_session as s
        self.assertEqual(s.sysex_packets([0xF0, 0, 0x20, 0x29, 0, 0x70, 0xF7]), ["04f00020", "04290070", "05f70000"])
        self.assertEqual(s.sysex_packets(s.FILE_PREFIX + [0x40, 0xF7]), ["04f00020", "04290163", "070340f7"])
        self.assertEqual(s.sysex_packets([0xF0, 0x7E, 0xF7]), ["07f07ef7"])
        for name, make in s.SCENARIOS.items():
            steps = make()
            self.assertTrue(steps, name)
            kinds = ("tick", "midi", "panel", "adc", "pad", "padadc") if name in s.PANEL_SCENARIOS else ("tick", "midi", "pad", "padadc")
            self.assertTrue(all(kind in kinds for _, kind, _ in steps), name)
        import dsp_trace as t
        self.assertEqual(set(t.PANEL_SCENARIOS), set(s.PANEL_SCENARIOS))
        stock = "spi2Idle: SPI.RhythmDspBusObserver @ spi2\nspi4Idle: Mocks.DummySPISlave @ spi4\n"
        self.assertNotIn("panelKeys", t.recorder_panel_repl(stock, True))
        self.assertIn("panelKeys: SPI.RhythmPanelKeys @ spi4", t.recorder_panel_repl(stock, True, True))
        self.assertEqual(t.parse_dsp_word("0b:71d2=000001"), (0x0B71D2, 1))
        with self.assertRaises(ValueError):
            t.parse_dsp_word("0b:71d2")
        resc = t.build_resc(Path("/s"), Path("/o"), 100, "", False, True, "default", False, False, True,
                            [(0x0B71D2, 1)])
        self.assertIn("ReadyAfterEveryDownload true", resc)
        self.assertIn("Poke 0x0b71d2 0x000001", resc)

    def test_link_wires_both_selects_and_the_reset(self):
        import dsp_trace as t
        stock = "spi2Idle: SPI.RhythmDspBusObserver @ spi2\n"
        repl = t.recorder_panel_repl(stock, link=True)
        self.assertIn("SPI.RhythmDspLink @ spi2", repl)
        for wire in ("0 -> spi2Idle@0", "9 -> spi2Idle@1", "8 -> spi2Idle@2", "6 -> spi2Idle@3"):
            self.assertIn(wire, repl)
        resc = t.build_resc(Path("/s"), Path("/o"), 100, "D", False, link_port=4747)
        self.assertIn("/RhythmDspLink.cs", resc)
        self.assertIn('Connect "127.0.0.1" 4747', resc)

    def test_core_word_goes_into_the_script(self):
        import dsp_trace as t
        resc = t.build_resc(Path("/s"), Path("/o"), 100, "B", False, stand_in=True, ready_every_boot=True,
                            core_words=[t.parse_dsp_word("0b:0111=000000")])
        self.assertIn("CoreWord 0x0b0111 0x000000", resc)
        self.assertNotIn("CoreWord", t.build_resc(Path("/s"), Path("/o"), 100, "B", False, stand_in=True))
        self.assertNotIn("ReadyAfterEveryDownload", t.build_resc(Path("/s"), Path("/o"), 100, "", False, True))


class StandInRenodeTest(unittest.TestCase):
    """Runs dsp-standin-test.resc when Renode is available (CB_RENODE or renode on PATH); needs no firmware."""

    def test_stand_in_in_renode(self):
        import os
        import shutil
        import subprocess
        renode = os.environ.get("CB_RENODE") or shutil.which("renode")
        if not renode:
            self.skipTest("Renode not available (set CB_RENODE)")
        here = Path(__file__).resolve().parent
        out = subprocess.run([renode, "--disable-xwt", "--plain", "--console", "dsp-standin-test.resc"], cwd=here,
                             capture_output=True, text=True, timeout=300).stdout
        self.assertIn("DSP_STANDIN_TEST PASS", out, out[-2000:])


class LinkRenodeTest(unittest.TestCase):
    """Runs dsp-link-test.resc against dsp_link_server.LinkServer when Renode is available; needs no firmware."""

    def test_link_in_renode(self):
        import os
        import shutil
        import subprocess
        from dsp_link_server import LinkServer
        renode = os.environ.get("CB_RENODE") or shutil.which("renode")
        if not renode:
            self.skipTest("Renode not available (set CB_RENODE)")
        here = Path(__file__).resolve().parent
        server = LinkServer()
        out = subprocess.run([renode, "--disable-xwt", "--plain", "--console", "-e", "$port=%d" % server.port,
                              "-e", "include @dsp-link-test.resc"], cwd=here, capture_output=True, text=True,
                             timeout=300).stdout
        self.assertIn("DSP_LINK_TEST PASS", out, out[-2000:])
        server.thread.join(10)
        kinds = [e[0] for e in server.events]
        self.assertEqual(kinds[0], "H")
        self.assertEqual([e[2] for e in server.events if e[0] == "B"], [0x80, 0x80, 0x2B, 0x00])
        pins = [(e[2], e[3]) for e in server.events if e[0] == "P"]
        self.assertIn((0, 1), pins)            # strobe up
        self.assertIn((1, 0), pins)            # core 0 selected
        times = [e[1] for e in server.events]
        self.assertEqual(times, sorted(times))
        ticks = [e[1] for e in server.events if e[0] == "T"]
        self.assertGreaterEqual(len(ticks), 15)            # the idle tick while SPI2 is quiet
        self.assertTrue(all(400000 <= b - a <= 600000 for a, b in zip(ticks, ticks[1:])), ticks[:5])
        # the strobe pulse comes before the first byte, the select before it too
        first_byte = kinds.index("B")
        self.assertLess(server.events.index(next(e for e in server.events if e[0] == "P" and e[2] == 1 and e[3] == 0)), first_byte)


if __name__ == "__main__":
    unittest.main()
