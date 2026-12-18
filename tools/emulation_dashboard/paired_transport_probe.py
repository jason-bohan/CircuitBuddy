"""Check guest-emitted USB transport on an isolated Rhythm without mounting a card.

Run from Linux: python3 tools/emulation_dashboard/paired_transport_probe.py
Exit 0 means the guest emitted Start and then Stop. Exit 2 means it did not.
This checks MIDI transport only. It does not check for a loaded project.
"""
import argparse
import json
from pathlib import Path

from paired_packs import GuestMidi
from live_usb_bridge import DEFAULT_RENODE_BIN, DEFAULT_STAGE_DIR, LiveRhythmBridge, encode_midi_bytes_to_usb_packets
from version_proof import EXPECTED_BUILD, QUERY, VERSION_PREFIX, check_capture


def observe(guest):
    decoder = GuestMidi()
    trace = []

    def exchange(label, command, duration):
        outgoing = encode_midi_bytes_to_usb_packets(command)
        incoming = (guest.send_usb_midi(outgoing, tick_ms=duration) if outgoing
                    else guest.tick(ms=duration))
        trace.append({"phase": label, "tick_ms": duration,
                      "host_to_rhythm": outgoing, "rhythm_to_host": incoming})
        return list(decoder.receive(incoming))

    identity = exchange("identity", QUERY, 150)
    frames = [[">", 0, QUERY.hex()]]
    frames.extend(["<", 150, bytes(msg).hex()] for msg in identity if bytes(msg).startswith(VERSION_PREFIX))
    check_capture({"frames": frames})

    responses = exchange("start", bytes([250]), 250)
    responses.extend(exchange("clock", bytes([248]), 30))
    # The guest can emit Start on a later USB poll, after the first clock.
    # A guest Stop before our Stop command cannot confirm this gesture.
    before_stop = [msg[0] for msg in responses if msg in ([250], [251], [252])]
    start_seen = 250 in before_stop
    playing_before_stop = start_seen and before_stop[-1] in (250, 251)
    responses = exchange("stop", bytes([252]), 1000)
    responses.extend(exchange("drain", b"", 1000))
    transitions = [msg[0] for msg in responses if msg in ([250], [251], [252])]
    return {"version": EXPECTED_BUILD, "start_seen": start_seen,
            "transport_before_stop": before_stop, "transport_after_stop": transitions,
            "status": "Passed" if playing_before_stop and transitions[-1:] == [252] else "Blocked",
            "trace": trace}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--renode", default=DEFAULT_RENODE_BIN)
    parser.add_argument("--stage", type=Path, default=DEFAULT_STAGE_DIR)
    args = parser.parse_args()
    guest = LiveRhythmBridge(renode_bin=args.renode, stage_dir=args.stage)
    try:
        guest.start()
        result = observe(guest)
    finally:
        guest.close()
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "Passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
