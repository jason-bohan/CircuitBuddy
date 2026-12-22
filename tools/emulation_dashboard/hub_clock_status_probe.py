"""Read Arrhythmia's documented 0B clock status on the actual 7474 guest.

0B reports the last module clock callback, not necessarily a freshly
changed project tempo while stopped. Probe before the first callback,
during panel playback, after Stop, and an explicit non-default external
clock. Nothing here targets a physical port or card.
"""
import argparse
import json
from pathlib import Path
import tempfile

from go_cr_renode import Rehearsal, SDK, build_card
from hub_transport_probe import state


def decode_clock(message):
    if not message or len(message) != 24 or message[:7] != SDK + [0x0B] or message[-1] != 0xF7:
        return None
    if any(not 0 <= b <= 127 for b in message[7:-1]) or message[7] not in (0, 1) or message[8] not in (0, 1):
        return None

    def integer(start, count):
        value = 0
        for byte in message[start:start + count]:
            value = (value << 7) | byte
        return value

    return {"clocked": message[7], "running": message[8], "pulse": message[9],
            "bpm": integer(10, 2), "pulses": integer(12, 5),
            "starts": integer(17, 3), "stops": integer(20, 3)}


def read_clock(r):
    msg = r.ask(SDK + [0x0B, 0xF7], 0x0B)
    return {"raw": msg, "decoded": decode_clock(msg), "grid": state(r)}


def clock_probe(guest, panel):
    r = Rehearsal(guest, panel)
    report = {"evidence_kind": "Renode 7474 guest, synthetic module-only card", "enum": guest.enum_info}
    pad, tried = r.open_grid()
    report["picker"] = {"pad": pad, "tried": tried}
    if pad is None:
        report["result"] = "inconclusive: module did not open"
        return report
    report["cold_idle"] = read_clock(r)
    if report["cold_idle"]["grid"]["running"]:
        report["result"] = "inconclusive: guest not stopped"
        return report
    r.play()
    for _ in range(50):
        r.tick()
    report["panel_running"] = read_clock(r)
    if report["panel_running"]["grid"]["running"] != 1:
        report["result"] = "inconclusive: panel Play failed"
        return report
    r.play()
    for _ in range(25):
        r.tick()
    report["panel_stopped"] = read_clock(r)
    if report["panel_stopped"]["grid"]["running"] != 0:
        report["result"] = "inconclusive: panel Stop failed"
        return report

    # A non-default tempo is chosen explicitly. Query actual pulse count,
    # not the number of echoed USB messages.
    bpm = 90
    ms = round(60_000 / (bpm * 24))
    report["external_requested"] = {"bpm": bpm, "interval_ms": ms, "clocks": 96}
    r.send([0xFA])
    for _ in range(96):
        r.send([0xF8], ms=ms)
    report["external_running"] = read_clock(r)
    r.send([0xFC])
    for _ in range(25):
        r.tick()
    report["external_stopped"] = read_clock(r)
    report["result"] = "measured"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path)
    parser.add_argument("--renode")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    from rhythm_panel_transport import make_guest, press_transport

    kwargs = {k: v for k, v in (("stage_dir", args.stage), ("renode_bin", args.renode)) if v}
    with tempfile.TemporaryDirectory(prefix="cb-clock-status-") as tmp:
        card = build_card(Path(tmp) / "card.img")
        with make_guest(sd_image=card, itcm=True, **kwargs) as guest:
            report = clock_probe(guest, lambda g: press_transport(g, "play"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    if report["result"] != "measured":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
