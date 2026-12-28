"""Retain before editing, then save on the pinned stock 7474 guest (#1231).

All storage is generated here. No owner card, physical MIDI, remote SAVE,
firmware patch, or Buddy transaction. Cold file readback and explicit guest
selection are scored separately from the panel SAVE trace.
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rhythm-renode"))

from live_usb_bridge import encode_midi_bytes_to_usb_packets as encode
from native_retention_probe import (
    APP_HASH,
    NOR_HASH,
    PROJECT,
    SOURCE,
    SOURCE_NAME,
    TARGET,
    TARGET_NAME,
    WAV,
    build_card,
    copy_once,
    guest_files,
    inspect,
    native_project,
    sha,
    wav,
)
from native_save_trace import capture, file_hash
from rhythm_panel_transport import make_guest

PACK = 2
SAVE_KEY = (21, 2)
STEP, LEVEL = 0x30E, 0x28D30


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def live(guest, slot, step, level):
    state = guest.request({"cmd": "save_fixture_state"})
    require(state.get("ok") and tuple(state.get(k) for k in
            ("pack", "slot", "running", "step6")) == (PACK, slot, 0, step) and
            state.get("level") in (level if isinstance(level, tuple) else (level,)),
            f"Unexpected live guest state: {state}")
    return state


def cold_audit(files):
    """Independent saved-file check; never infer loaded RAM from a file."""
    directory = files.directory(PROJECT, PACK)
    require(directory == (True, {SOURCE: SOURCE_NAME, TARGET: TARGET_NAME}),
            "Unexpected cold project directory")
    require(files.directory(WAV, PACK) == (True, {0: "00_Seed.wav"}),
            "Unexpected cold sample directory")
    old = native_project("Probe", slots=(0,))
    status, new = files.read(PROJECT, PACK, SOURCE)
    require(status[0] == "ack" and new is not None and len(new) == len(old),
            "New native file unavailable")
    require(new != old and (new[STEP] & 63) == 1 and new[LEVEL] == 83,
            "Native edits missing after cold read")
    require(files.read(PROJECT, PACK, TARGET) == (("ack", None), old),
            "Retained native project differs")
    require(files.read(WAV, PACK, 0) == (("ack", None), wav(4800)),
            "Seed PCM changed")
    return {"projects": directory[1], "new_sha256": sha(new), "new_size": len(new),
            "step6": new[STEP] & 63, "level": new[LEVEL],
            "old_sha256": sha(old), "retained_exact": True, "pcm_exact": True}


def panel_save(guest):
    """No file-service operation is allowed between this edit and SAVE."""
    report = {"before_edit": live(guest, SOURCE, 0, 100)}
    guest.request({"cmd": "save_fixture_step6"})
    report["after_pad"] = live(guest, SOURCE, 1, 100)
    guest.send_usb_midi(encode([176, 29, 83]), tick_ms=500, step_ms=10)
    guest.tick(1000, 10)
    report["before_save"] = live(guest, SOURCE, 1, (100, 83))
    report["arm"] = capture(guest, verified_save_key=SAVE_KEY, observe_ms=500)
    report["after_arm"] = live(guest, SOURCE, 1, (report["before_save"]["level"], 83))
    report["confirm"] = capture(guest, verified_save_key=SAVE_KEY, observe_ms=2000)
    report["after_confirm"] = live(guest, SOURCE, 1, 83)
    return report


def select(guest, slot, step, level):
    guest.send_usb_midi(encode([207, slot]), tick_ms=1000, step_ms=10)
    return live(guest, slot, step, level)


def run(stage, renode, out):
    require(file_hash(stage / "rhythm.bin") == APP_HASH and file_hash(stage / "nor.bin") == NOR_HASH,
            "Expected pinned 7474 app and synthetic NOR")
    opts = {"stage_dir": stage.resolve(), "itcm": True, "startup_timeout": 360}
    if renode:
        opts["renode_bin"] = renode
    report = {"scope": __doc__.splitlines()[0], "firmware_sha256": APP_HASH,
              "nor_sha256": NOR_HASH, "state": "unverified"}
    with out.open("x", encoding="utf-8") as f, tempfile.TemporaryDirectory(prefix="cb-retain-before-edit-") as tmp:
        root = Path(tmp)
        seed, retained, saved = build_card(root / "seed.img"), root / "retained.img", root / "saved.img"
        seed_hash = file_hash(seed)

        def checkpoint():
            f.seek(0)
            json.dump(report, f, indent=2)
            f.write("\n")
            f.truncate()
            f.flush()

        try:
            with make_guest(sd_image=seed, sd_output=retained, **opts) as guest:
                guest.tick(4000)
                report["copy"] = copy_once(guest_files(guest, 16))
                require(report["copy"]["state"] == "warm-copy-verified", "Retention copy unverified")
            print("Warm copy verified", flush=True)
            require(file_hash(seed) == seed_hash, "Original seed changed")
            retained_hash = file_hash(retained)
            checkpoint()
            with make_guest(sd_image=retained, sd_output=saved, **opts) as guest:
                guest.tick(4000)
                require(inspect(guest_files(guest), complete=True) is not None, "Cold retained copy differs")
                report["cold_before_edit_verified"] = True
                report["panel"] = panel_save(guest)
            require(file_hash(retained) == retained_hash, "Retained seed changed")
            print("Panel SAVE completed; auditing captured storage", flush=True)
            checkpoint()
            saved_hash = file_hash(saved)
            with make_guest(sd_image=saved, **opts) as guest:
                guest.tick(4000)
                report["cold_initial_live"] = guest.request({"cmd": "save_fixture_state"})
                report["cold_file"] = cold_audit(guest_files(guest))
                report["state"] = "cold-file-verified"
                checkpoint()
                # Deliberate guest-only selections, never automatic production PC.
                report["cold_select_old"] = select(guest, TARGET, 0, 100)
                report["cold_select_new"] = select(guest, SOURCE, 1, 83)
            require(file_hash(saved) == saved_hash, "Nonpersistent cold audit changed exported image")
            require(file_hash(seed) == seed_hash and file_hash(retained) == retained_hash and
                    file_hash(stage / "nor.bin") == NOR_HASH, "Synthetic source storage changed")
            report["input_images_unchanged"] = True
            report["state"] = "cold-file-and-selection-verified"
        except Exception as exc:
            report["error"] = str(exc)
            raise
        finally:
            checkpoint()
            print(report["state"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", required=True, type=Path)
    parser.add_argument("--renode")
    parser.add_argument("--out", required=True, type=Path)
    run(**vars(parser.parse_args()))
