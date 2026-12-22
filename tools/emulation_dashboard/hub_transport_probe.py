"""Read-only transport probe for the 7474 guest on a disposable emulated card (#729).

The FM-1's current Play gesture is AF 117 2, not MIDI Start or Stop. Compare
those exact observed bytes with standard MIDI realtime while checking the
guest's Buddy Grid running state, not a locally injected transport flag.
The physical Rhythm, its SD card and the FM-1 are never accessed.
"""
import argparse
import json
from pathlib import Path
import tempfile

from go_cr_renode import GRID_TAG, Rehearsal, build_card

GESTURE = [0xAF, 117, 2]


def state(r):
    status = r.grid_status()
    if not status or status.get("tag") != hex(GRID_TAG) or status.get("running") not in (0, 1):
        raise RuntimeError(f"Buddy Grid status unavailable: {status}")
    return status


def observe(r, name, action):
    before = state(r)
    start = len(r.heard)
    action()
    for _ in range(40):
        r.tick()
    during = state(r)
    for _ in range(12):
        r.tick()
    after = state(r)
    messages = [m for _, m in r.heard[start:]]
    return {"name": name, "before": before, "during": during, "after": after,
            "start": sum(m in ([0xFA], [0xFB]) for m in messages),
            "stop": messages.count([0xFC]), "clock": messages.count([0xF8])}


def transition(row, running):
    return row["before"]["running"] != running and row["after"]["running"] == running


def probe(guest, press_panel, *, evidence_kind):
    r = Rehearsal(guest, press_panel)
    report = {"evidence_kind": evidence_kind, "enum": guest.enum_info, "cases": []}
    pad, tried = r.open_grid()
    report["picker"] = {"pad": pad, "tried": tried}
    if pad is None:
        report["result"] = "inconclusive: module did not open"
        return report

    try:
        def case(name, action):
            row = observe(r, name, action)
            report["cases"].append(row)
            return row

        def stop_if_running():
            if state(r)["running"]:
                return case("panel reset to stopped", r.play)
            return None

        stop_if_running()
        pstart = case("panel Play positive control", r.play)
        pstop = case("panel Stop positive control", r.play)
        if not (transition(pstart, 1) and transition(pstop, 0)
                and pstart["start"] == 1 and pstop["stop"] == 1 and pstart["clock"] > 0):
            report["result"] = "inconclusive: positive control failed"
            return report

        gstart = case("FM-1 AF117 tap 1", lambda: r.send(GESTURE))
        gstop = case("FM-1 AF117 tap 2", lambda: r.send(GESTURE))
        report["gesture_toggles"] = transition(gstart, 1) and transition(gstop, 0)

        stop_if_running()
        astart = case("MIDI Start without external clocks", lambda: r.send([0xFA]))
        astop = case("MIDI Stop without external clocks", lambda: r.send([0xFC]))
        report["realtime_toggles"] = transition(astart, 1) and transition(astop, 0)

        stop_if_running()

        def external_start():
            r.send([0xFA])
            # Explicitly a separate external-clock experiment, not proof that
            # the FM-1 currently clocks the Rhythm or that AF117 works.
            for _ in range(48):
                r.send([0xF8], ms=21)

        estart = case("MIDI Start with 48 external clocks", external_start)
        estop = case("MIDI Stop after external clock", lambda: r.send([0xFC]))
        report["external_clock_toggles"] = transition(estart, 1) and transition(estop, 0)
        stop_if_running()

        # The bridge sends a brief clock burst before trying to stop a Rhythm
        # started by its own panel. Measure whether the real guest needs that.
        istart = case("panel Play before external Stop", r.play)
        if not transition(istart, 1):
            report["result"] = "inconclusive: second panel control failed"
            return report
        alone = case("MIDI Stop of internally clocked Rhythm", lambda: r.send([0xFC]))
        report["internal_stop_alone"] = transition(alone, 0)
        if state(r)["running"]:
            def clock_stop():
                for _ in range(16):
                    r.send([0xF8], ms=21)
                r.send([0xFC])
            burst = case("16 external clocks then MIDI Stop", clock_stop)
            report["internal_stop_after_clock"] = transition(burst, 0)
        else:
            report["internal_stop_after_clock"] = None
        stop_if_running()
        report["result"] = "measured"
    except RuntimeError as error:
        report["result"] = f"inconclusive: {error}"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path)
    parser.add_argument("--renode")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    from rhythm_panel_transport import make_guest, press_transport

    kwargs = {k: v for k, v in (("stage_dir", args.stage), ("renode_bin", args.renode)) if v}
    with tempfile.TemporaryDirectory(prefix="cb-hub-transport-") as tmp:
        card = build_card(Path(tmp) / "synthetic-card.img")
        with make_guest(sd_image=card, itcm=True, **kwargs) as guest:
            evidence = probe(guest, lambda g: press_transport(g, "play"),
                             evidence_kind="Renode 7474 guest, synthetic card")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps(evidence, indent=2))
    if evidence["result"] != "measured":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
