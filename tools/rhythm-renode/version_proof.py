"""Check a standalone capture of the Circuit Rhythm read-only version exchange.

Input uses the Arrhythmia unitread.py JSON transcript format. Each frames row
is [direction, elapsed_ms, raw_midi_hex]. ">" is host to Rhythm, "<" is Rhythm
to host. Provide only complete version-exchange messages, in capture order,
after removing USB-MIDI packet headers and any interleaved realtime clock.

This validates message content and ordering. Authenticity requires a capture
at the emulated peripheral boundary with an unmodified, identified 7474 image
and a transport that supplies no answer of its own.
"""
import argparse
import json
import math
from pathlib import Path

VERSION_PREFIX = bytes.fromhex("F0 00 20 29 00 70")
QUERY = VERSION_PREFIX + b"\xf7"
EXPECTED_BUILD = 7474


def check_capture(capture):
    if not isinstance(capture, dict) or not isinstance(capture.get("frames"), list):
        raise ValueError("expected an object with a frames array")
    pending = False
    pairs = 0
    previous_time = 0
    for index, row in enumerate(capture["frames"], 1):
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError(f"frame {index}: expected [direction, elapsed_ms, raw_midi_hex]")
        direction, when, raw = row
        if (type(when) not in (int, float) or
                (isinstance(when, float) and not math.isfinite(when)) or when < previous_time):
            raise ValueError(f"frame {index}: expected a nonnegative, nondecreasing timestamp")
        previous_time = when
        if not isinstance(raw, str):
            raise ValueError(f"frame {index}: expected raw MIDI in hex")
        try:
            msg = bytes.fromhex(raw)
        except ValueError as exc:
            raise ValueError(f"frame {index}: invalid hex") from exc
        if direction == ">":
            if pending or msg != QUERY:
                raise ValueError(f"frame {index}: expected one outstanding read-only version query")
            pending = True
        elif direction == "<":
            if not pending:
                raise ValueError(f"frame {index}: unsolicited reply")
            if (len(msg) != 19 or not msg.startswith(VERSION_PREFIX)
                    or msg[-3:] != b"\x40\x02\xf7" or any(b >= 128 for b in msg[6:16])):
                raise ValueError(f"frame {index}: malformed Rhythm version reply")
            build = (msg[13] << 14) | (msg[14] << 7) | msg[15]
            if build != EXPECTED_BUILD:
                raise ValueError(f"frame {index}: application build {build}, expected {EXPECTED_BUILD}")
            pairs += 1
            pending = False
        else:
            raise ValueError(f"frame {index}: unknown direction")
    if pending or not pairs:
        raise ValueError("no reply to final query" if pending else "no read-only version exchange")
    return pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("capture", type=Path, help="standalone version capture, SDK transcript JSON")
    args = parser.parse_args()
    try:
        pairs = check_capture(json.loads(args.capture.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"version capture rejected: {exc}\n")
    print(f"Validated {pairs} read-only version exchange(s) for application build {EXPECTED_BUILD}.")


if __name__ == "__main__":
    main()
