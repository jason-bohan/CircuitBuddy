# SPDX-License-Identifier: MPL-2.0
"""Read saved Rhythm 7474 USB observations without opening any MIDI ports."""
from importlib import import_module

# Use the same cable-zero SysEx validation as the live Renode probe. The probe
# imports Renode only inside its live methods.
_prefix = __package__ + "." if __package__ else ""
_probe = import_module(_prefix + "rhythm-renode.usb_host_probe")

MAX_PHASES = 1024
MAX_ROWS = 131072
MAX_PACKETS = 262144
MAX_TIME = (1 << 53) - 1
DIRECTIONS = {">": "F->R", "<": "R->F"}
LOSS_FLAGS = ("gap", "gaps", "partial", "overflow", "dropped", "drops", "lost", "truncated",
              "drop_count", "dropped_events", "overflow_count", "incomplete")


def _check_capture(data):
    if not isinstance(data, dict) or any(data.get(flag) for flag in LOSS_FLAGS):
        raise ValueError("Invalid or incomplete USB capture")
    if data.get("complete", True) is not True or data.get("status", "reply captured") != "reply captured":
        raise ValueError("USB capture reports an incomplete observation")


def _time(value):
    if type(value) is not int or not 0 <= value <= MAX_TIME:
        raise ValueError("Invalid USB capture timestamp")
    return value


def _rows(document):
    _check_capture(document)
    if ("usb" in document) == ("phases" in document):
        raise ValueError("Expected one USB trace or a sequence of phases")
    phases = document.get("phases")
    if "usb" in document:
        phases = [{"start_ms": 0, "end_ms": MAX_TIME, "usb": document["usb"]}]
    if not isinstance(phases, list) or not 1 <= len(phases) <= MAX_PHASES:
        raise ValueError("Invalid number of USB phases")
    previous_end = None
    count = 0
    for phase in phases:
        _check_capture(phase)
        start, end = _time(phase.get("start_ms")), _time(phase.get("end_ms"))
        if end < start or (previous_end is not None and start != previous_end):
            raise ValueError("Discontinuous USB phases")
        previous_end = end
        rows = phase.get("usb")
        if not isinstance(rows, list) or count + len(rows) > MAX_ROWS:
            raise ValueError("Invalid number of USB transfers")
        count += len(rows)
        previous = start
        for row in rows:
            if not isinstance(row, list) or len(row) != 5:
                raise ValueError("Malformed USB transfer")
            direction, ms, endpoint, kind, raw = row
            if not previous <= _time(ms) <= end:
                raise ValueError("USB transfer outside observation interval")
            previous = ms
            if direction not in (">", "<") or type(endpoint) is not int:
                raise ValueError("Invalid USB direction or endpoint")
            # The 7474 exposes control on endpoint 0 and MIDI on 1.
            base = 0 if direction == ">" else 128
            if endpoint not in (base, base + 1) or not (kind == "DATA" or (endpoint == 0 and kind == "SETUP")):
                raise ValueError("Unexpected USB endpoint or transfer type")
            if not isinstance(raw, str) or len(raw) > 8192:
                raise ValueError("Malformed USB payload")
            try:
                payload = bytes.fromhex(raw)
            except ValueError:
                raise ValueError("Invalid USB transfer encoding") from None
            if endpoint != base:
                if len(payload) % 4:
                    raise ValueError("Incomplete USB-MIDI packet")
                yield ms, DIRECTIONS[direction], payload


def _short_message(packet):
    cin, status, _, _ = packet
    if 8 <= cin <= 14 and status >> 4 == cin:
        size = 2 if cin in (12, 13) else 3
    elif cin == 15 and status >= 0xF8:
        size = 1
    elif cin == 2 and status in (0xF1, 0xF3):
        size = 2
    elif cin == 3 and status == 0xF2:
        size = 3
    elif cin == 5 and status == 0xF6:
        size = 1
    else:
        raise ValueError("Invalid USB-MIDI status")
    if any(b > 127 for b in packet[2:1 + size]):
        raise ValueError("Invalid MIDI data byte")
    return packet[1:1 + size]


def usb_messages(document):
    """Return complete (poll ms, direction, message) rows in completion order.

    A SysEx may span polls and phase boundaries. Return nothing to the caller
    until the entire capture has passed validation.
    """
    decoders = {way: _probe.CableZeroSysex() for way in DIRECTIONS.values()}
    messages = []
    count = 0
    for ms, way, payload in _rows(document):
        decoder = decoders[way]
        count += len(payload) // 4
        if count > MAX_PACKETS:
            raise ValueError("USB packet limit exceeded")
        for pos in range(0, len(payload), 4):
            packet = list(payload[pos:pos + 4])
            cin = packet[0]
            if cin >> 4 or packet == [0, 0, 0, 0]:
                continue  # Other cables and empty USB slots are outside the dock.
            complete = decoder.feed(packet)
            if cin not in (4, 5, 6, 7) or (cin == 5 and packet[1] == 0xF6):
                messages.append((ms, way, _short_message(packet)))
            for message in complete:
                messages.append((ms, way, message))
    if any(decoder.partial for decoder in decoders.values()):
        raise ValueError("Unfinished USB-MIDI SysEx")
    if not messages:
        raise ValueError("No cable-zero MIDI observations")
    return messages
