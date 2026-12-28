"""Disposable 7474 proof of a *copy* of the native file to an empty project.

This is not native SAVE, a live project restore, or a physical-card tool.
The CLI builds its own synthetic seed and verifies the pinned app/NOR;
it never accepts a caller-supplied card image. Warm readback alone is
not retained evidence: start a second guest from the exported SD.
"""
import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

from rhythm_file_replace_probe import (
    FILE,
    PROJECT,
    WAV,
    Files,
    build_card,
    native_project,
    wav,
)

ROOT = Path(__file__).resolve().parents[2]
APP_HASH = "726cec727bbb2c7e10b24886b8d6661d01ad82f8f55639e5d378dd6d7d2fad43"
NOR_HASH = "e708366c81067fd364a8fa299b9662fe65da5eefa5b4be604e4564126240481c"
SOURCE, TARGET = 0, 1
SOURCE_NAME, TARGET_NAME = "00_Probe.ncs", "01_Retained.ncs"
PCM_NAME, PCM_TARGET_NAME = "00_Seed.wav", "01_Control.wav"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class StrictFiles(Files):
    """The probe only accepts an ordered complete unique directory."""
    def directory(self, kind=2, pack=None):
        if self.begin()[0] != "ack":
            return False, {}
        rows, count = {}, None
        try:
            got = self._io([11, 2] if kind == 2 else [11, kind, pack, 2])
            for _ in range(200):
                for m in got:
                    if len(m) < 10 or m[7] not in (11, 12):
                        continue
                    if m[8] != kind or (kind != 2 and (len(m) < 12 or m[9] != pack)):
                        return False, {}
                    if m[7] == 11:
                        if count is not None or len(m) != (11 if kind == 2 else 13):
                            return False, {}
                        count = m[9] if kind == 2 else m[10] + 128 * m[11]
                        if count > (32 if kind == 2 else 64 if kind == PROJECT else 128):
                            return False, {}
                    else:
                        at = 9 if kind == 2 else 10
                        slot = m[at]
                        if count is None or slot in rows or len(rows) >= count:
                            return False, {}
                        name = bytes(m[at + 1:-1]).rstrip(b"\0").decode("latin-1")
                        if not name or slot >= (32 if kind == 2 else 64 if kind == PROJECT else 128):
                            return False, {}
                        rows[slot] = name
                if count is not None and len(rows) == count:
                    # Briefly drain any extra duplicate or unexpected row.
                    extra = [m for m in self._tick() if len(m) > 7 and m[:7] == FILE and m[7] in (11, 12)]
                    return not extra, rows if not extra else {}
                got = [m for m in self._tick() if m[:7] == FILE]
            return False, {}
        finally:
            self.end()


def inspect(files, *, complete=False, kind=PROJECT):
    ok, packs = files.directory()
    if not ok or len(packs) != 1 or list(packs.values()) != ["01_CB Probe"]:
        return None
    pack = next(iter(packs))
    expected = {SOURCE: SOURCE_NAME, **({TARGET: TARGET_NAME} if complete and kind == PROJECT else {})}
    if files.directory(PROJECT, pack) != (True, expected):
        return None
    pcm_expected = {0: PCM_NAME, **({TARGET: PCM_TARGET_NAME} if complete and kind == WAV else {})}
    if files.directory(WAV, pack) != (True, pcm_expected):
        return None
    source = native_project("Probe", slots=(0,))
    if files.read(PROJECT, pack, SOURCE) != (("ack", None), source):
        return None
    if files.read(WAV, pack, 0) != (("ack", None), wav(4800)):
        return None
    if complete and files.read(kind, pack, TARGET) != (("ack", None), source if kind == PROJECT else wav(4800)):
        return None
    return pack, source


def copy_once(files, kind=PROJECT):
    proof = inspect(files)
    if proof is None:
        return {"state": "preflight-refused"}
    pack, source = proof
    payload = source if kind == PROJECT else wav(4800)
    steps = files.write(kind, pack, TARGET, payload, TARGET_NAME if kind == PROJECT else PCM_TARGET_NAME)
    if not steps or any(v != "ack" for v in steps.values()) or steps.get("name") != "ack":
        return {"state": "copy-unverified", "steps": steps}
    result = inspect(files, complete=True, kind=kind)
    if result != proof:
        return {"state": "copy-unverified", "steps": steps}
    return {"state": "warm-copy-verified", "steps": steps, "project_sha256": sha(source),
            "copied_sha256": sha(payload)}


def audit_after_copy(files, kind=PROJECT):
    """Read-only evidence from a fresh process even if the write failed."""
    ok, packs = files.directory()
    result = {"pack_directory_complete": ok, "packs": packs}
    if not ok or len(packs) != 1 or list(packs.values()) != ["01_CB Probe"]:
        result["verified"] = False
        return result
    pack = next(iter(packs))
    projects_ok, projects = files.directory(PROJECT, pack)
    pcm_ok, pcm = files.directory(WAV, pack)
    result.update(project_directory_complete=projects_ok, projects=projects,
                  pcm_directory_complete=pcm_ok, pcm=pcm)
    source_project = native_project("Probe", slots=(0,))
    source_pcm = wav(4800)
    result["source_project_exact"] = files.read(PROJECT, pack, SOURCE) == (("ack", None), source_project)
    result["source_pcm_exact"] = files.read(WAV, pack, SOURCE) == (("ack", None), source_pcm)
    target_dir = projects if kind == PROJECT else pcm
    if TARGET in target_dir:
        state, raw = files.read(kind, pack, TARGET)
        result["target_status"] = state[0]
        if raw is not None:
            result["target_size"] = len(raw)
            result["target_sha256"] = sha(raw)
            result["target_exact"] = state[0] == "ack" and raw == (
                source_project if kind == PROJECT else source_pcm)
    else:
        result["target_status"] = "not-listed"
    expected_projects = {SOURCE: SOURCE_NAME, **({TARGET: TARGET_NAME} if kind == PROJECT else {})}
    expected_pcm = {SOURCE: PCM_NAME, **({TARGET: PCM_TARGET_NAME} if kind == WAV else {})}
    result["verified"] = bool(projects_ok and pcm_ok and projects == expected_projects and
                              pcm == expected_pcm and result["source_project_exact"] and
                              result["source_pcm_exact"] and result.get("target_exact"))
    return result


def guest_files(guest, pace_packets=0):
    from live_usb_bridge import decode_usb_midi_sysex, encode_midi_bytes_to_usb_packets
    partial = []
    def send(message):
        packets = encode_midi_bytes_to_usb_packets(message)
        if not pace_packets or len(packets) <= pace_packets:
            return decode_usb_midi_sysex(guest.send_usb_midi(packets, tick_ms=20, step_ms=10), partial)
        received = []
        # Preserve one complete SysEx byte stream but service the guest's
        # USB endpoint between bounded batches. No protocol retry.
        for at in range(0, len(packets), pace_packets):
            received.extend(decode_usb_midi_sysex(
                guest.send_usb_midi(packets[at:at + pace_packets], tick_ms=10, step_ms=5), partial))
        return received

    return StrictFiles(send, lambda: decode_usb_midi_sysex(guest.tick(20, 10), partial))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", required=True, type=Path)
    parser.add_argument("--renode")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--control-wav", action="store_true", help="copy only the seed PCM in a separate synthetic run")
    parser.add_argument("--pace-packets", type=int, default=0, help="service guest between groups of 1..128 USB-MIDI packets")
    args = parser.parse_args()
    if not 0 <= args.pace_packets <= 128:
        parser.error("pace-packets must be 0..128")
    if sha((args.stage / "rhythm.bin").read_bytes()) != APP_HASH or sha(
            (args.stage / "nor.bin").read_bytes()) != NOR_HASH:
        parser.error("expected pinned 7474 app and synthetic NOR")
    sys.path.insert(0, str(ROOT / "tools/rhythm-renode"))
    from rhythm_panel_transport import make_guest
    kind = WAV if args.control_wav else PROJECT
    with args.out.open("x", encoding="utf-8") as out, tempfile.TemporaryDirectory(prefix="cb-native-copy-") as work:
        seed = build_card(Path(work) / "seed.img")
        exported = Path(work) / "copy.img"
        original = sha(seed.read_bytes())
        kwargs = {"stage_dir": args.stage.resolve(), "itcm": True, "startup_timeout": 360}
        if args.renode:
            kwargs["renode_bin"] = args.renode
        with make_guest(sd_image=seed, sd_output=exported, **kwargs) as guest:
            guest.tick(4000)
            report = copy_once(guest_files(guest, args.pace_packets), kind=kind)
        if sha(seed.read_bytes()) != original or sha((args.stage / "nor.bin").read_bytes()) != NOR_HASH:
            raise RuntimeError("seed changed")
        report["seed_sha256"] = original
        report["exported_sha256"] = sha(exported.read_bytes())
        report["kind"] = kind
        report["pace_packets"] = args.pace_packets
        if report["state"] != "preflight-refused":
            with make_guest(sd_image=exported, **kwargs) as guest:
                guest.tick(4000)
                report["cold_audit"] = audit_after_copy(guest_files(guest), kind=kind)
            report["state"] = ("cold-copy-verified" if report["state"] == "warm-copy-verified" and
                               report["cold_audit"]["verified"] else "cold-copy-unverified")
            if sha(exported.read_bytes()) != report["exported_sha256"]:
                raise RuntimeError("export changed on nonpersistent cold verification")
        if sha(seed.read_bytes()) != original or sha((args.stage / "nor.bin").read_bytes()) != NOR_HASH:
            raise RuntimeError("seed changed after cold verification")
        json.dump(report, out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
