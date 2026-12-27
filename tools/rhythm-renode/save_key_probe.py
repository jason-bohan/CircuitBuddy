"""Correlate a Renode SPI4 switch with the logical SAVE button (#1231).

Requires --scan or --verify, a local 7474 stage, Renode, dosfstools and mtools. Presses
guest switches only, using a temporary synthetic card without persistence.
A match proves neither stock button handling nor a native SAVE.
"""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from emulation_dashboard.rhythm_file_replace_probe import build_card
from emulation_dashboard.rhythm_panel_transport import PanelRhythmBridge
from flash_probe import APP_HASH
from live_usb_bridge import DEFAULT_RENODE_BIN, decode_usb_midi_sysex, encode_midi_bytes_to_usb_packets
from native_save_trace import file_hash

# Arrhythmia 9f4a5e2, docs/dev/{maps,devkit-sysex}.md and tools/inputlog.py.
# 09 logs events before routing and may be omitted by the firmware build.
LOG = [0xF0, 0, 0x20, 0x29, 0, 0x60, 9]
SAVE, PLAY = 25, 17
PLAY_KEY = (0, 6)  # docs/RHYTHM_DSP_LINK.md, Panel switches


def page(guest, number):
    request = encode_midi_bytes_to_usb_packets(LOG + [number, 0xF7])
    frames = decode_usb_midi_sysex(guest.send_usb_midi(request, tick_ms=100))
    replies = [frame for frame in frames if frame[:7] == LOG]
    if len(replies) != 1:
        raise ValueError("Missing or ambiguous devkit 09 input log")
    frame = replies[0]
    if (len(frame) != 142 or frame[7] != number or frame[-1] != 0xF7 or
            frame[8] > 15 or max(frame[9:13]) > 127 or max(frame[13:-1]) > 15):
        raise ValueError("Malformed devkit 09 input page")
    seq = 0
    for digit in frame[8:13]:
        seq = (seq << 7) | digit
    words = []
    for offset in range(13, 141, 8):
        word = 0
        for digit in frame[offset:offset + 8]:
            word = (word << 4) | digit
        words.append(word)
    return seq, words


def snapshot(guest):
    first, low = page(guest, 0)
    second, high = page(guest, 1)
    if first != second:
        raise ValueError("Incoherent input log pages")
    return first, low + high


def button_edges(before, after):
    start, old = before
    end, new = after
    if not 0 <= end - start <= 32:
        raise ValueError("Input events lost or sequence reset")
    if any(old[i % 32] != new[i % 32] for i in range(max(0, end - 32), start)):
        raise ValueError("Input log history changed")
    return [((word >> 8) & 255, word >> 16) for i in range(start, end)
            if (word := new[i % 32]) & 255 == 2]


def scan(guest):
    previous = snapshot(guest)
    matches = []

    def press(key):
        nonlocal previous
        # Do not carry a delayed button edge silently into the next trial.
        baseline = snapshot(guest)
        if button_edges(previous, baseline):
            raise ValueError("Unexpected button between trials")
        guest.request({"cmd": "panel_press", "keys": [list(key)], "hold_ms": 230, "after_ms": 250})
        previous = snapshot(guest)
        edges = button_edges(baseline, previous)
        if not edges:
            return None
        index = edges[0][0]
        if edges != [(index, 1), (index, 0)]:
            raise ValueError(f"Ambiguous button edges at {key}")
        return index

    # Confirm mapping and toggle transport back before the remaining sweep.
    for _ in range(2):
        if press(PLAY_KEY) != PLAY:
            raise ValueError("Known Play control missing")
    for position in range(28):
        for bit in range(8):
            key = (position, bit)
            if key != PLAY_KEY and press(key) == SAVE:
                matches.append({"position": position, "bit": bit, "sequence": previous[0]})
    if len(matches) != 1:
        raise ValueError(f"Expected one SAVE switch, found {len(matches)}")
    return {"scope": "guest logical button only", "native_save": "unverified",
            "button": SAVE, "scan_positions": 224, **matches[0]}


def verify(guest, candidate):
    """Check both 7474 dispatch sites without needing the optional devkit log."""
    def drain():
        return guest.request({"cmd": "button_trace_7474"})["buttons"]

    if drain():
        raise ValueError("Unexpected prior button events")
    trials = []
    for switch, logical in [((0, 1), 27), (candidate, SAVE)]:
        guest.request({"cmd": "panel_press", "keys": [list(switch)], "hold_ms": 230, "after_ms": 230})
        edges = drain()
        expected = [[pc, logical, down] for down in (1, 0) for pc in (0x080295D8, 0x0804012A)]
        if [row[1:] for row in edges] != expected:
            raise ValueError(f"Expected logical button {logical} at both dispatch sites, got {edges}")
        trials.append({"switch": list(switch), "edges": edges})
    return {"scope": "guest button dispatch only", "native_save": "unverified",
            "edge_fields": ["poll_start_ms", "pc", "button", "down"], "trials": trials}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--renode", default=DEFAULT_RENODE_BIN)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--scan", action="store_true", help="press all guest switches using devkit 09")
    mode.add_argument("--verify", type=int, nargs=2, metavar=("POSITION", "BIT"),
                      help="check Shift and one SAVE candidate using passive 7474 guest hooks")
    args = parser.parse_args(argv)
    if args.verify and not (0 <= args.verify[0] < 28 and 0 <= args.verify[1] < 8):
        parser.error("expected scan position 0..27 and bit 0..7")
    if file_hash(args.stage / "rhythm.bin") != APP_HASH:
        parser.error("Expected the pinned 7474 application")
    with TemporaryDirectory(prefix="cb-key-probe-") as folder:
        card = build_card(Path(folder) / "synthetic.img")
        with PanelRhythmBridge(stage_dir=args.stage.resolve(), renode_bin=args.renode,
                               sd_image=card, sd_output=None, itcm=True,
                               startup_timeout=360) as guest:
            result = verify(guest, args.verify) if args.verify else scan(guest)
    print(json.dumps(dict(result, firmware_sha256=APP_HASH)))


if __name__ == "__main__":
    main()
