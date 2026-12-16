#!/usr/bin/env python3
"""Run the native-binary readiness checks; never report a paired pass."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rhythm-renode"))
from usb_host_probe import CableZeroSysex
from version_proof import EXPECTED_BUILD, check_capture

FM1_HASH = "11fa122712e7c89ba8bed60a1a54554be86a2440aa00f8531a922e2899099213"
RHYTHM_HASH = "726cec727bbb2c7e10b24886b8d6661d01ad82f8f55639e5d378dd6d7d2fad43"
RHYTHM_CAPTURE_HASH = "9e03ceee795b4fb085550fda04eb4bb5d22ad4176b9f4b5a6e48f8e8f8a10289"
LCD_HASH = "2ff6f85c26251ec2422f1949544f5f7e07cbee329db89b224642cb7b9c92bfef"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(cmd, cwd, env, log, timeout):
    with log.open("wb") as out:
        p = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                           stdout=out, stderr=subprocess.STDOUT, timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError(f"exit {p.returncode}; see {log.name}")
    return log.read_text(errors="replace")


def verify(path, expected):
    if sha(path) != expected:
        raise RuntimeError(f"wrong firmware SHA-256 for {path.name}")


def fm1_probe(args):
    verify(args.fwsc, FM1_HASH)
    wd = args.out / "fm1"
    (wd / "work").mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("FM1_")}
    env.update(FM1_USB_SEND="2250:f07d43426b07f7;2300:f07d43426b09f7",
               FM1_BENCH_KEYS="1800:GLO,1900:GLO^")
    log = run([args.fm1_live, "--fwsc", args.fwsc, "--midi", "none", "--usb",
               "--shot", "3500", "--lcd-only"], wd, env, wd / "boot.log", 40)
    return {
        "firmware_sha256": FM1_HASH,
        "mixer_frame_matches_reference": sha(wd / "work/lcd.ppm") == LCD_HASH,
        "usb_name_seen": "CircuitBuddy FM-1" in log,
        "mixer_status_seen": has_midi_reply(log, "07"),
        "mixer_trim_seen": has_midi_reply(log, "09"),
    }


def has_midi_reply(log, subcommand):
    # Require a device-to-host reply *after* the corresponding host query.
    # Seeing the query itself or the unsolicited trim on opening Mixer is not enough.
    pending = False
    prefix = ("f0", "7d", "43", "42", "6b", subcommand)
    expected = {"07": ("01", "01", "00", "64", "64", "00", "00"),
                "09": ("64",) * 9}[subcommand]
    for direction, payload in re.findall(r"usb (in|out):\s*([0-9a-f ]+)$", log.lower(), re.M):
        words = tuple(payload.split())
        pending = pending or (direction == "out" and words == prefix + ("f7",))
        if pending and direction == "in" and words == prefix + expected + ("f7",):
            return True
    return False


def captured_rhythm_probe(args):
    verify(args.rhythm, RHYTHM_HASH)
    raw = args.rhythm_capture.read_bytes()
    if hashlib.sha256(raw).hexdigest() != RHYTHM_CAPTURE_HASH:
        raise ValueError("Rhythm capture SHA-256 does not match the verified Renode recording")
    capture = json.loads(raw)
    exchanges = check_capture(capture)
    # Rebuild the MIDI transcript from the recorded endpoint transfers, including
    # timestamps. Each USB direction has its own cable-zero SysEx stream.
    decoders = {(">", 0x01): CableZeroSysex(), ("<", 0x81): CableZeroSysex()}
    frames = []
    for direction, when, endpoint, kind, data in capture["usb"]:
        decoder = decoders.get((direction, endpoint))
        if decoder is not None and kind == "DATA":
            for message in decoder.feed(list(bytes.fromhex(data))):
                frames.append([direction, when, bytes(message).hex()])
    if frames != capture["frames"] or any(d.partial for d in decoders.values()):
        raise ValueError("Rhythm version transcript does not match the raw USB endpoint transfers")
    wd = args.out / "rhythm"
    wd.mkdir()
    (wd / "version-capture.json").write_bytes(raw)
    return {
        "pad_or_midi_ready_verified": True,
        "readiness_source": "pinned_renode_usb_capture",
        "firmware_sha256": RHYTHM_HASH,
        "capture_sha256": RHYTHM_CAPTURE_HASH,
        "application_build": EXPECTED_BUILD,
        "version_exchanges": exchanges,
        "usb_midi_out_endpoint": 0x01,
        "usb_midi_in_endpoint": 0x81,
    }


def rhythm_probe(args):
    verify(args.rhythm, RHYTHM_HASH)
    wd = args.out / "rhythm"
    wd.mkdir()
    with args.rhythm.open("rb") as image_bytes:
        sp, reset = struct.unpack("<II", image_bytes.read(8))
    if (sp, reset) != (0x20050000, 0x08069589):
        raise RuntimeError("unexpected Rhythm application vectors")
    board = args.renode.parent / "platforms/cpus/stm32f746.repl"
    # Remove only the optional remote debugger register-name download.
    model = "\n".join(line for line in board.read_text().splitlines()
                      if not line.strip().startswith("ApplySVD ")) + "\n"
    platform = wd / "probe.repl"
    platform.write_text(model)
    image = wd / "rhythm.bin"
    shutil.copyfile(args.rhythm, image)
    script = wd / "probe.resc"
    script.write_text(f"""
mach create "Rhythm application probe"
machine LoadPlatformDescription @probe.repl
sysbus LoadBinary @rhythm.bin 0x08010000
sysbus.cpu VectorTableOffset 0x08010000
sysbus.cpu SP {sp:#x}
sysbus.cpu PC {reset:#x}
emulation RunFor "0.25"
sysbus.cpu PC
emulation RunFor "0.75"
sysbus.cpu PC
quit
""")
    home = wd / "home"
    home.mkdir()
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home))
    log = run([args.renode, "--disable-gui", "--plain", "--console", script.name],
              wd, env, wd / "boot.log", 40)
    pcs = re.findall(r"(?m)^(0x[0-9a-fA-F]+)\s*$", log)
    return {
        "firmware_sha256": RHYTHM_HASH,
        "pc_after_each_window": pcs,
        "executed_application": len(pcs) == 2 and all(
            0x08010000 <= int(pc, 16) < 0x08010000 + args.rhythm.stat().st_size for pc in pcs
        ) and pcs[0] != pcs[1],
        "external_flash_register_warnings": len(re.findall(
            r"non existing peripheral at 0xA00010[0-9A-F]{2}", log, re.IGNORECASE)),
        "pad_or_midi_ready_verified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("fm1-live", "fwsc", "rhythm", "out"):
        parser.add_argument("--" + name, required=True, type=lambda p: Path(p).resolve())
    parser.add_argument("--renode", type=lambda p: Path(p).resolve(),
                        help="Renode executable for a live Rhythm boot check")
    parser.add_argument("--rhythm-capture", type=Path,
                        help="use the recorded 7474 USB-MIDI exchange for the Rhythm check")
    args = parser.parse_args()
    if args.rhythm_capture is None and args.renode is None:
        parser.error("--renode is required for a live Rhythm boot check")
    args.out.mkdir(parents=True)
    checks = {}
    rhythm = captured_rhythm_probe if args.rhythm_capture else rhythm_probe
    for name, probe in (("fm1", fm1_probe), ("rhythm", rhythm)):
        try:
            checks[name] = probe(args)
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
            checks[name] = {"error": str(exc)}
    f = checks["fm1"]
    r = checks["rhythm"]
    fm1_passed = all(f.get(name) for name in (
        "mixer_frame_matches_reference", "usb_name_seen", "mixer_status_seen", "mixer_trim_seen"
    ))
    if not fm1_passed:
        status = "FAIL_PREFLIGHT"
    elif r.get("pad_or_midi_ready_verified"):
        status = "BLOCKED_PAIRED_PACKS"
    elif r.get("executed_application"):
        status = "BLOCKED_RHYTHM_READY"
    else:
        status = "FAIL_PREFLIGHT"
    result = dict(status=status, bridge_traffic_verified=False, checks=checks)
    report = json.dumps(result, indent=2) + "\n"
    (args.out / "result.json").write_text(report)
    print(report, end="")
    return 1 if status == "FAIL_PREFLIGHT" else 2


if __name__ == "__main__":
    raise SystemExit(main())
