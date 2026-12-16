"""Standalone 7474 flash bring-up using the owner's unmodified Renode handoff."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

from synthetic_flash import make_image
from version_proof import check_capture

APP_HASH = "726cec727bbb2c7e10b24886b8d6661d01ad82f8f55639e5d378dd6d7d2fad43"
BOARD_HASH = "0e2f47efe1194938a6b62e7e556a44070203caca949ad9c6c1ade9c9706d4307"
PROBE_HASH = "014a16d367796833007ab870ec3d11ec324cdaf2fb4deb3aac516293fe283a50"
HERE = Path(__file__).resolve().parent


def verified(path, digest, text=False):
    data = path.read_bytes()
    if text:
        data = data.replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected SHA-256 for {path}")
    return data


def add_panel_and_host(root, board, script):
    for name in ("RhythmPanelADC.cs", "rhythm-panel.repl", "usb_host_probe.py"):
        shutil.copyfile(HERE / name, root / name)
    for instance, address, wrapper, options in (
        ("dma1", "0x40026000", "dspDma", "\n    panelStream: false"),
        ("dma2", "0x40026400", "panelDma", ""),
    ):
        declaration = f"{instance}: DMA.STM32DMA @ sysbus {address}".encode()
        if board.count(declaration) != 1:
            raise ValueError(f"Missing expected {instance} registration")
        replacement = (f"{wrapper}: DMA.RhythmPanelDMA @ sysbus {address}{options}\n\n"
                       f"{instance}: DMA.STM32DMA @ {wrapper}")
        board = board.replace(declaration, replacement.encode())
    (root / "panel-board.repl").write_bytes(board)
    script = script.replace("machine LoadPlatformDescription @probe.repl",
                            "include @RhythmPanelADC.cs\nmachine LoadPlatformDescription @panel-board.repl")
    script = script.replace("machine LoadPlatformDescription @rhythm-usb.repl",
                            "machine LoadPlatformDescription @rhythm-usb.repl\n"
                            "machine LoadPlatformDescription @rhythm-panel.repl")
    setup = f"execfile({str(root / 'usb_host_probe.py')!r}); probe = RhythmUsbProbe(self.Machine)"
    script = script.replace("usb_host = self.Machine['sysbus.rhythmOtg'].ConnectUSB()", setup)
    script = script.replace("LogPeripheralAccess dma2 true", "LogPeripheralAccess panelDma true")
    # Each address below is observed after boot and is specific to the pinned build.
    # The guest alone sets the counters. Keep an empty capture useful for diagnosis.
    # Stop logging every DMA register access after the flash acceptance window.
    finish = """sysbus LogPeripheralAccess panelDma false
sysbus LogPeripheralAccess qspi false
python \"\"\"
bus = self.Machine.SystemBus
info = {"scans": int(self.Machine["sysbus.panelAdc"].Scans),
        "dma_blocks": int(self.Machine["sysbus.panelDma"].Blocks),
        "readiness": [int(bus.ReadWord(addr)) for addr in (0x2000aa32, 0x2000aaa2, 0x2000afaa)]}
with open("panel.json", "w") as output:
    json.dump(info, output)
try:
    probe.run("version-capture.json")
except ValueError as error:
    print(str(error))
\"\"\"
quit"""
    finish = finish.replace('"panel.json"', repr(str(root / "panel.json")))
    finish = finish.replace('"version-capture.json"', repr(str(root / "version-capture.json")))
    return script.replace("quit", finish)


def run(args):
    firmware = verified(args.firmware, APP_HASH)
    board = verified(args.handoff / "probe.repl", BOARD_HASH, True)
    script = verified(args.handoff / "probe.resc", PROBE_HASH, True).decode()
    # Only stage verified input and code belonging to this model in a fresh folder.
    root = args.out.resolve()
    root.mkdir(parents=True, exist_ok=False)
    (root / "rhythm.bin").write_bytes(firmware)
    (root / "probe.repl").write_bytes(board)
    if args.mode != "baseline":
        for filename in ("RhythmNor.cs", "STM32F7_QuadSPI.cs", "rhythm-dma.repl", "rhythm-qspi.repl", "rhythm-usb.repl"):
            shutil.copyfile(HERE / filename, root / filename)
        # Resolve the STM32F7 controller, its core and attached SPI chip in the
        # same platform description so Renode can resolve both local names.
        (root / "flash-board.repl").write_text((root / "rhythm-dma.repl").read_text() + "\n" +
                                              (root / "rhythm-qspi.repl").read_text())
        (root / "nor.bin").write_bytes(make_image(args.mode))
        marker = "sysbus LoadBinary @rhythm.bin"
        script = script.replace(marker, "include @RhythmNor.cs\ninclude @STM32F7_QuadSPI.cs\n"
                                "machine LoadPlatformDescription @flash-board.repl\n"
                                "machine LoadPlatformDescription @rhythm-usb.repl\n"
                                "sysbus LoadBinary @nor.bin 0x90000000\n"
                                "python \"usb_host = self.Machine['sysbus.rhythmOtg'].ConnectUSB()\"\n"
                                "sysbus LogPeripheralAccess qspi true\n"
                                "sysbus LogPeripheralAccess dma2 true\n"
                                "sysbus LogPeripheralAccess rhythmOtg true\n" + marker)
    if args.midi:
        script = add_panel_and_host(root, board, script)
    (root / "launch.resc").write_text(script, encoding="utf-8")
    log = root / "boot.log"
    with log.open("wb") as stream:
        # Keep stdin open until monitor 'quit'. An early EOF can race with
        # scripts that compile dynamic peripheral models at startup.
        with subprocess.Popen([args.renode, "--disable-xwt", "--plain", "--console", "launch.resc"],
                              cwd=root, stdin=subprocess.PIPE, stdout=stream, stderr=subprocess.STDOUT) as proc:
            try:
                code = proc.wait(timeout=900 if args.midi else 240)
            except subprocess.TimeoutExpired:
                proc.kill()
                raise
            if code:
                raise RuntimeError(f"Renode exited {code}; inspect {log}")
    trace = log.read_text(errors="replace")
    # Renode can print a log line in the middle of a monitor PC value. Keep
    # the original trace and strip timestamped lines only for parsing stdout.
    monitor = re.sub(r"\[\d{2}:\d{2}:\d{2}\.\d+\] \[\w+\] [^\n]*\n", "", trace)
    pcs = re.findall(r"^0x[0-9a-f]+\s*$", monitor, re.I | re.M)
    if "There was an error" in trace or len(pcs) != 2 or "Renode is quitting" not in monitor:
        raise ValueError(f"Incomplete monitor script; inspect {log}")
    print("Guest PC samples:", ", ".join(pc.strip() for pc in pcs))
    if args.mode != "baseline":
        reads = re.findall(r"qspi: \[cpu: [^\]]+\] ReadByte from 0x20(?: \((?:Data|unknown)\))?, returned (0x\w+)", trace)
        if [int(v,16) for v in reads[:3]] != [0xc2,0x20,0x19]:
            raise ValueError(f"Guest flash-ID read missing; inspect {log}")
        print("Guest read flash ID C2 20 19 from the QSPI data register.")
        volume = re.search(r"qspi: \[cpu: [^\]]+\] WriteUInt32 to 0x18(?: \((?:Address|unknown)\))?, value 0xD4000\b", trace)
        if volume is None:
            raise ValueError(f"Content volume read request missing; inspect {log}")
        if args.mode == "synthetic":
            data = re.findall(r"qspi: \[cpu: [^\]]+\] ReadByte from 0x20(?: \((?:Data|unknown)\))?, returned (0x\w+)", trace[volume.end():])
            if bytes(int(v, 16) for v in data[:11]) != b"\xeb\x3c\x90BUDDYSIM":
                raise ValueError(f"Content volume signature missing from guest DMA trace; inspect {log}")
            complete = re.findall(r"(?:dma2|panelDma): \[cpu: 0x80645F0\] ReadUInt32 from 0x4 \((?:unknown|HighInterruptStatus)\), returned 0x8000000\b", trace)
            if len(complete) < 5:
                raise ValueError(f"Expected five guest DMA completion interrupts; inspect {log}")
            print(f"Guest DMA read the synthetic content volume signature; {len(complete)} stream 7 completions.")
        print("Guest requested the content volume at physical NOR offset 0xD4000.")
    print("Trace:", log)
    if args.midi:
        stats = json.loads((root / "panel.json").read_text())
        if stats["readiness"] != [2, 2, 2] or stats["scans"] < 1 or stats["dma_blocks"] < 2:
            raise ValueError(f"Panel readiness failed: {stats}")
        print("Panel inputs:", stats)
        capture = json.loads((root / "version-capture.json").read_text())
        if not capture["frames"]:
            raise SystemExit(f"MIDI pending: {capture['status']}. See {root / 'version-capture.json'}")
        print(f"{check_capture(capture)} firmware-generated version reply captured.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--renode", default="renode", help="Renode 1.17.1 executable on PATH or absolute path")
    parser.add_argument("--firmware", required=True, type=Path)
    parser.add_argument("--handoff", required=True, type=Path, help="directory containing probe.repl and probe.resc")
    parser.add_argument("--out", required=True, type=Path, help="new directory for this run")
    parser.add_argument("--mode", choices=["baseline", "synthetic", "erased"], default="synthetic")
    parser.add_argument("--midi", action="store_true", help="wire panel inputs and exercise the guest USB endpoint")
    args = parser.parse_args()
    if args.midi and args.mode != "synthetic":
        parser.error("--midi requires synthetic mode")
    run(args)
