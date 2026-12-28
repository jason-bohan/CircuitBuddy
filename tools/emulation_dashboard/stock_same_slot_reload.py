"""Characterize same-slot reselect after a stock 7474 file-service OPEN.

Synthetic card only. Manual panel SAVE on the synthetic guest, no file-service
writes, no automatic native completion, no owner media or production changes.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rhythm-renode"))
from live_usb_bridge import encode_midi_bytes_to_usb_packets as encode
from managed_receipt_guest import prepare_passive_observer
from native_retention_probe import (
    APP_HASH,
    NOR_HASH,
    build_card,
    guest_files,
    native_project,
    sha,
    wav,
)
from native_save_trace import capture, file_hash
from rhythm_panel_transport import make_guest


def prepare_edit_observer(folder):
    server = prepare_passive_observer(folder)
    text = server.read_text()
    marker = '                            elif cmd == "save_fixture_step6":'
    end = '                            elif cmd == "panel_play":'
    assert text.count(marker) == text.count(end) == 1
    a, b = text.index(marker), text.index(end)
    block = text[a:b]
    assert block.count("adc.SetPad(5,") == 2
    server.write_text(
        text[:b]
        + block.replace("save_fixture_step6", "save_fixture_step7").replace(
            "adc.SetPad(5,", "adc.SetPad(6,"
        )
        + text[b:]
    )
    return server


def tick(g, ms):
    for at in range(0, ms, 250):
        g.tick(min(250, ms - at), 10)


def observe(g, slot):
    s = g.request({"cmd": "save_fixture_state"})
    assert s["ok"] and (s["pack"], s["selector_slot"], s["running"], s["phase"]) == (
        2,
        slot,
        0,
        0,
    ), s
    return s


def select(g, slot):
    g.send_usb_midi(encode([207, slot]), tick_ms=250, step_ms=10)
    tick(g, 4750)
    return observe(g, slot)


def get_file(image, path, target):
    subprocess.run(["mcopy", "-i", str(image), "::" + path, str(target)], check=True)
    return target.read_bytes()


def run(stage, renode, output):
    assert file_hash(stage / "rhythm.bin") == APP_HASH
    assert file_hash(stage / "nor.bin") == NOR_HASH
    if output.exists():
        raise FileExistsError(output)
    result = {
        "scope": __doc__,
        "firmware_sha256": APP_HASH,
        "nor_sha256": NOR_HASH,
        "state": "unverified",
    }

    def record(label, value):
        result[label] = value
        output.write_text(json.dumps(result, indent=2) + "\n")
        print(label, value, flush=True)

    with tempfile.TemporaryDirectory(prefix="cb-stock-same-slot-") as tmp:
        d = Path(tmp)
        seed, saved = build_card(d / "seed.img"), d / "saved.img"
        project = native_project("Probe", slots=(0,))
        (d / "control.ncs").write_bytes(project)
        base = "/Rhythm/01_CB Probe"
        subprocess.run(
            [
                "mcopy",
                "-i",
                str(seed),
                str(d / "control.ncs"),
                "::" + base + "/Sessions/01_Control.ncs",
            ],
            check=True,
        )
        before_hash = file_hash(seed)
        with make_guest(
            stage_dir=stage,
            renode_bin=str(renode),
            server_script=prepare_edit_observer(d),
            itcm=True,
            startup_timeout=360,
            sd_image=seed,
            sd_output=saved,
        ) as g:
            tick(g, 4000)
            record("boot", observe(g, 0))
            assert result["boot"]["step6"] == 0
            g.request({"cmd": "save_fixture_step6"})
            g.send_usb_midi(encode([176, 29, 83]), tick_ms=250, step_ms=10)
            tick(g, 2000)
            record("edited", observe(g, 0))
            assert result["edited"]["step6"] == 1
            record("arm", capture(g, verified_save_key=(21, 2), observe_ms=500))
            record("confirm", capture(g, verified_save_key=(21, 2), observe_ms=2000))
            record("after_save", observe(g, 0))
            assert (result["after_save"]["step6"], result["after_save"]["level"]) == (
                1,
                83,
            )
            files = guest_files(g)
            assert files.begin()[0] == "ack"
            record("after_open", observe(g, 0))
            files.end()
            tick(g, 1000)
            record("after_close", observe(g, 0))
            record("same_pc_after_close", select(g, 0))
            assert result["same_pc_after_close"]["step6"] == 1
        assert file_hash(seed) == before_hash
        native = get_file(
            saved, base + "/Sessions/00_Probe.ncs", d / "native-after.ncs"
        )
        control = get_file(
            saved, base + "/Sessions/01_Control.ncs", d / "control-after.ncs"
        )
        sample = get_file(saved, base + "/PCM/00_Seed.wav", d / "sample-after.wav")
        assert (native[0x30E] & 63, native[0x316] & 63, native[0x28D30]) == (1, 0, 83)
        assert control == project and sample == wav(4800)
        record(
            "native_export",
            {
                "sha256": sha(native),
                "step6": native[0x30E] & 63,
                "step7": native[0x316] & 63,
                "level": native[0x28D30],
                "seed_unchanged": True,
                "control_exact": True,
                "pcm_exact": True,
            },
        )
        record("state", "characterized")


def edit_control(stage, renode, output):
    """Independent short test: same-slot PC against a later live addition."""
    assert file_hash(stage / "rhythm.bin") == APP_HASH
    assert file_hash(stage / "nor.bin") == NOR_HASH
    if output.exists():
        raise FileExistsError(output)
    result = {
        "scope": "Read-only synthetic stock 7474 seeded saved step. No native SAVE or file service.",
        "firmware_sha256": APP_HASH,
        "nor_sha256": NOR_HASH,
        "state": "unverified",
    }

    def record(label, value):
        result[label] = value
        output.write_text(json.dumps(result, indent=2) + "\n")
        print(label, value, flush=True)

    with tempfile.TemporaryDirectory(prefix="cb-stock-edit-control-") as tmp:
        d = Path(tmp)
        seed = build_card(d / "seed.img")
        raw = bytearray(native_project("Probe", slots=(0,)))
        raw[0x30E] = 1
        raw[0x28D30] = 83
        (d / "seeded.ncs").write_bytes(raw)
        subprocess.run(
            [
                "mcopy",
                "-o",
                "-i",
                str(seed),
                str(d / "seeded.ncs"),
                "::/Rhythm/01_CB Probe/Sessions/00_Probe.ncs",
            ],
            check=True,
        )
        before = file_hash(seed)
        with make_guest(
            stage_dir=stage,
            renode_bin=str(renode),
            server_script=prepare_edit_observer(d),
            itcm=True,
            startup_timeout=360,
            sd_image=seed,
        ) as g:
            tick(g, 4000)
            record("boot_saved", observe(g, 0))
            assert (result["boot_saved"]["step6"], result["boot_saved"]["level"]) == (
                1,
                83,
            )
            g.request({"cmd": "save_fixture_step7"})
            record("later_unsaved_add", observe(g, 0))
            assert result["later_unsaved_add"]["step7"] == 1
            record("same_pc_after_edit", select(g, 0))
        assert file_hash(seed) == before
        record("seed_unchanged", True)
        record("state", "characterized")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", required=True, type=Path)
    parser.add_argument("--renode", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--edit-control", action="store_true")
    args = vars(parser.parse_args())
    (edit_control if args.pop("edit_control") else run)(**args)
