# SPDX-License-Identifier: MPL-2.0
"""Reduce test-hub or Renode traffic to a bounded, content-free dock report."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys


FILE = bytes.fromhex("f0 00 20 29 01 63 03")
OUT = "F->R"
IN = "R->F"
TRUNCATE_AT = 256
MAX_INPUT = 32 * 1024 * 1024
TRANSPORT = {250: "start", 251: "continue", 252: "stop"}
OBJECTS = {2: "packs", 3: "projects", 5: "samples"}
REPLIES = {1: "FILE_HEADER", 2: "FILE_DATA", 3: "FILE_CRC", 4: "FILE_ACK",
           5: "FILE_RESULT", 11: "DIRECTORY_COUNT", 12: "DIRECTORY_ENTRY"}


def _file_event(direction, message):
    op = message[7]
    if direction == IN:
        if op == 5:
            return "FILE_RESULT", "refused" if len(message) != 21 else f"refused-{message[19]:02X}"
        return REPLIES.get(op, "FILE_UNKNOWN"), None
    if op in (64, 65) and len(message) == 9:
        return ("FILE_BEGIN" if op == 64 else "FILE_END"), None
    if op == 11 and len(message) in (10, 12):
        return "DIRECTORY", OBJECTS.get(message[8], "other")
    if op == 1 and len(message) == 21 and message[19] == 2:
        return "FILE_READ", OBJECTS.get(message[16], "other")
    if op == 1 and len(message) >= 21 and message[19] == 1:
        return "FILE_WRITE", "open"
    if op in (2, 3, 7):
        return "FILE_WRITE", {2: "data", 3: "crc", 7: "name"}[op]
    return "FILE_UNKNOWN", None


def _classify(direction, message):
    status = message[0]
    if status in TRANSPORT:
        return "TRANSPORT", TRANSPORT[status]
    if status == 0xCF:
        return "PROJECT", "queued" if message[1] >= 64 else "immediate"
    if direction == IN and status == 0xAB:
        if message[1] in (124, 125):
            return "BP_MASK", "multiple"
        if message[1] == 126 and 80 <= message[2] <= 88:
            return "BP_MASK", "single" if message[2] > 80 else "closed"
    if message.startswith(FILE):
        if len(message) < 9:
            raise ValueError("Incomplete file command")
        return _file_event(direction, message)
    # Count performance traffic without keeping a note sequence or knob values.
    if status == 248:
        return "clock", None
    if status & 0xF0 in (0x80, 0x90):
        return "note_on" if status >= 0x90 and message[2] else "note_off", None
    if status & 0xF0 == 0xB0:
        return "cc", None
    return "other", None


def summarize(messages, *, ready=None):
    """Accept Chain.hub_log triples. Only the compiled host can supply bp_ready."""
    if ready is not None and (type(ready) is not int or ready not in (0, 1, 2)):
        raise ValueError("Invalid readiness probe")
    events = []
    counts = Counter()
    dropped = 0
    previous = -1
    origin = None
    for index, (ms, direction, raw) in enumerate(messages):
        if index >= 262144 or type(ms) is not int or ms < 0 or ms < previous or direction not in (IN, OUT):
            raise ValueError("Invalid or excessive dock log")
        if not isinstance(raw, (list, tuple, bytes, bytearray)) or not 1 <= len(raw) <= 65536:
            raise ValueError("Invalid MIDI frame size")
        message = bytes(raw)
        status = message[0]
        if status == 240:
            if message[-1] != 247 or any(b >= 128 for b in message[1:-1]):
                raise ValueError("Malformed SysEx")
        elif status < 128 or any(b >= 128 for b in message[1:]) or (
                status < 240 and len(message) != (2 if status >> 4 in (12, 13) else 3)):
            raise ValueError("Malformed MIDI message")
        if origin is None:
            origin = ms
        previous = ms
        event, detail = _classify(direction, message)
        counts[f"{direction} {event}"] += 1
        if event.islower():
            continue
        if len(events) == TRUNCATE_AT:
            dropped += 1
            continue
        row = {"ms": ms - origin, "direction": direction, "event": event}
        if detail is not None:
            row["detail"] = detail
        events.append(row)
    return {"format": "dock-reference-v1", "events": events, "dropped": dropped,
            "counts": dict(counts), "bp_ready": ready}


def compare(reference, observed):
    """Compare file operations in order without equating the two instruments' clocks."""
    for report in (reference, observed):
        if report.get("format") != "dock-reference-v1" or report.get("dropped") != 0:
            return {"result": "inconclusive", "reason": "incomplete report"}
        if report["counts"].get("F->R FILE_WRITE"):
            return {"result": "inconclusive", "reason": "write traffic observed"}
        if report["counts"].get("F->R FILE_UNKNOWN") or report["counts"].get("R->F FILE_UNKNOWN"):
            return {"result": "inconclusive", "reason": "unknown file operation"}

    def operations(report):
        return [(e["direction"], e["event"], e.get("detail")) for e in report["events"]
                if e["event"].startswith(("DIRECTORY", "FILE_"))]

    expected, actual = operations(reference), operations(observed)
    if not expected or not actual:
        return {"result": "inconclusive", "reason": "no file exchange"}
    if expected[0][:2] != (OUT, "FILE_BEGIN") or actual[0][:2] != (OUT, "FILE_BEGIN"):
        return {"result": "inconclusive", "reason": "missing session start"}
    for index, (left, right) in enumerate(zip(expected, actual)):
        if left != right:
            # Only known labels may be quoted from a user-supplied report.
            known = {*REPLIES.values(), "FILE_BEGIN", "FILE_READ", "DIRECTORY", "FILE_END"}
            return {"result": "different", "first_difference": index + 1,
                    "expected": left[1] if left[1] in known else "unknown",
                    "observed": right[1], "direction": right[0]}
    if len(expected) != len(actual):
        return {"result": "different", "first_difference": min(len(expected), len(actual)) + 1}
    opened = False
    for _, event, _ in actual:
        if event == "FILE_BEGIN":
            if opened:
                return {"result": "inconclusive", "reason": "overlapping file sessions"}
            opened = True
        elif not opened:
            return {"result": "inconclusive", "reason": "operation outside session"}
        elif event == "FILE_END":
            opened = False
    if opened:
        return {"result": "inconclusive", "reason": "session still open"}
    return {"result": "same file operations", "operations": len(actual)}


def _read(path):
    with path.open("rb") as stream:
        data = stream.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        raise ValueError("Capture too large")
    return json.loads(data)


def main(argv=None):
    from dock_usb_capture import usb_messages
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Renode USB capture JSON")
    parser.add_argument("--against", type=Path, help="compiled test hub report")
    args = parser.parse_args(argv)
    try:
        report = summarize(usb_messages(_read(args.capture)))
        if args.against:
            report["comparison"] = compare(_read(args.against), report)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError, RecursionError, OverflowError):
        print("Cannot analyze this capture or reference. Check the format, size and completeness.", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return int(bool(args.against) and report["comparison"]["result"] != "same file operations")


if __name__ == "__main__":
    sys.exit(main())
