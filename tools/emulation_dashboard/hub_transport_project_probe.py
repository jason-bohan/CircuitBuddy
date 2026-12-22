"""Run a known non-default-tempo, two-note synthetic project on the 7474 guest.

Do not use a project request echo or saved filename as proof of active
playback. The guest must emit the deliberately distinct pattern notes.
No physical card or device access; this builds its own temporary image.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from go_cr_renode import MODULE, Rehearsal, build_card
from hub_transport_probe import state
from live_usb_bridge import to_wsl_path
from rhythm_file_replace_probe import Files, PROJECT, wav

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from afterglow_pack import session  # noqa: E402

PACK = "01_CB Transport"
NAME = "Transport Probe"
BPM = 90
HITS = [(0, 67, 101), (8, 75, 97)]


def project_fixture():
    data = bytearray(session(BPM))
    data[16:48] = NAME.encode().ljust(32, b"\0")
    for track in range(8):
        data[0x28CEC + track] = 0
        for pattern in range(8):
            base = 0x2E4 + track * 0x5140 + pattern * 0xA28
            data[base:base + 256] = bytes((0, 6, 0, 0, 7, 255, 0, 0)) * 32
            data[base + 0x100:base + 0x104] = bytes((15, 0, 3, 0))
    for step, pitch, velocity in HITS:
        begin = 0x2E4 + 8*step
        data[begin:begin + 8] = bytes((pitch, 6, 1, velocity, 7, 255, 0, 0))
    return bytes(data)


def project_card(folder):
    card = build_card(folder / "probe.img", MODULE)
    project = folder / "00_Transport.ncs"
    project.write_bytes(project_fixture())
    sample = folder / "00_Ramp.wav"
    sample.write_bytes(wav(4800))
    win = os.name == "nt"
    cv = to_wsl_path if win else str
    prefix = ["wsl"] if win else []
    pack = f"::/Rhythm/{PACK}"
    subprocess.run([*prefix, "mmd", "-i", cv(card), pack, f"{pack}/PCM", f"{pack}/Sessions"],
                   check=True, capture_output=True)
    for file, target in ((project, f"{pack}/Sessions"), (sample, f"{pack}/PCM")):
        subprocess.run([*prefix, "mcopy", "-i", cv(card), cv(file), target],
                       check=True, capture_output=True)
    return card


def note_signature(messages):
    return [(m[0] & 15, m[1], m[2]) for m in messages
            if len(m) == 3 and m[0] & 0xF0 == 0x90 and m[2] > 0]


def run_project(guest, panel):
    r = Rehearsal(guest, panel)
    files = Files(r.send, r.tick)
    report = {"evidence_kind": "7474 Renode; disposable 90 BPM RUSE project, synthetic DSP",
              "expected_project": NAME, "saved_bpm": BPM, "expected_hits": HITS}
    for _ in range(80):
        r.tick(50)
    report["initial_settings"] = r.send([0xF0, 0, 32, 41, 1, 99, 73, 0xF7])
    first = r.play()
    for _ in range(20):
        first += r.tick(50)
    second = r.play()
    for _ in range(20):
        second += r.tick(50)
    report["panel_control"] = {"first_start": [0xFA] in first, "first_stop": [0xFC] in first,
                               "second_start": [0xFA] in second, "second_stop": [0xFC] in second}
    if [0xFC] not in second:
        report["result"] = "inconclusive: no confirmed stopped transport before directory"
        return report
    status, names = files.directory()
    report["packs"] = names
    report["directory_status"] = status
    pack = next((i for i, name in names.items() if "CB Transport" in name), None)
    if pack is None:
        report["result"] = "inconclusive: pack not found"
        return report
    status, projects = files.directory(PROJECT, pack)
    report["projects"] = projects
    report["project_directory_status"] = status
    slot = next((i for i, name in projects.items() if "Transport" in name), None)
    if slot is None:
        report["result"] = "inconclusive: project not found"
        return report
    report["request"] = {"pack": pack, "slot": slot}
    r.send([0xBF, 0, pack], ms=200)
    r.send([0xCF, slot], ms=200)
    for _ in range(80):
        r.tick(50)
    settings = r.send([0xF0, 0, 32, 41, 1, 99, 73, 0xF7])
    for _ in range(15):
        settings += r.tick()
    got = next((m for m in settings if len(m) >= 27 and m[:7] == [0xF0, 0, 32, 41, 1, 99, 9]), None)
    report["settings"] = got
    if got is None or got[25] != pack:
        report["result"] = "inconclusive: pack not confirmed"
        return report
    ch = got[7] & 15
    expected = [(ch, pitch, velocity) for _, pitch, velocity in HITS]
    report["expected_signature"] = expected
    pad, tried = r.open_grid()
    report["picker"] = {"pad": pad, "tried": tried}
    if pad is None or state(r)["running"]:
        report["result"] = "inconclusive: no stopped module"
        return report

    def pass_once():
        events = []
        events += [(0, n) for n in note_signature(r.send([0xFA]))]
        for pulse in range(96):
            events += [(pulse, n) for n in note_signature(r.send([0xF8], ms=28))]
        before_stop = state(r)
        stop_messages = r.send([0xFC])
        for _ in range(25):
            stop_messages += r.tick()
        return {"note_events": events, "running_before_stop": before_stop,
                "stopped": state(r), "stop_echo": [0xFC] in stop_messages,
                "notes_after_stop": note_signature(stop_messages),
                "matches": [n for _, n in events] == expected}

    report["passes"] = [pass_once(), pass_once()]
    report["result"] = "matched" if all(x["matches"] and x["running_before_stop"]["running"]
                                         and x["stopped"]["running"] == 0 and not x["notes_after_stop"]
                                         for x in report["passes"]) else "inconclusive: note or transport signature differs"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path)
    parser.add_argument("--renode")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    from rhythm_panel_transport import make_guest, press_transport

    kw = {k: v for k, v in (("stage_dir", args.stage), ("renode_bin", args.renode)) if v}
    with tempfile.TemporaryDirectory(prefix="cb-transport-project-") as tmp:
        image = project_card(Path(tmp))
        with make_guest(sd_image=image, itcm=True, **kw) as guest:
            report = run_project(guest, lambda g: press_transport(g, "play"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    if report["result"] != "matched":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
