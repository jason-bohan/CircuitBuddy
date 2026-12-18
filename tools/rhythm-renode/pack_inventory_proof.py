"""Run the compiled FM-1 Pack Map against unmodified Rhythm 7474 in Renode.

Uses the read-only Arrhythmia inventory as a bench-only catalogue source.
The standard dashboard still uses the stock file session. No physical I/O.
"""

import argparse
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS.parent / "emulation_dashboard"))
import paired_packs
from rhythm_panel_transport import PanelRhythmBridge, press_transport

RHYTHM_7474_SHA = "726cec727bbb2c7e10b24886b8d6661d01ad82f8f55639e5d378dd6d7d2fad43"


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prove(stage, renode, out, image, expected):
    stage, renode = stage.resolve(), renode.resolve()
    if sha256(stage / "rhythm.bin") != RHYTHM_7474_SHA:
        raise ValueError("The proof requires the pinned, unmodified 7474 image")
    if (image is None) != (expected is None):
        raise ValueError("Supply --card and --expect together; omit both for no-card control")
    before = sha256(image) if image else None
    out.mkdir(parents=True, exist_ok=False)
    launch = paired_packs._Lines

    def proof_port(cmd, cwd):
        if cmd[-1] == "tools/emulation_dashboard/paired_packs_bridge.mjs":
            cmd = [*cmd[:-1], str(TOOLS / "pack_inventory_adapter.mjs")]
        return launch(cmd, cwd)

    def guest(sd_image):
        return PanelRhythmBridge(sd_image=sd_image, stage_dir=stage, renode_bin=str(renode))

    trace = {"initial": None, "card_sha256": before, "guest_sha256": RHYTHM_7474_SHA}
    with patch.object(paired_packs, "_Lines", side_effect=proof_port):
        session = paired_packs.PairedPacksSession(sd_image=image, guest_factory=guest,
                                                 transport_driver=press_transport)
        try:
            state = session.open()
            trace["initial"] = {"status": state["status"], "detail": state["detail"]}
            if not state["session_open"] or state["status"] != "Blocked":
                raise RuntimeError(state["detail"])
            state = session.transport("stop")
            if state["transport_state"] != "Stopped":
                raise RuntimeError(state["detail"])
            state = session.refresh()
            png = state.pop("png_bytes", None)
            trace["result"] = state
            if not png:
                raise RuntimeError(state["detail"])
            (out / "lcd.png").write_bytes(png)
            if expected is None:
                if state["status"] != "Blocked" or state["pack_names"]:
                    raise RuntimeError("No-card control returned pack names")
            elif state["status"] != "Passed" or state["pack_names"] != [expected]:
                raise RuntimeError("The native LCD did not receive the expected pack: " + state["detail"])
        finally:
            session.close()
            trace["card_unchanged"] = image is None or before == sha256(image)
            (out / "trace.json").write_text(json.dumps(trace, indent=2) + "\n", encoding="utf-8")
            if not trace["card_unchanged"]:
                raise RuntimeError("The source card image changed during the proof")
    return state


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True, help="flash_probe.py --midi output")
    parser.add_argument("--renode", type=Path, required=True, help="Renode 1.17.1 executable")
    parser.add_argument("--out", type=Path, required=True, help="new screenshot and trace directory")
    parser.add_argument("--card", type=Path, help="disposable single-pack FAT32 file")
    parser.add_argument("--expect", help="exact pack name (not the folder number)")
    args = parser.parse_args()
    result = prove(args.stage, args.renode, args.out, args.card, args.expect)
    print(f"{result['status']}: {result['pack_names']}")
