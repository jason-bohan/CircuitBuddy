"""Observe raw USB traffic in a disposable 7474 guest (#1231).

The default run only advances guest time. A verified scan key opts into
one guest panel press, --confirm into a second one. Phase names describe
inputs, never a SAVE result. This does not establish the active project,
edit guest RAM, or access a physical MIDI port. --read-project adds a
separate read-only file session after observation.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from emulation_dashboard.rhythm_panel_transport import PanelRhythmBridge
from live_usb_bridge import DEFAULT_RENODE_BIN, decode_usb_midi_sysex, encode_midi_bytes_to_usb_packets
from emulation_dashboard.rhythm_file_replace_probe import Files, PROJECT
from rhythm_project_format import is_project
from flash_probe import APP_HASH


def file_hash(path):
    if not path.is_file() or not path.stat().st_size:
        raise ValueError(f"Expected a nonempty file: {path}")
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate(verified_save_key, confirm, observe_ms):
    if not 1 <= observe_ms <= 60_000:
        raise ValueError("observe-ms must be 1..60000")
    if confirm and verified_save_key is None:
        raise ValueError("--confirm requires --verified-save-key")
    if verified_save_key is not None:
        position, bit = verified_save_key
        if not (0 <= position < 28 and 0 <= bit < 8):
            raise ValueError("verified panel key requires scan position 0..27 and bit 0..7")


def project_readback(guest, pack, slot):
    """A saved-file observation only. The file service checks length and CRC."""
    partial = []

    def send(message):
        packets = guest.send_usb_midi(encode_midi_bytes_to_usb_packets(message), tick_ms=20, step_ms=10)
        return decode_usb_midi_sysex(packets, partial)

    def tick():
        return decode_usb_midi_sysex(guest.tick(20, 10), partial)

    state, data = Files(send, tick).read(PROJECT, pack, slot)
    result = {"pack": pack, "slot": slot, "status": state[0]}
    if data is not None:
        if is_project(data):
            result.update(status="file-read", size=len(data), sha256=hashlib.sha256(data).hexdigest())
        else:
            result["status"] = "invalid-project"
    return result


def capture(guest, *, verified_save_key=None, confirm=False, observe_ms=2000, read_project=None):
    """Use one already-running guest. Never retry a panel request on timeout."""
    validate(verified_save_key, confirm, observe_ms)
    if read_project is not None and not (0 <= read_project[0] < 32 and 0 <= read_project[1] < 64):
        raise ValueError("expected zero-based pack 0..31 and project 0..63")
    response = guest.request({"cmd": "usb_trace"})
    cursor, start = response["cursor"], response["ms"]
    phases = [{"name": "pre-drain", "start_ms": start, "end_ms": start, "usb": response["usb"]}]

    def mark(name, duration):
        nonlocal cursor, start
        reply = guest.request({"cmd": "usb_trace", "since": cursor})
        if reply["cursor"] != cursor + len(reply["usb"]) or reply["ms"] < start or (
                duration is not None and reply["ms"] != start + duration):
            raise ValueError("discontinuous guest trace")
        phases.append({"name": name, "start_ms": start, "end_ms": reply["ms"], "usb": reply["usb"]})
        cursor, start = reply["cursor"], reply["ms"]

    def observe(name, ms):
        # Continue through empty polls, in short requests even for long windows.
        for offset in range(0, ms, 250):
            guest.request({"cmd": "tick", "ms": min(ms - offset, 250), "step_ms": 10})
        mark(name, ms)

    observe("baseline", 230)
    if verified_save_key is not None:
        for action in (("arm", "confirm") if confirm else ("arm",)):
            guest.request({"cmd": "panel_press", "keys": [list(verified_save_key)],
                           "hold_ms": 230, "after_ms": 0})
            mark(action + "-hold", 230)
            observe(action + "-release", 230)
    observe("post", observe_ms)
    readback = None
    if read_project is not None:
        readback = project_readback(guest, *read_project)
        mark("readback", None)
    return {"scope": "guest USB observations only", "readback": readback, "native_save": "unverified",
            "timebase": "guest poll time in ms, not event or commit time",
            "poll_ms": 10, "panel_key": verified_save_key, "phases": phases}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--renode", default=DEFAULT_RENODE_BIN)
    parser.add_argument("--sd-image", type=Path, help="disposable synthetic seed image")
    parser.add_argument("--sd-output", type=Path, help="new disposable guest SD copy")
    parser.add_argument("--out", type=Path, required=True, help="new local JSON file")
    parser.add_argument("--read-project", type=int, nargs=2, metavar=("PACK", "SLOT"),
                        help="read saved project after the quiet window (zero-based IDs)")
    parser.add_argument("--observe-ms", type=int, default=2000)
    parser.add_argument("--verified-save-key", type=int, nargs=2, metavar=("POSITION", "BIT"),
                        help="press this independently verified guest scan key once")
    parser.add_argument("--confirm", action="store_true", help="press the same guest key a second time")
    args = parser.parse_args(argv)
    try:
        validate(args.verified_save_key, args.confirm, args.observe_ms)
    except ValueError as exc:
        parser.error(str(exc))
    if (args.sd_output or args.verified_save_key) and not args.sd_image:
        parser.error("a panel action or --sd-output requires --sd-image")
    if args.sd_output and args.sd_output.resolve() == args.out.resolve():
        parser.error("use different paths for --sd-output and --out")
    firmware = file_hash(args.stage / "rhythm.bin")
    if firmware != APP_HASH:
        parser.error("expected the pinned 7474 rhythm.bin")
    nor = file_hash(args.stage / "nor.bin")
    seed = file_hash(args.sd_image) if args.sd_image else None
    # Reserve the output before any action. Never replace a prior run or input.
    with args.out.open("x", encoding="utf-8") as out:
        with PanelRhythmBridge(stage_dir=args.stage.resolve(), renode_bin=args.renode,
                               sd_image=args.sd_image, sd_output=args.sd_output, itcm=True,
                               startup_timeout=360) as guest:
            report = capture(guest, verified_save_key=args.verified_save_key,
                             confirm=args.confirm, observe_ms=args.observe_ms, read_project=args.read_project)
        if args.sd_image and file_hash(args.sd_image) != seed:
            raise RuntimeError("SD seed changed during capture")
        if file_hash(args.stage / "nor.bin") != nor:
            raise RuntimeError("NOR seed changed during capture")
        report["nor_seed_sha256"] = nor
        report["rhythm_sha256"] = firmware
        report["seed_sha256"] = seed
        report["output_sha256"] = file_hash(args.sd_output) if args.sd_output else None
        json.dump(report, out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
