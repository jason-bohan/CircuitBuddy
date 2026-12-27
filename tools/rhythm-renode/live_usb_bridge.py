"""Live 1:1 USB-MIDI bridge between Renode (Circuit Rhythm 7474.bin) and circuitbuddy_host (FM-1).

Exposes:
- LiveRhythmBridge: context-managed controller that boots Renode (/tmp/cb-renode-7474/renode)
  with 7474.bin, enumerates `rhythmOtg`, and exchanges 4-byte USB-MIDI packets 1:1 over
  TCP JSON-lines.
- run_live_rehearsal_step(bridge, prior_script, step_script, ...): runs `circuitbuddy_host`
  and pumps outgoing USBH MIDI packets to Renode 7474.bin and real Renode replies back
  into `circuitbuddy_host` via `usbh pkt` until the exchange settles.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import time

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RENODE_BIN = "/tmp/cb-renode-7474/renode"
DEFAULT_STAGE_DIR = REPO_ROOT / "build" / "rhythm-renode" / "midi-verified-4"
DEFAULT_HOST_BIN = REPO_ROOT / "firmware" / "build" / "host" / "circuitbuddy_host"
DEFAULT_BOOT_MS = 1000
# With a card and the sound-chip stand-in, the 7474 first answers USB MIDI about 7 s of guest time
# after reset (it reads the card and loads the sound chip first). Boot past that with a margin.
CARD_BOOT_MS = 8000
DEFAULT_SERVER_SCRIPT = Path(__file__).resolve().parent / "renode_usb_server.py"


def to_wsl_path(path: Path | str) -> str:
    """Convert a Windows path (e.g. C:\\repos\\...) or PosixPath to WSL /c/... path."""
    s = str(path)
    if s.startswith("/"):
        return s
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", s)
    if m:
        drive = m.group(1).lower()
        rest = m.group(2).replace("\\", "/")
        return f"/{drive}/{rest}"
    return s.replace("\\", "/")


def _is_windows() -> bool:
    import os
    return os.name == "nt"


def live_emulators_available(
    renode_bin: str = DEFAULT_RENODE_BIN,
    stage_dir: Path | str = DEFAULT_STAGE_DIR,
    host_bin: Path | str = DEFAULT_HOST_BIN,
) -> bool:
    """Return True if Renode (in WSL on Windows), 7474 stage, and circuitbuddy_host exist."""
    stage = Path(stage_dir)
    host = Path(host_bin)
    if not (stage / "rhythm.bin").is_file() or not (stage / "nor.bin").is_file() or not host.is_file():
        return False
    if _is_windows():
        res = subprocess.run(["wsl", "test", "-x", renode_bin], capture_output=True)
        return res.returncode == 0
    return Path(renode_bin).is_file()


def encode_midi_bytes_to_usb_packets(raw_bytes: bytes | list[int]) -> list[str]:
    """Encode a complete MIDI / SysEx byte stream into 4-byte USB-MIDI packets (hex strings)."""
    data = bytes(raw_bytes)
    packets: list[str] = []
    i = 0
    n = len(data)
    while i < n:
        b = data[i]
        if b == 0xF0:
            # SysEx frame: consume until 0xF7 inclusive
            end = data.find(b"\xf7", i)
            if end == -1:
                raise ValueError("unterminated SysEx message")
            frame = data[i:end + 1]
            for pos in range(0, len(frame), 3):
                chunk = frame[pos:pos + 3]
                if pos + 3 < len(frame):
                    cin = 0x04
                else:
                    cin = 0x04 + len(chunk)
                pkt = bytes([cin]) + chunk.ljust(3, b"\x00")
                packets.append(pkt.hex())
            i = end + 1
        elif 0x80 <= b <= 0xEF:
            status_hi = b & 0xF0
            cin = status_hi >> 4
            if status_hi in (0xC0, 0xD0):
                msg = data[i:i + 2]
                i += 2
            else:
                msg = data[i:i + 3]
                i += 3
            pkt = bytes([cin]) + msg.ljust(3, b"\x00")
            packets.append(pkt.hex())
        elif b >= 0xF8:
            packets.append(bytes([0x0F, b, 0x00, 0x00]).hex())
            i += 1
        else:
            i += 1
    return packets


def parse_usbh_out_packets(midi_text: str) -> list[tuple[int, str]]:
    """Parse `midi_out.txt` from circuitbuddy_host into [(ms, hex_4byte_usb_pkt), ...].

    Note: `plat_host.c` logs 3-byte chunks (`<ms> ms: B0 B1 B2 -> USBH`).
    We reconstruct the exact 4-byte USB-MIDI packets for SysEx and channel messages.
    """
    events: list[tuple[int, list[int]]] = []
    sysex_buf: list[int] = []
    sysex_ms = 0

    for line in midi_text.splitlines():
        m = re.match(r"^\s*(\d+)\s+ms:\s+([0-9A-Fa-f]{2})\s+([0-9A-Fa-f]{2})\s+([0-9A-Fa-f]{2})\s+->\s*USBH\b", line)
        if not m:
            continue
        ms = int(m.group(1))
        b0, b1, b2 = int(m.group(2), 16), int(m.group(3), 16), int(m.group(4), 16)

        if sysex_buf:
            for b in (b0, b1, b2):
                sysex_buf.append(b)
                if b == 0xF7:
                    events.append((sysex_ms, sysex_buf))
                    sysex_buf = []
                    break
            continue

        if b0 == 0xF0:
            sysex_ms = ms
            sysex_buf = [b0]
            for b in (b1, b2):
                sysex_buf.append(b)
                if b == 0xF7:
                    events.append((sysex_ms, sysex_buf))
                    sysex_buf = []
                    break
        elif 0x80 <= b0 <= 0xEF:
            status_hi = b0 & 0xF0
            if status_hi in (0xC0, 0xD0):
                events.append((ms, [b0, b1]))
            else:
                events.append((ms, [b0, b1, b2]))
        elif b0 >= 0xF8:
            events.append((ms, [b0]))

    result: list[tuple[int, str]] = []
    for ms, msg in events:
        for pkt_hex in encode_midi_bytes_to_usb_packets(msg):
            result.append((ms, pkt_hex))
    return result


def decode_usb_midi_sysex(hex_packets: list[str], partial: list[int] | None = None) -> list[list[int]]:
    """Decode a sequence of 4-byte USB-MIDI hex packets into SysEx byte lists (cable 0)."""
    messages: list[list[int]] = []
    # A large file reply can straddle two consecutive guest polls.
    if partial is None:
        partial = []
    for hp in hex_packets:
        pkt = bytes.fromhex(hp)
        if len(pkt) != 4:
            continue
        header = pkt[0]
        if header >> 4:
            continue
        cin = header & 0x0F
        if cin not in (4, 5, 6, 7):
            continue
        count = 3 if cin == 4 else cin - 4
        body = list(pkt[1:1 + count])
        partial.extend(body)
        if cin != 4:
            messages.append(partial.copy())
            partial.clear()
    return messages


# Same swap as dsp_trace.py --stand-in: the stand-in on SPI2, PD0 (command strobe) and PD9 (core 0 select) wired to it.
STOCK_DSP_SPI2 = "spi2Idle: SPI.RhythmDspBusObserver @ spi2"
DSP_STAND_IN_WIRING = "\ngpioPortD:\n    0 -> spi2Idle@0\n    9 -> spi2Idle@1\n"


def sd_attachment(seed: Path, output: Path | None = None) -> str:
    """Only allow persistence on a new, independent disposable image."""
    if not seed.is_file() or not seed.stat().st_size:
        raise ValueError("Expected a nonempty SD image file")
    path = to_wsl_path((output or seed).absolute())
    if any(c in path for c in '\r\n"'):
        raise ValueError("Invalid SD image path")
    if output is not None:
        with seed.open("rb") as source, output.open("xb") as dest:
            shutil.copyfileobj(source, dest)
    return (f'sdCard: SD.SDCard @ sdmmc\n'
            f'    imageFile: "{path}"\n'
            f'    capacity: 0x{seed.stat().st_size:x}\n'
            f'    persistent: {str(output is not None).lower()}\n')


class LiveRhythmBridge:
    """Manages a live Renode 7474.bin instance with a TCP JSON-lines USB-MIDI bridge."""

    def __init__(
        self,
        renode_bin: str = DEFAULT_RENODE_BIN,
        stage_dir: Path | str = DEFAULT_STAGE_DIR,
        server_script: Path | str = DEFAULT_SERVER_SCRIPT,
        boot_ms: int | None = None,
        startup_timeout: float = 90.0,
        sd_image: Path | str | None = None,
        itcm: bool = False,
        dsp_stand_in: bool | None = None,
        sd_output: Path | str | None = None,
    ):
        self.renode_bin = renode_bin
        self.stage_dir = Path(stage_dir)
        self.server_script = Path(server_script)
        self.boot_ms = boot_ms if boot_ms is not None else (CARD_BOOT_MS if sd_image else DEFAULT_BOOT_MS)
        self.startup_timeout = startup_timeout
        self.sd_image = Path(sd_image) if sd_image else None
        self.sd_output = Path(sd_output) if sd_output is not None else None
        if self.sd_output is not None and self.sd_image is None:
            raise ValueError("sd_output requires sd_image")
        # The stock F746 board has no ITCM RAM at 0x0 and reads ITCMCR (0xE000EF90) as 0,
        # so the 7474 host reports mod_check 3 and refuses module SDK traffic (#542).
        self.itcm = itcm
        # The stage's one-word SPI2 stub only passes the boot handshake. With a card attached the 7474 then
        # keeps resetting its sound chip and refuses file sessions (code 03), so a card run swaps in the
        # memory-backed stand-in (RhythmDspStandIn.cs, docs/RHYTHM_DSP_LINK.md) unless told otherwise.
        self.dsp_stand_in = (sd_image is not None) if dsp_stand_in is None else dsp_stand_in

        self._tmpdir: tempfile.TemporaryDirectory[str] | None = None
        self._proc: subprocess.Popen[str] | None = None
        self._log_file = None
        self._sock: socket.socket | None = None
        self._rx_buf = ""
        self.port: int | None = None
        self.enum_info: dict | None = None
        self.initial_packets: list[str] = []

    def __enter__(self) -> "LiveRhythmBridge":
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def start(self) -> dict:
        if self._proc is not None:
            raise RuntimeError("LiveRhythmBridge already started")

        self._tmpdir = tempfile.TemporaryDirectory(prefix="cb-live-renode-")
        tmp_path = Path(self._tmpdir.name)
        port_file = tmp_path / "bridge_port.json"
        resc_path = tmp_path / "live_bridge.resc"

        stage_wsl = to_wsl_path(self.stage_dir)
        server_dir_wsl = to_wsl_path(self.server_script.parent)
        server_wsl = to_wsl_path(self.server_script)
        port_file_wsl = to_wsl_path(port_file)

        board_lines = f"machine LoadPlatformDescription @{stage_wsl}/panel-board.repl\n"
        sd_lines = ""
        qspi_line = f"include @{stage_wsl}/STM32F7_QuadSPI.cs\n"
        if self.sd_image is not None:
            # flash_probe stages an unmodified board. Attach the Rhythm-specific
            # controller before the board is loaded, without editing that stage.
            board = (self.stage_dir / "panel-board.repl").read_text(encoding="utf-8")
            stock = "sdmmc: SD.STM32FSDMMC @"
            route = "    DMAReceive -> dma2@3"
            if board.count(stock) == 1 and board.count(route) == 1:
                card_board = tmp_path / "sd-panel-board.repl"
                # 7474 computes USB file checksums on the peripheral at 0x40023000.
                # Mirror Renode 1.17.1's stm32f777.repl configurable CRC instance.
                # Keep a staged device if the caller already supplies one.
                if "0x40023000" not in board.lower() and not re.search(r"(?m)^crc:", board):
                    board += ("\ncrc: CRC.STM32_CRC @ sysbus 0x40023000\n"
                              "    series: STM32Series.F0\n    configurablePoly: true\n")
                card_board.write_text(
                    board.replace(stock, "sdmmc: SD.RhythmSDMMC @", 1).replace(
                        route, "    DMAReceive -> sdDmaRequest@0\n\nsdDmaRequest: SD.RhythmSdDmaRequest @ none"
                        "\n    dma: dma2\n    sd: sdmmc", 1,
                    ), encoding="utf-8",
                )
                sd_model = Path(__file__).resolve().with_name("RhythmSDMMC.cs")
                board_lines = (
                    f"include @{stage_wsl}/STM32F7_QuadSPI.cs\n"
                    f"include @{to_wsl_path(sd_model)}\n"
                    f"machine LoadPlatformDescription @{to_wsl_path(card_board)}\n"
                )
                qspi_line = ""
            sd_repl = tmp_path / "sd.repl"
            sd_repl.write_text(sd_attachment(self.sd_image, self.sd_output), encoding="utf-8")
            sd_repl_wsl = to_wsl_path(sd_repl)
            sd_lines = f"machine LoadPlatformDescription @{sd_repl_wsl}\n"
        if self.itcm:
            itcm_repl = tmp_path / "itcm.repl"
            itcm_repl.write_text("itcm: Memory.MappedMemory @ sysbus 0x0\n    size: 0x4000\n", encoding="utf-8")
            sd_lines += (f"machine LoadPlatformDescription @{to_wsl_path(itcm_repl)}\n"
                         'sysbus SetHookAfterPeripheralRead nvic "if offset == 0xF90: value = 0x2F"\n')

        panel_line = f"machine LoadPlatformDescription @{stage_wsl}/rhythm-panel.repl\n"
        stand_in_line = ""
        if self.dsp_stand_in:
            panel = (self.stage_dir / "rhythm-panel.repl").read_text(encoding="utf-8")
            if panel.count(STOCK_DSP_SPI2) != 1:
                raise RuntimeError("rhythm-panel.repl has no single RhythmDspBusObserver on spi2 for the sound-chip stand-in")
            stand_in_panel = tmp_path / "dsp-panel.repl"
            stand_in_panel.write_text(
                panel.replace(STOCK_DSP_SPI2, "spi2Idle: SPI.RhythmDspStandIn @ spi2", 1).rstrip("\n")
                + "\n" + DSP_STAND_IN_WIRING, encoding="utf-8")
            panel_line = f"machine LoadPlatformDescription @{to_wsl_path(stand_in_panel)}\n"
            stand_in_line = f"include @{to_wsl_path(Path(__file__).resolve().with_name('RhythmDspStandIn.cs'))}\n"

        resc_content = f"""mach create "Rhythm live bridge"
include @{stage_wsl}/RhythmPanelADC.cs
{stand_in_line}{board_lines}include @{stage_wsl}/RhythmNor.cs
{qspi_line}machine LoadPlatformDescription @{stage_wsl}/flash-board.repl
machine LoadPlatformDescription @{stage_wsl}/rhythm-usb.repl
{panel_line}{sd_lines}sysbus LoadBinary @{stage_wsl}/nor.bin 0x90000000
sysbus LoadBinary @{stage_wsl}/rhythm.bin 0x08010000
sysbus.cpu VectorTableOffset 0x08010000
sysbus.cpu SP 0x20050000
sysbus.cpu PC 0x8069589
python "import sys; sys.path.insert(0, '{stage_wsl}'); sys.path.insert(0, '{server_dir_wsl}')"
python "execfile('{server_wsl}')"
python "serve_usb_bridge(self.Machine, host='127.0.0.1', port=0, port_file='{port_file_wsl}', boot_ms={self.boot_ms})"
quit
"""
        resc_path.write_text(resc_content, encoding="utf-8")
        resc_wsl = to_wsl_path(resc_path)

        if _is_windows():
            cmd = ["wsl", "bash", "-c", f"cd {stage_wsl} && {self.renode_bin} --disable-xwt --console {resc_wsl}"]
        else:
            cmd = [self.renode_bin, "--disable-xwt", "--console", resc_wsl]

        log_path = tmp_path / "renode.log"
        self._log_file = open(log_path, "w", encoding="utf-8")
        self._proc = subprocess.Popen(
            cmd,
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
            text=True,
        )

        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            if port_file.is_file():
                text = port_file.read_text(encoding="utf-8").strip()
                if text:
                    info = json.loads(text)
                    self.port = int(info["port"])
                    self.enum_info = info.get("enum")
                    self.initial_packets = info.get("initial_packets", [])
                    break
            if self._proc.poll() is not None:
                self._log_file.flush()
                out = log_path.read_text(encoding="utf-8", errors="replace")
                raise RuntimeError(f"Renode exited early (rc={self._proc.returncode}):\n{out[-2000:]}")
            time.sleep(0.1)
        else:
            self._log_file.flush()
            out = log_path.read_text(encoding="utf-8", errors="replace")
            self.close()
            raise TimeoutError(
                f"Timed out waiting for Renode live USB bridge after {self.startup_timeout}s:\n{out[-1500:]}"
            )

        self._sock = socket.create_connection(("127.0.0.1", self.port), timeout=15.0)
        return self.request({"cmd": "ping"})

    def request(self, payload: dict) -> dict:
        if self._sock is None:
            raise RuntimeError("LiveRhythmBridge is not connected")
        raw = (json.dumps(payload) + "\n").encode("utf-8")
        self._sock.sendall(raw)
        while "\n" not in self._rx_buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise RuntimeError("Renode USB bridge socket closed")
            self._rx_buf += chunk.decode("utf-8")
        line, self._rx_buf = self._rx_buf.split("\n", 1)
        resp = json.loads(line)
        if not resp.get("ok"):
            raise RuntimeError(f"Renode bridge error: {resp.get('error')}")
        return resp

    def tick(self, ms: int = 20, step_ms: int = 5) -> list[str]:
        resp = self.request({"cmd": "tick", "ms": ms, "step_ms": step_ms})
        return resp.get("in_packets", [])

    def send_usb_midi(self, packets_hex: list[str], tick_ms: int = 50, step_ms: int = 5) -> list[str]:
        resp = self.request({
            "cmd": "send_usb_midi",
            "packets": packets_hex,
            "tick_ms": tick_ms,
            "step_ms": step_ms,
        })
        return resp.get("in_packets", [])

    def close(self) -> None:
        exporting = self.sd_output is not None and self._sock is not None
        shutdown_ok = False
        if self._sock is not None:
            try:
                self.request({"cmd": "quit"})
                shutdown_ok = True
            except Exception:
                pass
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None
        if self._proc is not None:
            if exporting:
                # Let Renode dispose the persistent card after the quit RPC.
                try:
                    shutdown_ok = self._proc.wait(timeout=10) == 0 and shutdown_ok
                except subprocess.TimeoutExpired:
                    shutdown_ok = False
            if self._proc.poll() is None:
                self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except Exception:
                self._proc.kill()
                try:
                    self._proc.wait(timeout=2)
                except Exception:
                    pass
            self._proc = None
        if self._log_file is not None:
            try:
                self._log_file.close()
            except Exception:
                pass
            self._log_file = None
        if self._tmpdir is not None:
            self._tmpdir.cleanup()
            self._tmpdir = None
        if exporting and not shutdown_ok:
            raise RuntimeError("Unclean Renode shutdown; discard the SD output")


def run_circuitbuddy_host(
    script_lines: list[str],
    host_bin: Path | str = DEFAULT_HOST_BIN,
    timeout: float = 20.0,
) -> dict:
    """Run circuitbuddy_host (via WSL on Windows) and return stdout, midi_text, png_bytes, probes."""
    with tempfile.TemporaryDirectory(prefix="cb-live-host-") as tmp:
        tmp_path = Path(tmp)
        script_path = tmp_path / "rehearsal.txt"
        shot_name = "lcd.png"
        probe_lines = [
            "expect direct_connected >-1",
            "expect direct_job >-1",
            "expect cb_page >-1",
            "expect direct_slot >-1",
            "expect direct_peak >-1",
            "expect direct_title >-1",
            f"shot {shot_name}",
        ]
        script_path.write_text("\n".join([*script_lines, *probe_lines]) + "\n", encoding="utf-8")

        if _is_windows():
            host_wsl = to_wsl_path(host_bin)
            script_wsl = to_wsl_path(script_path)
            tmp_wsl = to_wsl_path(tmp_path)
            cmd = ["wsl", "bash", "-c", f"cd {tmp_wsl} && {host_wsl} {script_wsl} {tmp_wsl}"]
        else:
            cmd = [str(host_bin), str(script_path), str(tmp_path)]

        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        midi_path = tmp_path / "midi_out.txt"
        midi_text = midi_path.read_text(encoding="utf-8") if midi_path.is_file() else ""
        shot_path = tmp_path / shot_name
        png_bytes = shot_path.read_bytes() if shot_path.is_file() else None
        probes = {}
        for name, val in re.findall(r"^\s*ok (\w+) == (-?\d+)", proc.stdout, re.M):
            probes[name] = int(val)
        return {
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
            "midi_text": midi_text,
            "png_bytes": png_bytes,
            "probes": probes,
        }


def run_live_exchange(
    bridge: LiveRhythmBridge,
    base_script: list[str],
    host_bin: Path | str = DEFAULT_HOST_BIN,
    max_rounds: int = 8,
    tick_ms_per_round: int = 100,
) -> dict:
    """Closed-loop 1:1 packet exchange between circuitbuddy_host (FM-1) and Renode (Rhythm 7474).

    Runs `base_script` in `circuitbuddy_host`, forwards any new USBH packets to Renode,
    injects Renode's real USB-MIDI IN replies as `usbh pkt HHHHHHHH` into the script,
    and repeats until no new packets are produced by either side or `max_rounds` is hit.
    """
    script = list(base_script)
    sent_count = 0
    rounds = []

    for round_idx in range(1, max_rounds + 1):
        host_res = run_circuitbuddy_host(script, host_bin=host_bin)
        all_out = parse_usbh_out_packets(host_res["midi_text"])
        new_out = [pkt for _, pkt in all_out[sent_count:]]
        sent_count = len(all_out)

        if not new_out:
            rounds.append({
                "round": round_idx,
                "fm1_to_rhythm": [],
                "rhythm_to_fm1": [],
            })
            return {
                "script": script,
                "host": host_res,
                "rounds": rounds,
                "total_fm1_packets": sent_count,
            }

        in_pkts = bridge.send_usb_midi(new_out, tick_ms=tick_ms_per_round, step_ms=5)
        rounds.append({
            "round": round_idx,
            "fm1_to_rhythm": new_out,
            "rhythm_to_fm1": in_pkts,
        })

        if not in_pkts:
            return {
                "script": script,
                "host": host_res,
                "rounds": rounds,
                "total_fm1_packets": sent_count,
            }

        for hp in in_pkts:
            script.append(f"usbh pkt {hp}")
        script.append("wait 50")

    host_res = run_circuitbuddy_host(script, host_bin=host_bin)
    return {
        "script": script,
        "host": host_res,
        "rounds": rounds,
        "total_fm1_packets": sent_count,
    }
