"""Prove a warm FM-1/bridge Pack Map refresh against two private Rhythm guest images.

The images must differ by a synthetic pack rename, not a physical card. The
Rhythm guest restarts between images; the FM-1 and production bridge do not.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS.parent / "emulation_dashboard"))
import paired_packs
from rhythm_panel_transport import PanelRhythmBridge, press_transport

RHYTHM_SHA = "726cec727bbb2c7e10b24886b8d6661d01ad82f8f55639e5d378dd6d7d2fad43"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def record(out, label, state):
    state = dict(state)
    png = state.pop("png_bytes", None)
    if png:
        (out / f"{label}.png").write_bytes(png)
    (out / f"{label}.json").write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(label, state["status"], state["detail"], state.get("packs"), flush=True)


def named_row(state, slot, name):
    assert state["status"] == "Passed", state["detail"]
    assert {"slot": slot, "name": name} in state["packs"]
    guest = bytes([0xf0, 0, 0x20, 0x29, 1, 0x63, 3, 12, 2, slot]) + name.encode("ascii") + b"\xf7"
    bridge_tail = bytes([slot, len(name)]) + name.encode("ascii") + b"\xf7"
    assert any(t["source"] == "Rhythm" and bytes.fromhex(t["data"]) == guest
               for t in state["trace"]), "No matching real guest directory reply"
    assert any(t["source"] == "Bridge → fm1" and bytes.fromhex(t["data"]).endswith(bridge_tail)
               for t in state["trace"]), "No matching production bridge row"


def prove(stage, before, after, out, slot, before_name, after_name):
    if before.resolve() == after.resolve() or before_name == after_name:
        raise ValueError("Use two distinct private synthetic card images and names")
    if digest(stage / "rhythm.bin") != RHYTHM_SHA:
        raise ValueError("Requires the pinned, unmodified Rhythm 7474 image")
    out.mkdir(parents=True, exist_ok=False)
    images = [before, after]
    original = [digest(i) for i in images]

    def guest(sd_image):
        return PanelRhythmBridge(sd_image=sd_image, stage_dir=stage)

    session = paired_packs.PairedPacksSession(
        sd_image=before, guest_factory=guest, transport_driver=press_transport)
    try:
        record(out, "open", session.open())
        assert session.state["session_open"]
        record(out, "stop0", session.transport("stop"))
        assert session.state["transport_state"] == "Stopped"
        first = session.refresh()
        record(out, "before", first)
        named_row(first, slot, before_name)
        fm_pid, bridge_pid = session.fm1.process.pid, session.adapter.process.pid

        # A new private Rhythm guest boots the renamed card. The same native
        # FM-1 and production bridge retain their old state until refresh.
        session.guest.close()
        session.guest = guest(after)
        session.guest.start()
        session.decoder = paired_packs.GuestMidi()
        session.transport_uncertain = True
        session.state["transport_state"] = "Unknown"
        session._incoming([*session.guest.initial_packets, *session.guest.tick(50)])
        record(out, "stop1", session.transport("stop"))
        assert session.state["transport_state"] == "Stopped"
        second = session.refresh()
        record(out, "after", second)
        named_row(second, slot, after_name)
        assert first["packs"] != second["packs"]
        assert {"slot": slot, "name": before_name} not in second["packs"]
        assert session.fm1.process.pid == fm_pid and session.adapter.process.pid == bridge_pid
        assert first["png_bytes"] and second["png_bytes"] and first["png_bytes"] != second["png_bytes"]
        assert original == [digest(i) for i in images]
        result = {"rhythm_sha256": RHYTHM_SHA, "card_sha256": original,
                  "same_fm1_process": True, "same_bridge_process": True,
                  "slot": slot, "before": before_name, "after": after_name,
                  "guest_restarted": True, "physical_hardware": False}
        (out / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print("PASS: warm FM-1 and production bridge refresh; cold private Rhythm guest swap.", flush=True)
    finally:
        session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("stage", "before", "after", "out"):
        parser.add_argument("--" + arg, required=True, type=Path)
    parser.add_argument("--slot", required=True, type=int, choices=range(32))
    parser.add_argument("--before-name", required=True)
    parser.add_argument("--after-name", required=True)
    a = parser.parse_args()
    prove(a.stage.resolve(), a.before.resolve(), a.after.resolve(), a.out.resolve(),
          a.slot, a.before_name, a.after_name)
