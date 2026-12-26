"""Record and decode the Rhythm's SPI2 traffic to its DSP56724 sound chip in Renode.

    python3 tools/rhythm-renode/dsp_trace.py run --stage STAGE --out build/rhythm-renode/dsp-trace-1
    python3 tools/rhythm-renode/dsp_trace.py decode build/rhythm-renode/dsp-trace-1/trace.txt

`run` boots the stage's 7474 image with RhythmDspRecorder on SPI2, attaches USB, plays a fixed
scenario (notes on every track, velocities, mixer and FX CCs, Start/Stop) and writes trace.txt and
summary.json. `decode` splits the trace at the scenario markers and turns bytes into 24-bit frames,
bootstrap blocks and GPIO edges. See docs/RHYTHM_DSP_LINK.md.

The trace and the decoded output contain words of Novation's DSP program. Keep both in build/.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from live_usb_bridge import DEFAULT_RENODE_BIN, DEFAULT_STAGE_DIR, _is_windows, to_wsl_path  # noqa: E402

STOCK_SPI2 = "spi2Idle: SPI.RhythmDspBusObserver @ spi2"
RECORDER_SPI2 = "spi2Idle: SPI.RhythmDspRecorder @ spi2"
STAND_IN_SPI2 = "spi2Idle: SPI.RhythmDspStandIn @ spi2"
# PD0 pulses before each command frame, PD9 selects (docs/RHYTHM_DSP_LINK.md, first capture).
STAND_IN_WIRING = "\ngpioPortD:\n    0 -> spi2Idle@0\n    9 -> spi2Idle@1\n"
LINK_SPI2 = "spi2Idle: SPI.RhythmDspLink @ spi2"
# The live link also needs core 1's select (PD8) and the DSP's reset (PD6, pulsed low before every download).
LINK_WIRING = "\ngpioPortD:\n    0 -> spi2Idle@0\n    9 -> spi2Idle@1\n    8 -> spi2Idle@2\n    6 -> spi2Idle@3\n"
STOCK_SPI4 = "spi4Idle: Mocks.DummySPISlave @ spi4"
PANEL_SPI4 = "panelKeys: SPI.RhythmPanelKeys @ spi4"
PANEL_SCENARIOS = ("panelsweep", "adcsweep", "padviews")
FACTORY_CAL = "factoryCal: Analog.RhythmFactoryCal @ sysbus <0x1FF0F440, +0x10>"
STAGE_FILES = ("panel-board.repl", "flash-board.repl", "rhythm-usb.repl", "rhythm-panel.repl",
               "RhythmPanelADC.cs", "RhythmNor.cs", "STM32F7_QuadSPI.cs", "nor.bin", "rhythm.bin")


# ---- run --------------------------------------------------------------------------------------------------------

def recorder_panel_repl(stock: str, stand_in: bool = False, panel: bool = False, link: bool = False) -> str:
    """The stage's panel description with the recorder (or the memory-backed stand-in, wired to PD0 and PD9) in place
    of the one-word SPI2 stand-in, and with panel, the front-panel switches (RhythmPanelKeys) on SPI4."""
    if stock.count(STOCK_SPI2) != 1:
        raise ValueError("rhythm-panel.repl has no single RhythmDspBusObserver on spi2")
    if panel:
        if stock.count(STOCK_SPI4) != 1:
            raise ValueError("rhythm-panel.repl has no single idle SPI4 panel connector")
        stock = stock.replace(STOCK_SPI4, PANEL_SPI4, 1)
    if "RhythmFactoryCal" not in stock:   # a stage made before the calibration words were in rhythm-panel.repl
        stock = stock.rstrip("\n") + "\n" + FACTORY_CAL + "\n"
    if link:
        return stock.replace(STOCK_SPI2, LINK_SPI2, 1).rstrip("\n") + "\n" + LINK_WIRING
    if stand_in:
        return stock.replace(STOCK_SPI2, STAND_IN_SPI2, 1).rstrip("\n") + "\n" + STAND_IN_WIRING
    return stock.replace(STOCK_SPI2, RECORDER_SPI2, 1)


def gpio_ports(board: str) -> str:
    """GPIO port letters the stage's board declares (directly or through the stock F746 description)."""
    found = sorted(set(re.findall(r"^gpioPort([A-K])\s*:", board, re.M)))
    if found:
        return "".join(found)
    return "ABCDEFGHIJK" if "stm32f746.repl" in board else ""


SD_STOCK = "sdmmc: SD.STM32FSDMMC @"
SD_ROUTE = "    DMAReceive -> dma2@3"


def card_board(board: str) -> str:
    """The stage's board with the Rhythm SD controller, as live_usb_bridge.py attaches a card."""
    if board.count(SD_STOCK) != 1 or board.count(SD_ROUTE) != 1:
        raise ValueError("panel-board.repl has no single stock SD controller to replace")
    return board.replace(SD_STOCK, "sdmmc: SD.RhythmSDMMC @", 1).replace(
        SD_ROUTE, "    DMAReceive -> sdDmaRequest@0\n\nsdDmaRequest: SD.RhythmSdDmaRequest @ none"
        "\n    dma: dma2\n    sd: sdmmc", 1)


def card_repl(image: str, size: int) -> str:
    """A card that reads the image and keeps every write in memory: the image file is never changed."""
    return f'sdCard: SD.SDCard @ sdmmc\n    imageFile: "{image}"\n    capacity: 0x{size:x}\n    persistent: false\n'


def build_resc(stage: Path, out: Path, boot_ms: int, ports: str, wsl: bool, stand_in: bool = False,
               scenario: str = "default", card: bool = False, raw: bool = False, ready_every_boot: bool = False,
               dsp_words=(), sample_requests: bool = False, core_words=(), link_port: int = 0, hits=(), pots=(), peeks=(),
               knobs=(), hit_window=None, hit_r0=None, hit_code=None, watches=(), skips=()) -> str:
    p = to_wsl_path if wsl else str
    s, o, h = p(stage), p(out), p(HERE)
    model, log = ("RhythmDspStandIn.cs", "stand-in.txt") if stand_in else ("RhythmDspRecorder.cs", "trace.txt")
    if link_port:
        # the live link: the emulated DSP (rhythm-dsp --serve PORT) answers every byte; trace.txt has its answers
        model, log = "RhythmDspLink.cs", "trace.txt"
    keys = f"include @{h}/RhythmPanelKeys.cs\n" if scenario in PANEL_SCENARIOS else ""
    adc = h   # this checkout's panel models: settable levels, power-on knob defaults and the factory calibration words
    if card:
        # As live_usb_bridge.py: the QSPI model goes in before the SD controller model, once.
        board = (f"include @{s}/STM32F7_QuadSPI.cs\ninclude @{h}/RhythmSDMMC.cs\n"
                 f"machine LoadPlatformDescription @{o}/sd-panel-board.repl\n")
        sd, qspi = f"machine LoadPlatformDescription @{o}/sd.repl\n", ""
    else:
        board, sd = f"machine LoadPlatformDescription @{s}/panel-board.repl\n", ""
        qspi = f"include @{s}/STM32F7_QuadSPI.cs\n"
    raw_arg = f", raw_path='{o}/trace.txt'" if stand_in and raw else ""
    ready = "sysbus.spi2.spi2Idle ReadyAfterEveryDownload true\n" if stand_in and ready_every_boot else ""
    if stand_in and sample_requests:
        ready += "sysbus.spi2.spi2Idle AnswerSampleRequests true\n"
    for key, value in dsp_words:
        # A word only the DSP writes, preset in the stand-in (it answers reads with it until the main chip writes it).
        ready += f"sysbus.spi2.spi2Idle Poke 0x{key:06x} 0x{value:06x}\n"
    for key, value in core_words:
        # A word core 0's last program owns: answered as the emulated cores do from the third download on.
        ready += f"sysbus.spi2.spi2Idle CoreWord 0x{key:06x} 0x{value:06x}\n"
    if link_port:
        ready += f'sysbus.spi2.spi2Idle Connect "127.0.0.1" {link_port}\n'
    hooks = ""
    for port in ports:
        hooks += (f'sysbus SetHookBeforePeripheralWrite gpioPort{port} '
                  f'"if offset in (0x14, 0x18): machine[\'sysbus.spi2.spi2Idle\'].Gpio(\'{port}\', offset, value)"\n')
    return f"""mach create "Rhythm DSP trace"
include @{adc}/RhythmPanelADC.cs
include @{h}/{model}
{keys}{board}include @{s}/RhythmNor.cs
{qspi}machine LoadPlatformDescription @{s}/flash-board.repl
machine LoadPlatformDescription @{s}/rhythm-usb.repl
machine LoadPlatformDescription @{o}/rhythm-panel-recorder.repl
{sd}{ready}sysbus LoadBinary @{s}/nor.bin 0x90000000
sysbus LoadBinary @{s}/rhythm.bin 0x08010000
sysbus.cpu VectorTableOffset 0x08010000
sysbus.cpu SP 0x20050000
sysbus.cpu PC 0x8069589
{hooks}python "import sys; sys.path.insert(0, '{s}'); sys.path.insert(0, '{h}')"
python "HIT_ADDRS = {list(hits)!r}"
python "HIT_WINDOW = {hit_window!r}"
python "HIT_R0 = {hit_r0!r}"
python "HIT_CODE = {hit_code!r}"
python "WATCH_ADDR = {list(watches)!r}"
python "SKIP_ADDRS = {list(skips)!r}"
python "POT_EVENTS = {list(pots)!r}"
python "PEEK_ADDRS = {list(peeks)!r}"
python "ADC_LEVELS = {list(knobs)!r}"
python "execfile('{h}/dsp_trace_session.py')"
python "run_dsp_capture(self.Machine, '{o}/{log}', '{o}/summary.json', boot_ms={boot_ms}, scenario='{scenario}'{raw_arg})"
quit
"""


def parse_knob(text: str):
    """UNIT:RANK=START[,AFTER] -> (unit, rank, start, after or None)."""
    where, _, levels = text.partition("=")
    unit, rank = (int(v) for v in where.split(":"))
    start, _, after = levels.partition(",")
    return unit, rank, int(start), int(after) if after else None


def parse_dsp_word(text: str):
    """'0b:71d2=000001' -> (0x0b71d2, 1): a command-frame key (bank, 16-bit address) and a 24-bit value."""
    m = re.fullmatch(r"([0-9a-fA-F]{1,2}):([0-9a-fA-F]{1,4})=([0-9a-fA-F]{1,6})", text.strip())
    if not m or int(m.group(1), 16) > 0x7f:
        raise ValueError(f"expected BANK:ADDR=VALUE in hex, e.g. 0b:71d2=000001: {text!r}")
    return (int(m.group(1), 16) << 16) | int(m.group(2), 16), int(m.group(3), 16)


def run(args) -> int:
    stage, out = Path(args.stage).resolve(), Path(args.out).resolve()
    missing = [f for f in STAGE_FILES if not (stage / f).is_file()]
    if missing:
        sys.exit(f"{stage}: missing {', '.join(missing)} (make a --midi stage with flash_probe.py first)")
    if out.exists():
        sys.exit(f"{out} exists: use a new output folder")
    out.mkdir(parents=True)
    (out / "rhythm-panel-recorder.repl").write_text(
        recorder_panel_repl((stage / "rhythm-panel.repl").read_text(encoding="utf-8"), args.stand_in,
                            args.scenario in PANEL_SCENARIOS, bool(args.link)), encoding="utf-8")
    wsl = _is_windows()
    if args.card:
        image = Path(args.card).resolve()
        (out / "sd-panel-board.repl").write_text(
            card_board((stage / "panel-board.repl").read_text(encoding="utf-8")), encoding="utf-8")
        (out / "sd.repl").write_text(card_repl(to_wsl_path(image) if wsl else str(image), image.stat().st_size),
                                     encoding="utf-8")
    resc = out / "dsp_trace.resc"
    if args.link and args.stand_in:
        sys.exit("--link replaces the stand-in: give one of them")
    if args.sample_requests and not args.stand_in:
        sys.exit("--sample-requests goes with --stand-in")
    if args.dsp_word and not args.stand_in:
        sys.exit("--dsp-word goes with --stand-in")
    if args.core_word and not (args.stand_in and args.ready_every_boot):
        sys.exit("--core-word goes with --stand-in and --ready-every-boot (it counts the downloads)")
    if args.ready_every_boot and not args.stand_in:
        sys.exit("--ready-every-boot goes with --stand-in")
    if args.raw and not args.stand_in:
        sys.exit("--raw goes with --stand-in (the recorder always writes trace.txt)")
    ports = "" if args.no_gpio or (args.stand_in and not args.raw) else gpio_ports((stage / "panel-board.repl").read_text(encoding="utf-8", errors="replace"))
    hit_window = tuple(int(v) for v in args.hit_window.split(':')) if args.hit_window else None
    hit_r0 = int(args.hit_r0, 16) if args.hit_r0 else None
    resc.write_text(build_resc(stage, out, args.boot_ms, ports, wsl, args.stand_in, args.scenario,
                                bool(args.card), args.raw, args.ready_every_boot,
                                [parse_dsp_word(w) for w in args.dsp_word], args.sample_requests,
                                [parse_dsp_word(w) for w in args.core_word], args.link,
                                [int(x, 16) for x in args.hit],
                                [tuple(int(v) for v in x.split('=')) for x in args.pot],
                                [(int(x.split(':')[0], 16), int(x.split(':')[1])) for x in args.peek],
                                [parse_knob(x) for x in args.knob],
                                hit_window, hit_r0, args.hit_code,
                                [int(x, 16) for x in args.watch_write], [int(x, 16) for x in args.skip]), encoding="utf-8")
    if wsl:
        cmd = ["wsl", "bash", "-c", f"cd {to_wsl_path(stage)} && {args.renode} --disable-xwt --plain --console {to_wsl_path(resc)}"]
    else:
        cmd = [args.renode, "--disable-xwt", "--plain", "--console", str(resc)]
    with open(out / "renode.log", "w", encoding="utf-8") as log:
        # Renode's --console reads stdin; give it a pipe that stays open and empty. An inherited stdin that hit
        # end of file crashed it twice 7 minutes in (SemaphoreFullException in ConsoleIOSource, 2026-12-23).
        proc = subprocess.Popen(cmd, cwd=None if wsl else stage, stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT)
        try:
            rc = proc.wait(timeout=args.timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise
    summary = out / "summary.json"
    if not summary.is_file():
        print((out / "renode.log").read_text(encoding="utf-8", errors="replace")[-3000:])
        sys.exit(f"Renode exited {rc} without summary.json")
    s = json.loads(summary.read_text(encoding="utf-8"))
    print(json.dumps({k: s.get(k) for k in ("ms", "spi2_bytes", "spi2_recorded", "status_query_matches",
                                            "transmissions", "error")}, indent=1))
    if (out / "stand-in.txt").is_file():
        report = stand_in_report(out / "stand-in.txt")
        (out / "stand-in-report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        print(render_stand_in(report))
    if (out / "trace.txt").is_file():
        report = decode_file(out / "trace.txt")
        (out / "decoded.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        print(render(report))
    return 0 if not s.get("error") else 1


# ---- decode -----------------------------------------------------------------------------------------------------

def parse(lines):
    """Trace lines -> events: ('B', us, mosi, miso) | ('F', us) | ('G', us, port, offset, value) | ('M', us, text)."""
    for line in lines:
        if not line or line[0] == "#":
            continue
        kind, rest = line[0], line[2:].rstrip("\n")
        if kind == "B":
            us, mosi, miso = rest.split(" ")
            yield ("B", float(us), int(mosi, 16), int(miso, 16))
        elif kind == "F":
            yield ("F", float(rest))
        elif kind == "G":
            us, port, offset, value = rest.split(" ")
            yield ("G", float(us), port, int(offset, 16), int(value, 16))
        elif kind == "M":
            us, _, text = rest.partition(" ")
            yield ("M", float(us), text)
        else:
            raise ValueError(f"unknown trace line: {line!r}")


def segments(events):
    """Split the events at the markers: [(marker, start_us, [events])]."""
    out = [("(before first marker)", 0, [])]
    for e in events:
        if e[0] == "M":
            out.append((e[2], e[1], []))
        else:
            out[-1][2].append(e)
    return [s for s in out if s[2] or s[0] != "(before first marker)"]


def frames(burst):
    """A burst's MOSI and MISO bytes as 24-bit frames (a trailing partial frame is kept with its byte count)."""
    mosi = [b[2] for b in burst]
    miso = [b[3] for b in burst]
    f = []
    for i in range(0, len(mosi), 3):
        m, r = mosi[i:i + 3], miso[i:i + 3]
        f.append({"mosi": int.from_bytes(bytes(m), "big"), "miso": int.from_bytes(bytes(r), "big"), "n": len(m)})
    return f


def bootstrap_blocks(words, min_count: int = 256):
    """Spans that look like DSP56300 bootstrap loads: count, address, then count words. Returns (index, count, address).

    Every position is a candidate; the longest blocks win and blocks never overlap."""
    cands = [(words[i], i) for i in range(len(words) - 1)
             if min_count <= words[i] <= 0x10000 and words[i + 1] < 0x10000 and i + 2 + words[i] <= len(words)]
    taken, found = [], []
    for count, i in sorted(cands, key=lambda c: (-c[0], c[1])):
        end = i + 2 + count
        if all(end <= a or i >= b for a, b in taken):
            taken.append((i, end))
            found.append((i, count, words[i + 1]))
    return sorted(found)


def gpio_edges(events):
    """BSRR writes as set/reset bit lists, ODR writes as values, per port."""
    edges = collections.Counter()
    for e in events:
        if e[0] != "G":
            continue
        _, _, port, offset, value = e
        if offset == 0x18:
            for bit in range(16):
                if value >> bit & 1:
                    edges[f"P{port}{bit} set"] += 1
                if value >> (bit + 16) & 1:
                    edges[f"P{port}{bit} reset"] += 1
        else:
            edges[f"P{port} ODR write"] += 1
    return edges


def edge_tokens(e):
    """A GPIO event as edge tokens: BSRR bits as 'D0+' / 'D0-'; an ODR write as 'D=' (value unknown as edges)."""
    _, _, port, offset, value = e
    if offset != 0x18:
        return {port + "="}
    out = set()
    for bit in range(16):
        if value >> bit & 1:
            out.add(f"{port}{bit}+")
        if value >> (bit + 16) & 1:
            out.add(f"{port}{bit}-")
    return out


SELECT_PORT = "D"


def framed_bursts(events, gap_us: int = 20):
    """Transfers with the GPIO edge tokens seen since the previous one: [(tokens, burst)]. A transfer ends at a gap
    above gap_us, a marker or a port D write."""
    out, cur, last, pre = [], [], None, set()
    for e in events:
        if e[0] == "B":
            if cur and last is not None and e[1] - last > gap_us:
                out.append((pre, cur))
                cur, pre = [], set()
            cur.append(e)
            last = e[1]
        else:
            # Only the DSP lines end a transfer: port D (PD9 and PD8 select, PD0 strobe). The panel scan writes
            # ports B and E all the time, also in the middle of a bulk load.
            if cur and (e[0] != "G" or e[2] == SELECT_PORT):
                out.append((pre, cur))
                cur, last, pre = [], None, set()
            if e[0] == "G":
                pre |= edge_tokens(e)
    if cur:
        out.append((pre, cur))
    return out


def select_of(tokens):
    """The select line that went low before a transfer: 'PD9' (the core every later command goes to), 'PD8' (the
    second core, only during boot) or None."""
    for pin in ("D9", "D8"):
        if pin + "-" in tokens:
            return "P" + pin
    return None


def is_read(burst):
    """A read: a command frame with bit 23 set, then the dummy frame 40 00 00 that clocks the answer out."""
    return len(burst) == 6 and burst[0][2] & 0x80 and [b[2] for b in burst[3:]] == [0x40, 0, 0]


def find_strobe(fb):
    """The edge token that marks a command frame: present before (nearly) every read, absent before some 3-byte frames.

    Observed on 7474 (2026-12-22): PD0 pulses before every read and every write command, never before a data word."""
    reads = [pre for pre, b in fb if is_read(b)]
    singles = [pre for pre, b in fb if len(b) == 3]
    if len(reads) < 8 or not singles:
        return None
    best = None
    for tok in sorted(set().union(*reads)):
        r = sum(tok in p for p in reads) / len(reads)
        s1 = sum(tok in p for p in singles) / len(singles)
        if r >= 0.95 and s1 < 0.95 and (best is None or s1 < best[1]):
            best = (tok, s1)
    return best[0] if best else None


def operations(fb, strobe):
    """Bursts -> bus operations.

    ('R', cmd, value): a read; cmd is the 24-bit command frame, value the word on MISO in the dummy frame.
    ('W', cmd, [values]): a write command frame and the data words after it. Later data words without a command
    frame continue at the next address (the main chip skips the address frame when the address follows on).
    ('?', [frames]): frames that fit neither (no strobe information)."""
    ops, cur = [], None
    for pre, b in fb:
        fr = frames(b)
        if is_read(b):
            ops.append(("R", fr[0]["mosi"], fr[1]["miso"]))
            cur = None
            continue
        if len(b) != 3:
            ops.append(("?", [x["mosi"] for x in fr]))
            cur = None
            continue
        w = fr[0]["mosi"]
        command = strobe in pre if strobe else None
        if command is False and w == 0x400000 and ops and ops[-1][0] == "r":
            ops[-1] = ("R", ops[-1][1], fr[0]["miso"])     # a read split over two transfers
            continue
        if command and w & 0x800000:
            ops.append(("r", w))                              # a read command alone; its 40 00 00 should follow
            cur = None
            continue
        if command:
            cur = ["W", w, []]
            ops.append(cur)
        elif command is False and cur is not None:
            cur[2].append(w)
        else:
            ops.append(("?", [w]))
    return [tuple(o) if isinstance(o, list) else ("?", [o[1]]) if o[0] == "r" else o for o in ops]


def address(cmd):
    """Command frame -> 'bb:aaaa' (bb the command byte without the read bit, aaaa the low 16 address bits).

    Observed: 0b:0410.. is the note ring that Arrhythmia names X:0x30410 (shared RAM); 80:802f has bit 15 set (Y)."""
    return f"{(cmd >> 16) & 0x7F:02x}:{cmd & 0xFFFF:04x}"


def summarize_ops(ops, values=True):
    """Read counts by address, writes in order (values hidden when values=False)."""
    reads = collections.Counter()
    nonzero = collections.Counter()
    writes, unknown = [], 0
    for o in ops:
        if o[0] == "R":
            reads[address(o[1])] += 1
            if o[2]:
                nonzero[address(o[1])] += 1
        elif o[0] == "W":
            if values:
                writes.append(f"{address(o[1])} = " + " ".join(f"{v:06x}" for v in o[2]))
            else:
                writes.append(f"{address(o[1])} x{len(o[2])}")
        else:
            unknown += 1
    return {"reads": dict(reads.most_common()), "reads_nonzero": dict(nonzero), "writes": writes, "unknown": unknown}


def boot_loads(fb):
    """Yield (last burst index, select, bytes) for complete bootstrap loads.

    A recorder gap can cut even a 24-bit word. Join only under a known select
    and stop at the declared length, leaving later replay transfers untouched.
    """
    boundaries = {"D8+", "D8-", "D9+", "D9-", "D0+", "D0-", "D="}
    consumed = -1
    for start, (pre, burst) in enumerate(fb):
        if start <= consumed:
            continue
        select = select_of(pre)
        if not select and len(burst) < 30:
            continue
        data = []
        for end in range(start, len(fb)):
            edges, part = fb[end]
            if end > start and (not select or not boundaries.isdisjoint(edges)):
                break
            data.extend(part)
            if len(data) < 6:
                continue
            count, address = (word["mosi"] for word in frames(data[:6]))
            if count < 8 or address >= 0x10000:
                break
            size = 3 * (count + 2)
            if len(data) >= size:
                if len(data) == size:
                    consumed = end
                    yield end, select, data
                break


def decode_events(events, show: int = 12, hide_values=("boot",)):
    fb_all = framed_bursts(events)
    strobe = find_strobe(fb_all)
    report = []
    for marker, start, evs in segments(events):
        fb = framed_bursts(evs)
        bs = [b for _, b in fb]
        nbytes = sum(len(b) for b in bs)
        sizes = collections.Counter(len(b) for b in bs)
        first = collections.Counter()
        sample = []
        words = []
        for b in bs:
            fr = frames(b)
            words.extend(x["mosi"] for x in fr if x["n"] == 3)
            if fr:
                first[f"{fr[0]['mosi'] >> 16:02x}"] += 1
            if len(sample) < show and marker not in hide_values:
                sample.append(" ".join(f"{x['mosi']:06x}/{x['miso']:06x}" for x in fr[:6]) + (" ..." if len(fr) > 6 else ""))
        boots = []
        for _, select, data in boot_loads(fb):
            count, address = (word["mosi"] for word in frames(data[:6]))
            boots.append((0, count, address, select))
        # The unframed heuristic must not undo a chip-select boundary.
        if not boots and nbytes > 3000 and not any(select_of(pre) for pre, _ in fb):
            boots = [(i, c, a, None) for i, c, a in bootstrap_blocks(words)]
        report.append({"marker": marker, "start_us": start, "bytes": nbytes, "bursts": len(bs),
                       "burst_sizes": dict(sizes.most_common(8)), "first_byte_of_burst": dict(first.most_common(8)),
                       "bootstrap_blocks": [{"count": c, "address": f"{a:04x}", "select": sel} for _, c, a, sel in boots],
                       "gpio": dict(gpio_edges(evs).most_common(12)), "sample_bursts": sample, "strobe": strobe,
                       "ops": summarize_ops(operations(fb, strobe), values=marker not in hide_values)})
    return report


def decode_file(path: Path, show: int = 12):
    with open(path, encoding="utf-8") as handle:
        return decode_events(list(parse(handle)), show)


def render(report, show_writes: int = 40) -> str:
    out = [f"command strobe: {report[0]['strobe'] if report else None}"]
    for r in report:
        if not r["bytes"] and not r["gpio"]:
            continue
        out.append(f"== {r['marker']} @ {r['start_us'] / 1000:.1f} ms: {r['bytes']} bytes in {r['bursts']} bursts")
        out.append(f"   burst sizes {r['burst_sizes']}  first bytes {r['first_byte_of_burst']}")
        for b in r["bootstrap_blocks"]:
            out.append(f"   bootstrap block: {b['count']} words at {b['address']}" + (f" ({b['select']} low)" if b.get("select") else ""))
        if r["gpio"]:
            out.append(f"   gpio {r['gpio']}")
        ops = r.get("ops")
        if ops:
            out.append(f"   reads {ops['reads']}" + (f"  nonzero {ops['reads_nonzero']}" if ops['reads_nonzero'] else ""))
            for w in ops["writes"][:show_writes]:
                out.append(f"   W {w}")
            if len(ops["writes"]) > show_writes:
                out.append(f"   ... {len(ops['writes']) - show_writes} more writes")
            if ops["unknown"]:
                out.append(f"   unclassified frames {ops['unknown']}")
    return "\n".join(out)


# ---- stand-in log ------------------------------------------------------------------------------------------------

def stand_in_report(path: Path, hide_values=("boot",)):
    """Per marker: read counts by address (and nonzero answers), writes and note ring entries in order."""
    out, cur = [], {"marker": "(before first marker)", "reads": collections.Counter(), "writes": [], "ring": []}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("#") or not line.strip():
                continue
            _, kind, rest = line.rstrip("\n").split(" ", 2)
            if kind == "M":
                out.append(cur)
                cur = {"marker": rest, "reads": collections.Counter(), "writes": [], "ring": []}
            elif kind == "R":
                addr, value = rest.split(" ")
                cur["reads"][addr if value == "000000" else f"{addr}={value}"] += 1
            elif kind == "W":
                addr, value = rest.split(" ")
                cur["writes"].append(addr if cur["marker"] in hide_values else f"{addr}={value}")
            elif kind == "RING":
                cur["ring"].append(rest if cur["marker"] not in hide_values else rest.split(" ")[0])
            elif kind == "D":
                cur["writes"].append(f"(download {rest}: boot status answered again)")
            else:
                raise ValueError(f"unknown stand-in line: {line!r}")
    out.append(cur)
    return [dict(r, reads=dict(r["reads"].most_common())) for r in out if r["reads"] or r["writes"] or r["ring"]
            or r["marker"] != "(before first marker)"]


def render_stand_in(report, show_writes: int = 40) -> str:
    out = []
    for r in report:
        out.append(f"== {r['marker']}: {sum(r['reads'].values())} reads, {len(r['writes'])} writes, {len(r['ring'])} ring")
        if r["reads"]:
            out.append(f"   reads {r['reads']}")
        for e in r["ring"]:
            out.append(f"   RING {e}")
        for w in r["writes"][:show_writes]:
            out.append(f"   W {w}")
        if len(r["writes"]) > show_writes:
            out.append(f"   ... {len(r['writes']) - show_writes} more writes")
    return "\n".join(out)


CORE_OF_SELECT = {"PD9": 0, "PD8": 1}


def extract(events, with_transfers=False):
    """A recorder trace -> each core's bootstrap stream and core 0's later frames, as the step 5 harness reads them
    (tools/rhythm-dsp-emu). Returns ({core: [u24 words]}, [(us, is_command, word)], {core: [us of each boot word]}).

    A bootstrap load is a count, address and count words under PD9 (core 0) or PD8 (core 1). Every
    3-byte frame after the last load goes to core 0; a frame is a command when the strobe came before its transfer
    and it is the transfer's first frame."""
    fb = framed_bursts(events)
    strobe = find_strobe(fb)
    boots, times, last = {0: [], 1: []}, {0: [], 1: []}, -1
    for i, select, data in boot_loads(fb):
        if select is None:
            continue
        core = CORE_OF_SELECT[select]
        boots[core].extend(x["mosi"] for x in frames(data))
        times[core].extend(b[1] for b in data[::3])
        last = i
    after, transfers = [], []
    for pre, b in fb[last + 1:]:
        for k, x in enumerate(frames(b)):
            if x["n"] == 3:
                after.append((b[3 * k][1], k == 0 and bool(strobe) and strobe in pre, x["mosi"]))
        if b:
            # Whole transfers, any length, for the harness's --bytes (it cuts them by the SHI's word size).
            transfers.append((b[0][1], b[-1][1], bool(strobe) and strobe in pre, bytes(x[2] for x in b)))
    if with_transfers:
        return boots, after, times, transfers
    return boots, after, times


def write_extract(trace: Path, out: Path) -> str:
    with open(trace, encoding="utf-8") as handle:
        boots, after, times, transfers = extract(list(parse(handle)), with_transfers=True)
    out.mkdir(parents=True, exist_ok=True)
    lines = []
    for core, words in boots.items():
        (out / f"core{core}-boot.u24").write_bytes(b"".join(w.to_bytes(3, "big") for w in words))
        lines.append(f"core{core}-boot.u24: {len(words)} words")
        with open(out / f"core{core}-boot-times.txt", "w", encoding="utf-8") as f:
            f.write("# us of each boot word, in stream order\n")
            f.writelines(f"{us:.3f}\n" for us in times[core])
    with open(out / "core0-frames.txt", "w", encoding="utf-8") as f:
        f.write("# us c|d word (c: command frame)\n")
        for us, command, word in after:
            f.write(f"{us:.3f} {'c' if command else 'd'} {word:06x}\n")
    lines.append(f"core0-frames.txt: {len(after)} frames")
    with open(out / "core0-transfers.txt", "w", encoding="utf-8") as f:
        f.write("# us_first us_last c|d bytes (one transfer per line, for rhythm-dsp --bytes)\n")
        for us0, us1, command, data in transfers:
            f.write(f"{us0:.3f} {us1:.3f} {'c' if command else 'd'} {data.hex()}\n")
    lines.append(f"core0-transfers.txt: {len(transfers)} transfers, "
                 f"{sum(len(t[3]) for t in transfers)} bytes, {sum(len(t[3]) % 3 != 0 for t in transfers)} not whole 24-bit frames")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="boot the stage with the recorder and play the scenario")
    r.add_argument("--stage", default=str(DEFAULT_STAGE_DIR))
    r.add_argument("--out", required=True, help="new folder, keep it under build/")
    r.add_argument("--renode", default=DEFAULT_RENODE_BIN)
    r.add_argument("--boot-ms", type=int, default=6000)
    r.add_argument("--no-gpio", action="store_true", help="skip the GPIO write hooks (faster)")
    r.add_argument("--timeout", type=float, default=3600)
    r.add_argument("--scenario", choices=("default", "catalogue", "tracks", "files", "projects", "panelsweep", "adcsweep", "fileprobe", "notes", "notes8", "projnotes8", "ccnotes", "ccbisect", "cc7bisect", "cc7tracks", "cc7t4", "t4hold", "lvl7", "pitch2", "pads", "padlive", "padadc", "padviews", "pan7", "fullnotes", "notes2to8"), default="default",
                   help="catalogue: every CC on track 1, a level on every track, note numbers, program change; "
                        "tracks: level, pitch and filter on each track; files: version query and the stock file session; "
                        "projects: project loads by Program Change on channel 16, a note after each; "
                        "panelsweep: each front-panel switch bit pressed once (adds RhythmPanelKeys on SPI4); "
                        "adcsweep: each panel ADC input held high then low (this checkout's RhythmPanelADC); "
                        "fileprobe: every file-service command byte in an open session (emulator only); "
                        "notes: six short notes, for after a long boot")
    r.add_argument("--card", help="SD card image to attach, read-only (writes stay in memory)")
    r.add_argument("--stand-in", action="store_true",
                   help="use the memory-backed stand-in (RhythmDspStandIn) instead of the recorder")
    r.add_argument("--ready-every-boot", action="store_true",
                   help="with --stand-in: answer the boot status again after every bootstrap download "
                        "(RhythmDspStandIn.ReadyAfterEveryDownload; off in the live bridge)")
    r.add_argument("--sample-requests", action="store_true",
                   help="with --stand-in: answer the sample requests (0B:72F8, 0B:71D0..71D3) as the emulated cores do "
                        "(RhythmDspStandIn.AnswerSampleRequests)")
    r.add_argument("--knob", action="append", default=[], metavar="UNIT:RANK=START[,AFTER]",
                   help="hold a panel ADC input (12-bit) from power-on in place of its default, and optionally move it after the boot; "
                        "Master Volume is 1:3 (default 3072, about 192/255)")
    r.add_argument("--peek", action="append", default=[], metavar="ADDR:N",
                   help="read N bytes of main-chip memory at ADDR (hex) at the end of the boot into summary peek")
    r.add_argument("--pot", action="append", default=[], metavar="WHICH=VALUE",
                   help="diagnosis: after the boot, call the stock pot event once (0 = Master Filter, 1 = Master Volume, 0..255)")
    r.add_argument("--hit", action="append", default=[], metavar="ADDR",
                   help="count the main chip's executions of this address (hex, repeatable): summary hits")
    r.add_argument("--hit-window", metavar="FROM:TO",
                   help="with --hit: record r0..r3, the stack's code addresses and the {size, ptr} buffer r1 names for up to "
                        "24 hits between these times (ms), in place of the first 8")
    r.add_argument("--hit-r0", metavar="ADDR", help="with --hit: count and record only hits with this r0 (hex), e.g. one queue")
    r.add_argument("--hit-code", type=int, metavar="N",
                   help="with --hit: only hits whose r1 names a {size, ptr} buffer starting with byte N (a message code)")
    r.add_argument("--watch-write", action="append", default=[], metavar="ADDR",
                   help="log each write to this main-chip address (hex, repeatable) with the time, value, PC, LR and the "
                        "stack's code addresses: summary watch (up to 80)")
    r.add_argument("--skip", action="append", default=[], metavar="ADDR",
                   help="diagnosis: return from the function at this address (hex, repeatable) as soon as it is entered, "
                        "to test whether it causes something: summary skips counts each")
    r.add_argument("--link", type=int, default=0, metavar="PORT",
                   help="instead of the recorder or stand-in, link SPI2 live to the emulated DSP "
                        "(tools/rhythm-dsp-emu: rhythm-dsp --serve PORT, started first) through RhythmDspLink.cs")
    r.add_argument("--core-word", action="append", default=[], metavar="BANK:ADDR=VALUE",
                   help="a word core 0's last program owns: from the third download on the stand-in answers it with "
                        "VALUE (RhythmDspStandIn.CoreWord), as the emulated cores do")
    r.add_argument("--dsp-word", action="append", default=[], metavar="BANK:ADDR=VALUE",
                   help="with --stand-in: preset a DSP-owned word, e.g. 0b:71d2=000001 (hex, repeatable)")
    r.add_argument("--raw", action="store_true",
                   help="with --stand-in: also write trace.txt in the recorder's format, for decode and extract "
                        "(a card run needs the stand-in to keep the DSP booted)")
    d = sub.add_parser("decode", help="decode a trace.txt")
    d.add_argument("trace")
    d.add_argument("--show", type=int, default=12, help="sample bursts per segment")
    d.add_argument("--json", help="also write the report here")
    si = sub.add_parser("stand-in", help="summarize a stand-in.txt log")
    si.add_argument("log")
    ex = sub.add_parser("extract", help="write each core's boot stream and core 0's frames for tools/rhythm-dsp-emu")
    ex.add_argument("trace")
    ex.add_argument("--out", required=True, help="folder under build/: these files hold the sound program")
    a = ap.parse_args(argv)
    if a.cmd == "extract":
        print(write_extract(Path(a.trace), Path(a.out)))
        return 0
    if a.cmd == "run":
        return run(a)
    if a.cmd == "stand-in":
        print(render_stand_in(stand_in_report(Path(a.log))))
        return 0
    report = decode_file(Path(a.trace), a.show)
    if a.json:
        Path(a.json).write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(render(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
