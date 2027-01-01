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


def _hub_events(messages):
    previous = -1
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
        previous = ms
        event, detail = _classify(direction, message)
        yield ms, direction, event, detail


def _report(rows, ready):
    events = []
    counts = Counter()
    dropped = 0
    origin = None
    for ms, direction, event, detail in rows:
        if origin is None:
            origin = ms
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


def summarize(messages, *, ready=None):
    """Accept Chain.hub_log triples and an optional compiled-host readiness probe."""
    if ready is not None and (type(ready) is not int or ready not in (0, 1, 2)):
        raise ValueError("Invalid readiness probe")
    return _report(_hub_events(messages), ready)


def _uint(record, field, limit):
    value = record.get(field)
    if type(value) is not int or not 0 <= value <= limit:
        raise ValueError("Invalid dock trace field")
    return value


def _ble_events(doc):
    """Read the viewer export. A gap invalidates the whole comparison."""
    session = _uint(doc, "session", 16383)
    for field in ("gaps", "localLost", "remoteLost"):
        _uint(doc, field, 0)
    frames = doc["frames"]
    if not isinstance(frames, list) or not 1 <= len(frames) <= 4096:
        raise ValueError("Missing or oversized frame list")
    previous = None
    elapsed = total = 0
    for number, frame in enumerate(frames):
        if _uint(frame, "session", 16383) != session or _uint(frame, "frame", 16383) != number:
            raise ValueError("Mixed or discontinuous trace")
        _uint(frame, "dropped", 0)
        events = frame["events"]
        if not isinstance(events, list) or len(events) > 4:
            raise ValueError("Invalid trace batch")
        total += len(events)
        if total > 4096:
            raise ValueError("Viewer event limit exceeded")
        for event in events:
            ms = _uint(event, "ms", 0xffffffff)
            if previous is not None:
                delta = (ms - previous) & 0xffffffff
                if delta >= 0x80000000:
                    raise ValueError("Trace time went backwards")
                elapsed += delta
            previous = ms
            kind = _uint(event, "kind", 11)
            if not kind:
                raise ValueError("Invalid trace kind")
            yield elapsed, kind, *(_uint(event, key, 255) for key in "abc")
    if not total:
        raise ValueError("No trace events")


def bluetooth_report(doc):
    """Decode Pacdot's v1 event fields, without exposing the original MIDI bytes."""
    if doc.get("schema") != "circuitbuddy-dock-trace-v1":
        raise ValueError("Wrong trace schema")
    rows = []
    ready = None
    for ms, kind, a, b, c in _ble_events(doc):
        direction = "FM-1"
        detail = None
        if kind in (1, 2):
            direction = IN if kind == 1 else OUT
            if not (128 <= a <= 239 or a in TRANSPORT) or max(b, c) > 127:
                raise ValueError("Invalid trace MIDI event")
            event, detail = _classify(direction, bytes((a, b, c)))
        elif kind == 3:
            event, detail = "LINK", "confirmed" if b else "unconfirmed"
            if not b:
                ready = None
        elif kind == 5:
            ready = c & 3
            if ready == 3:
                raise ValueError("Invalid Buddy Play state")
            event, detail = "BP_READY", ready
        elif kind == 9:
            event = "JOB_FAILED"
            detail = {1: "timeout", 2: "refused", 3: "checksum", 4: "busy", 5: "lost"}.get(b, "other")
        elif kind in (10, 11):
            if c == 1:  # settings request/reply
                continue
            if c != 0:
                raise ValueError("Invalid file flag")
            if kind == 10:
                direction = OUT
                if b not in (0, 1):
                    raise ValueError("Invalid submission status")
                # v1 omits the mode byte for opcode 1. A read and a write
                # header are indistinguishable until more evidence appears.
                event = {64: "FILE_BEGIN", 65: "FILE_END", 11: "DIRECTORY", 1: "FILE_OPEN",
                         2: "FILE_WRITE", 3: "FILE_WRITE", 7: "FILE_WRITE"}.get(a, "FILE_UNKNOWN")
                if not b:
                    event = "FILE_BUSY"
            else:
                direction = IN
                event = REPLIES.get(a, "FILE_UNKNOWN")
                if a == 5:
                    detail = f"refused-{b:02X}"
        elif kind in (6, 7) and a in (11, 14, 18):
            event = "WRITE_JOB"
        else:
            continue
        rows.append((ms, direction, event, detail))
    return dict(_report(rows, ready), source="bluetooth-v1")


def compare(reference, observed):
    """Compare file operations in order without equating the two instruments' clocks."""
    for report in (reference, observed):
        if report.get("format") != "dock-reference-v1" or report.get("dropped") != 0:
            return {"result": "inconclusive", "reason": "incomplete report"}
        if report["counts"].get("F->R FILE_WRITE") or report["counts"].get("FM-1 WRITE_JOB"):
            return {"result": "inconclusive", "reason": "write traffic observed"}
        if report["counts"].get("F->R FILE_BUSY") or report["counts"].get("F->R FILE_OPEN"):
            return {"result": "inconclusive", "reason": "busy or ambiguous file submission"}
        if report["counts"].get("F->R FILE_UNKNOWN") or report["counts"].get("R->F FILE_UNKNOWN"):
            return {"result": "inconclusive", "reason": "unknown file operation"}

    ble = observed.get("source") == "bluetooth-v1"

    def operations(report):
        result = []
        for row in report["events"]:
            event = row["event"]
            if not event.startswith(("DIRECTORY", "FILE_")):
                continue
            if ble and event in ("DIRECTORY_ENTRY", "FILE_DATA"):
                continue  # The BLE trace deliberately omits payload packets.
            detail = None if ble and event == "DIRECTORY" else row.get("detail")
            result.append((row["direction"], event, detail))
        return result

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
    length_difference = {"result": "different", "first_difference": min(len(expected), len(actual)) + 1,
                         "expected_operations": len(expected), "observed_operations": len(actual)}
    # JOB_FAILED is omitted from the shared wire-operation list, but a
    # failure inside a compared file session is evidence of an unsuccessful
    # job. A submitted cleanup END does not acknowledge successful completion.
    in_session_failure = False
    if ble:
        inside = False
        for row in observed["events"]:
            event = row["event"]
            if event == "FILE_BEGIN":
                inside = True
            elif event == "FILE_END":
                inside = False
            elif event == "JOB_FAILED" and inside:
                in_session_failure = True

    # V1 Bluetooth can export a loss-free prefix before the transfer ends.
    # A missing suffix alone does not distinguish a stall from an early export.
    # Retain recorded refusal/failure and USB's deterministic length comparison.
    may_be_clipped = (ble and len(actual) < len(expected) and not in_session_failure
                      and not any(row["event"] == "FILE_RESULT" for row in observed["events"]))
    if len(expected) != len(actual) and not may_be_clipped:
        return length_difference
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
        if may_be_clipped:
            return {"result": "inconclusive", "reason": "capture ended before file session closed",
                    "first_missing_operation": len(actual) + 1,
                    "expected_operations": len(expected), "observed_operations": len(actual)}
        return {"result": "inconclusive", "reason": "session still open"}
    if len(expected) != len(actual):
        return length_difference
    if in_session_failure:
        return {"result": "inconclusive",
                "reason": "file operation order matched but FM-1 reported a job failure",
                "operations": len(actual)}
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
    parser.add_argument("capture", type=Path, help="Renode USB or Bluetooth dock viewer JSON")
    parser.add_argument("--against", type=Path, help="compiled test hub report")
    args = parser.parse_args(argv)
    try:
        doc = _read(args.capture)
        if doc.get("schema") == "circuitbuddy-dock-trace-v1":
            report = bluetooth_report(doc)
        else:
            report = summarize(usb_messages(doc))
        if args.against:
            report["comparison"] = compare(_read(args.against), report)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError, RecursionError, OverflowError):
        print("Cannot analyze this capture or reference. Check the format, size and completeness.", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return int(bool(args.against) and report["comparison"]["result"] != "same file operations")


if __name__ == "__main__":
    sys.exit(main())
