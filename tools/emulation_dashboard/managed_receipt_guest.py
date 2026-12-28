"""Real stock 7474 file service after a manual native panel SAVE.
External bench observer supplies candidate response; NOT native protocol proof.
Synthetic SD only. No hardware or user data.
"""

import argparse
import json
import shutil
import sys
import tempfile
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for relative in (
    "tools",
    "tools/emulation_dashboard",
    "tools/rhythm-renode",
    "tools/rhythm-renode/native-save",
    "tests",
    "tests/bench",
    "tests/browser",
    "tests/firmware",
    "tests/rhythm",
    "tests/store",
    "tests/linked",
):
    sys.path.insert(0, str(REPO / relative))
import joined_guest
from live_usb_bridge import encode_midi_bytes_to_usb_packets as encode
from native_retention_probe import APP_HASH, NOR_HASH, PROJECT, WAV, guest_files
from native_retention_save_probe import SAVE_KEY
from native_save_trace import capture, file_hash
from rhythm_panel_transport import make_guest
from test_managed_original_pcm_identity import ManagedOriginalPCM
from test_managed_original_pcm_open import ManagedOriginalPCMOpen
from test_song_native_save_handshake_hub import PREFIX, knobs


def tick(g, ms):
    for i in range(0, ms, 250):
        g.tick(min(250, ms - i), 10)


def state(g):
    s = g.request({"cmd": "save_fixture_state"})
    print("guest state", s, flush=True)
    assert (
        s.get("ok")
        and s.get("pack") == 7
        and s.get("selector_slot") == 5
        and not s.get("running")
    ), s
    return s


def name_for(slot, kind):
    return f"{slot:02}_CB {kind} 06-0001.wav"


def prepare_passive_observer(folder):
    """Copy the existing server and make its diagnostic slot read selector-aware.

    This does not change the firmware or the shared source. The caller must
    establish the pinned stock app hash before starting the private server.
    """
    source = REPO / "tools/rhythm-renode"
    server = folder / "renode_usb_server.py"
    shutil.copyfile(source / server.name, server)
    fixture = source / "native_save_fixture.py"
    text = fixture.read_text()
    old = '    return {"ok": True, "pack": word(word(0x20006e24)) & 255,'
    if text.count(old) != 1:
        raise RuntimeError("Unexpected passive fixture layout")
    text = text.replace(
        old,
        """    obs = word(p + 0x44)
    flags = word(obs + 4)
    buffers = [word(obs + 12), word(obs + 16)]
    rows = [word(b + 44) & 255 for b in buffers]
    selected = rows[(flags >> 11) & 1]
    phobs = word(p + 0x48)
    phbuf = word(phobs + 12 + 4 * ((word(phobs + 4) >> 1) & 1))
    phase = int(bus.ReadByte(phbuf + 4))
    return {"observer_flags": flags, "observer_slot_buffers": rows, "selector_slot": selected, "phase": phase, "ok": True, "pack": word(word(0x20006e24)) & 255,""",
    )
    old = '            "step6": int(bus.ReadByte(store + 0x30e)) & 63,'
    if text.count(old) != 1:
        raise RuntimeError("Unexpected passive step fixture")
    text = text.replace(
        old, old + '\n            "step7": int(bus.ReadByte(store + 0x316)) & 63,'
    )
    (folder / fixture.name).write_text(text)
    return server


def run(stage, renode, observer_server, output, cold_audit=False):
    if (
        file_hash(stage / "rhythm.bin") != APP_HASH
        or file_hash(stage / "nor.bin") != NOR_HASH
    ):
        raise RuntimeError("Expected exact unmodified 7474 app and synthetic NOR")
    if output.exists():
        raise FileExistsError(output)
    if observer_server is None:
        with tempfile.TemporaryDirectory(prefix="cb-receipt-observer-") as tmp:
            return run(
                stage, renode, prepare_passive_observer(Path(tmp)), output, cold_audit
            )
    opts = {
        "stage_dir": stage,
        "renode_bin": str(renode),
        "server_script": observer_server,
        "itcm": True,
        "startup_timeout": 360,
    }
    report = {
        "scope": __doc__,
        "firmware_sha256": APP_HASH,
        "nor_sha256": NOR_HASH,
        "observer_response_is_not_native": True,
        "file_service_actual": True,
        "state": "unverified",
    }

    def checkpoint(msg):
        output.write_text(json.dumps(report, indent=2) + "\n")
        print(msg, flush=True)

    with tempfile.TemporaryDirectory(prefix="cb-stock-receipt-") as tmp:
        folder = Path(tmp)
        seed = joined_guest.card(folder)
        saved = folder / "after.img"
        seedhash = file_hash(seed)
        ManagedOriginalPCM.setUpClass()
        case = ManagedOriginalPCM(
            "test_original_save_records_two_exact_native_wav_identities"
        )
        try:
            hub = case.joined_rig()
            with make_guest(sd_image=seed, sd_output=saved, **opts) as g:
                tick(g, 4000)
                g.send_usb_midi(encode([207, 5]), tick_ms=250, step_ms=10)
                tick(g, 4750)
                report["before_edit"] = state(g)
                assert report["before_edit"]["step6"] == 0
                g.request({"cmd": "save_fixture_step6"})
                g.send_usb_midi(encode([176, 29, 83]), tick_ms=500, step_ms=10)
                tick(g, 1000)
                report["before_save"] = state(g)
                assert report["before_save"]["step6"] == 1
                report["arm"] = capture(g, verified_save_key=SAVE_KEY, observe_ms=500)
                report["confirm"] = capture(
                    g, verified_save_key=SAVE_KEY, observe_ms=2000
                )
                report["after_save"] = state(g)
                assert (
                    report["after_save"]["step6"] == 1
                    and report["after_save"]["level"] == 83
                )
                f = guest_files(g, 16)
                status, raw = f.read(PROJECT, 7, 5)
                assert (
                    status == ("ack", None)
                    and raw[0x30E] & 63 == 1
                    and raw[0x28D30] == 83
                )
                control = f.read(PROJECT, 7, 0)[1]
                initial_samples = {k: f.read(WAV, 7, k)[1] for k in (0, 1, 80)}
                receipt_crc = zlib.crc32(raw)
                report["already_saved_native_crc32"] = f"{receipt_crc:08x}"
                report["after_verified_read"] = state(g)
                checkpoint(
                    "Actual manual native SAVE observed and read back, now testing Buddy writer with bench-only result"
                )
                ops = []
                messages = []
                answer = hub.card.answer

                def route(msg):
                    if msg[:8] == PREFIX:
                        # This is an external lab observation of the already saved
                        # target, never a claim stock 7474 understands command 13.
                        ops.append(msg[8])
                        print("observer handshake", ops, flush=True)
                        if msg[8] == 0:
                            return [PREFIX + [1] + msg[9:]]
                        assert msg[8] == 2
                        status, current = guest_files(g, 16).read(PROJECT, 7, 5)
                        assert status == ("ack", None) and current == raw
                        state(g)
                        return [
                            PREFIX
                            + [3]
                            + msg[9:16]
                            + [0]
                            + [(receipt_crc >> i) & 127 for i in (28, 21, 14, 7, 0)]
                            + [247]
                        ]
                    if msg[:7] == knobs.FILES:
                        messages.append((msg[7], len(msg)))
                        print("guest file TX", msg[:21], len(msg), flush=True)
                        return joined_guest.files(g, msg)
                    return answer(msg)

                hub.fm1_turn("K4", -1)
                hub.pump(100)
                hub.fm1_tap("SEL")
                hub.fm1_tap("SEL")
                hub.card.answer = route
                assert hub.fm1_value("ns_probe") == 1
                hub.pump(100)
                hub.fm1_tap("SAVE")
                for _ in range(1200):
                    hub.pump(100)
                    if hub.fm1_value("ns_managed") in (2, 3) or hub.fm1_value(
                        "ns_refused"
                    ):
                        break
                report["observer_ops"] = ops
                report["actual_file_messages"] = messages
                report["host_managed"] = hub.fm1_value("ns_managed")
                report["host_refused"] = hub.fm1_value("ns_refused")
                report["host_pages"] = hub.fm1_value("ns_pcm_pages")
                report["host_verified"] = hub.fm1_value("ns_pcm_verified")
                checkpoint("Host managed state " + str(report["host_managed"]))
                assert (
                    ops == [0, 0, 2]
                    and report["host_managed"] == 2
                    and report["host_pages"] == 0
                    and report["host_verified"] == 1
                )
                actual_samples = {}
                if not cold_audit:
                    for slot, kind in ((2, "Parts"), (3, "Knobs"), (4, "Title")):
                        status, data = guest_files(g, 16).read(WAV, 7, slot)
                        assert status == ("ack", None)
                        actual_samples[slot] = (name_for(slot, kind), data)
                    assert guest_files(g).read(PROJECT, 7, 5) == (("ack", None), raw)
                    assert guest_files(g).read(PROJECT, 7, 0) == (
                        ("ack", None),
                        control,
                    )
                    assert all(
                        guest_files(g).read(WAV, 7, k) == (("ack", None), v)
                        for k, v in initial_samples.items()
                    )
                    report["warm_actual_archive_sizes"] = {
                        str(k): len(v[1]) for k, v in actual_samples.items()
                    }
                    report["warm_actual_archive_crc"] = {
                        str(k): f"{zlib.crc32(v[1]):08x}"
                        for k, v in actual_samples.items()
                    }
            assert file_hash(seed) == seedhash
            # Export, byte compare with actual service, then load into a fresh
            # compiled FM-1 Current Open test. No synthetic writer output.
            savedhash = file_hash(saved)
            native = joined_guest.extract(saved, joined_guest.TARGET)
            assert (
                native == raw
                and joined_guest.extract(saved, joined_guest.CONTROL) == control
            )
            for slot, kind in ((2, "Parts"), (3, "Knobs"), (4, "Title")):
                name = name_for(slot, kind)
                data = joined_guest.extract(saved, joined_guest.PACK + "/PCM/" + name)
                if not cold_audit:
                    assert actual_samples[slot] == (name, data)
                else:
                    actual_samples[slot] = (name, data)
            report["clean_export"] = True
            report["export_archive_sizes"] = {
                str(k): len(v[1]) for k, v in actual_samples.items()
            }
            report["export_archive_crc"] = {
                str(k): f"{zlib.crc32(v[1]):08x}" for k, v in actual_samples.items()
            }
            checkpoint("Managed writer complete; clean exported card available")
            if cold_audit:
                # Keep native and Buddy writer proof separate from the new guest
                # audit, and do not let a long-lived Renode socket become the
                # sole source of a cold acceptance result.
                with make_guest(sd_image=saved, **opts) as audit:
                    tick(audit, 4000)
                    audit.send_usb_midi(encode([207, 5]), tick_ms=250, step_ms=10)
                    tick(audit, 4750)
                    report["cold_native_before_file_service"] = state(audit)
                    assert report["cold_native_before_file_service"]["step6"] == 1
                    assert report["cold_native_before_file_service"]["level"] == 83
                    files = guest_files(audit, 16)
                    assert files.read(PROJECT, 7, 5) == (("ack", None), native)
                    assert files.read(PROJECT, 7, 0) == (("ack", None), control)
                    for slot, (_, data) in actual_samples.items():
                        assert files.read(WAV, 7, slot) == (("ack", None), data)
                    for slot, data in initial_samples.items():
                        assert files.read(WAV, 7, slot) == (("ack", None), data)
                assert file_hash(saved) == savedhash
                report["cold_actual_guest_readback"] = True
                checkpoint(
                    "Fresh stock guest loaded the native project and read all exported files"
                )
            fixture = joined_guest.SyntheticCard(knobs.BP_CARD)
            samples = dict(actual_samples)
            for slot, (name, data) in fixture.samples.items():
                prefix = f"{slot:02}_"
                name = prefix + name.removeprefix(prefix)
                data = joined_guest.extract(saved, joined_guest.PACK + "/PCM/" + name)
                assert initial_samples[slot] == data
                samples[slot] = (name, data)
            report["cold_export_exact"] = True
            # Independent verifier on actual exported files.
            assert case.cold_read(native, samples, (0, 1)) == "VERIFIED"
            report["cold_independent_receipt"] = True
            checkpoint(
                "Actual stock file-service archive read+export verified; compiling cold Open"
            )
            ManagedOriginalPCMOpen.setUpClass()
            cold = ManagedOriginalPCMOpen(
                "test_original_receipt_applies_real_frozen_parts_and_knobs"
            )
            try:
                cold.saved = samples
                cold.projects = {0: ("Control", control), 5: ("Walk Kit", native)}
                cold.cutoff = hub.join_cutoff
                cold.test_original_receipt_applies_real_frozen_parts_and_knobs()
                report["cold_compiled_open"] = True
            finally:
                cold.doCleanups()
                ManagedOriginalPCMOpen.doClassCleanups()
            assert file_hash(saved) == savedhash
            report["state"] = "stock-manual-save-observed-real-receipt-writes-cold-open"
            checkpoint(report["state"])
        except Exception as e:
            report["error"] = repr(e)
            checkpoint("FAILED " + repr(e))
            raise
        finally:
            case.doCleanups()
            ManagedOriginalPCM.doClassCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--renode", type=Path, required=True)
    parser.add_argument(
        "--observer-server",
        type=Path,
        help="Optional existing passive selector-aware stock observer; default creates a private copy",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--cold-audit",
        action="store_true",
        help="Optional fresh-guest audit after closing the writer (experimental)",
    )
    run(**vars(parser.parse_args()))
