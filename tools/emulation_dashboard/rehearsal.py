"""Connection Rehearsal state machine and fixture/live-emulator runner for the Firmware Bench."""
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
from threading import Lock
import zlib

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_HOST_BIN = REPO_ROOT / "firmware/build/host/circuitbuddy_host"
RHYTHM_RENODE_DIR = REPO_ROOT / "tools/rhythm-renode"

PREFIX = [240, 0, 32, 41, 1, 99, 3]
EVIDENCE_LABELS = ("fixture", "live_emulators", "physical_hardware")

RUNNER_MODES = (
    {"id": "fixture", "label": "Fixture"},
    {"id": "live_emulators", "label": "Live Emulators (1:1 Renode + FM-1)"},
)
RUNNER_MODE_MAP = {item["id"]: item for item in RUNNER_MODES}
LIVE_EXECUTABLE_STEPS = frozenset({"hold_env", "connect_rhythm", "read_disposable_pack"})

MODES = (
    {
        "id": "pc_bridge",
        "label": "PC bridge",
        "audio_note": "Browser/PC bridge routes MIDI between FM-1 and Circuit Rhythm.",
    },
    {
        "id": "direct_usb",
        "label": "Direct USB",
        "audio_note": "Standalone USB-C OTG: connect FM-1 analog out -> Rhythm audio in.",
    },
    {
        "id": "powered_dock",
        "label": "Powered dock",
        "audio_note": "Powered USB-C dock/hub: connect FM-1 analog out -> Rhythm audio in and verify dock power.",
    },
)
MODE_MAP = {item["id"]: item for item in MODES}


def _frame(data):
    wire = bytes([*data, 247])
    script = []
    for pos in range(0, len(wire), 3):
        tail = wire[pos:pos + 3]
        cin = 4 if pos + 3 < len(wire) else 4 + len(tail)
        script.append("usbh pkt " + bytes([cin]).hex() + tail.ljust(3, b"\0").hex())
        if pos % 120 == 117:
            script.append("wait 20")
    return script + ["wait 20"]


def _nib(n):
    return [(n >> i) & 15 for i in range(28, -1, -4)]


def _file_frames(kind, slot, data, bad_crc=False):
    handle = [kind, 1, slot]
    yield _frame(PREFIX + [4])
    yield _frame(PREFIX + [1] + _nib(0) + handle + [1] + _nib(len(data)))
    count = 1
    for pos in range(0, len(data), 8192):
        block = data[pos:pos + 8192]
        encoded = []
        for i in range(0, len(block), 7):
            group = block[i:i + 7]
            encoded.append(sum((b >> 7) << bit for bit, b in enumerate(group)))
            encoded.extend(b & 127 for b in group)
        yield _frame(PREFIX + [2] + _nib(count) + handle + encoded)
        count += 1
    yield _frame(PREFIX + [3] + _nib(count) + handle + _nib(zlib.crc32(data) ^ int(bad_crc)))


def _file_read(kind, slot, data, bad_crc=False):
    return [line for block in _file_frames(kind, slot, data, bad_crc) for line in block]


def _listing(kind, id_, name):
    return (_frame(PREFIX + [4]) + _frame(PREFIX + [11, kind, 1, 1, 0]) +
            _frame(PREFIX + [12, kind, 1, id_, *name.encode()]))


def _settings():
    return _frame(PREFIX[:6] + [9, *range(8), *([0] * 10), 1])


def _native_project(kick_slot=37):
    data = bytearray(0x29484)
    struct.pack_into("<4sI", data, 0, b"RUSE", len(data))
    data[0x28cec] = kick_slot
    data[0x28d22] = 127
    return data


def _kick_wave(first_pair=(-32768, 32767)):
    fmt = struct.pack("<HHIIHH", 1, 1, 48000, 96000, 2, 16)
    pcm = struct.pack("<200h", *first_pair, *([0] * 198))
    chunks = b"fmt " + struct.pack("<I", 16) + fmt + b"JUNK\1\0\0\0X\0data" + struct.pack("<I", len(pcm)) + pcm
    return b"RIFF" + struct.pack("<I", len(chunks) + 4) + b"WAVE" + chunks


def title_checksum(title):
    checksum = 0
    for b in title.encode():
        checksum = (31 * checksum + b) & 0x7fffffff
    return checksum


def _summarize_sysex(raw_bytes):
    if raw_bytes[:7] == PREFIX:
        cmd = raw_bytes[7] if len(raw_bytes) > 7 else -1
        names = {
            1: "Novation SysEx: File read open",
            2: "Novation SysEx: File data block",
            3: "Novation SysEx: File read EOF",
            4: "Novation SysEx: File session ack",
            5: "Novation SysEx: File session refused",
            11: "Novation SysEx: Directory list",
            12: "Novation SysEx: Directory entry",
            64: "Novation SysEx: File session begin",
            65: "Novation SysEx: File session end",
        }
        return names.get(cmd, f"Novation SysEx cmd {cmd}")
    if raw_bytes[:6] == PREFIX[:6] and len(raw_bytes) > 6:
        if raw_bytes[6] == 73:
            return "Novation SysEx: Settings / identity query"
        if raw_bytes[6] == 9:
            return "Novation SysEx: Settings reply"
    return "SysEx (" + " ".join(f"{b:02X}" for b in raw_bytes[:8]) + (" ..." if len(raw_bytes) > 8 else "") + ")"


def _import_live_bridge():
    if str(RHYTHM_RENODE_DIR) not in sys.path:
        sys.path.insert(0, str(RHYTHM_RENODE_DIR))
    import live_usb_bridge
    return live_usb_bridge


def _live_available(host_bin=DEFAULT_HOST_BIN):
    try:
        bridge_mod = _import_live_bridge()
        return bool(bridge_mod.live_emulators_available(host_bin=host_bin))
    except (ImportError, OSError):
        return False


def parse_live_rounds_trace(rounds, step_id):
    """Build bidirectional MIDI trace entries from run_live_exchange rounds."""
    bridge_mod = _import_live_bridge()
    trace = []
    seq = 1
    for rnd in rounds or ():
        for key, direction in (("fm1_to_rhythm", "FM-1 -> Rhythm"), ("rhythm_to_fm1", "Rhythm -> FM-1")):
            for msg in bridge_mod.decode_usb_midi_sysex(rnd.get(key, ())):
                trace.append({
                    "seq": seq,
                    "step_id": step_id,
                    "direction": direction,
                    "channel": "USBH",
                    "hex": " ".join(f"{b:02X}" for b in msg),
                    "summary": _summarize_sysex(msg),
                })
                seq += 1
    return trace


def _has_sd_refusal(rounds):
    bridge_mod = _import_live_bridge()
    for rnd in rounds or ():
        for msg in bridge_mod.decode_usb_midi_sysex(rnd.get("rhythm_to_fm1", ())):
            if msg[:8] == [240, 0, 32, 41, 1, 99, 3, 5]:
                return True
    return False


def parse_usbh_trace(midi_text, step_id):
    """Extract USBH SysEx messages from circuitbuddy_host midi_out.txt."""
    messages, current = [], []
    for triple in re.findall(r"ms: ([0-9A-F]{2} [0-9A-F]{2} [0-9A-F]{2}) -> USBH", midi_text):
        for value in bytes.fromhex(triple):
            if value == 240:
                current = [value]
            elif current:
                current.append(value)
                if value == 247:
                    messages.append(current)
                    current = []
    trace = []
    for idx, msg in enumerate(messages, start=1):
        trace.append({
            "seq": idx,
            "step_id": step_id,
            "direction": "FM-1 -> Rhythm",
            "channel": "USBH",
            "hex": " ".join(f"{b:02X}" for b in msg),
            "summary": _summarize_sysex(msg),
        })
    return trace


def _build_fixture_scripts():
    tap = ["usbh midi AF 77 01", "wait 50"]
    pack_one = "04_Backbeat.ncs"
    sample_one = "37_Backbeat Kick.wav"
    wave_one = _kick_wave()
    ack, header, payload, eof = _file_frames(5, 38, _kick_wave((-32768, -32768)))
    cut = len(payload) // 2
    pack_two = "09_Second.ncs"
    sample_two = "52_New.wav"
    wave_two = _kick_wave((32767, 32767))

    s_hold_env = ["wait 60", "press ENV", "wait 1300", "release ENV", "expect direct_connected 0"]
    s_connect = ["usbh plug Circuit_Rhythm", "wait 220", "expect direct_connected 1"]
    s_read_pack = (
        tap + _settings() + _listing(3, 4, pack_one) + ["expect direct_job 3"] +
        _file_read(3, 4, _native_project(37)) + _listing(5, 37, sample_one) +
        ["expect direct_job 5"] + _file_read(5, 37, wave_one)
    )
    s_tap_row = [
        "expect cb_page 8",
        "expect direct_slot 37",
        "expect direct_peak 127",
        f"expect direct_title {title_checksum(sample_one)}",
        "expect direct_job 0",
    ]
    s_unplug = (
        ["usbh midi B0 08 26", "wait 40"] + tap + _settings() +
        _listing(5, 38, "38_Interrupted.wav") + ack + header + payload[:cut] +
        ["wait 40", "expect direct_job 5", "usbh unplug", "wait 60",
         "expect direct_connected 0", "expect direct_job 0",
         "expect direct_slot 37", "expect direct_peak 127",
         f"expect direct_title {title_checksum(sample_one)}"]
    )
    s_reconnect = (
        ["usbh plug Circuit_Rhythm", "wait 220", "expect direct_connected 1"] +
        payload[cut:] + eof + ["expect direct_job 0", "expect direct_slot 37"] +
        tap + _settings() + _listing(3, 9, pack_two) +
        _file_read(3, 9, _native_project(52)) + _listing(5, 52, sample_two) +
        _file_read(5, 52, wave_two) +
        ["expect direct_job 0", "expect direct_slot 52", "expect direct_peak 16383",
         f"expect direct_title {title_checksum(sample_two)}"]
    )
    return {
        "hold_env": s_hold_env,
        "connect_rhythm": s_connect,
        "read_disposable_pack": s_read_pack,
        "tap_drum_row": s_tap_row,
        "unplug_during_read": s_unplug,
        "reconnect_repeat_read": s_reconnect,
    }


STEPS = (
    {
        "id": "hold_env",
        "phase": "boot_and_connect",
        "phase_title": "Boot and connect",
        "title": "Hold ENV -> Looking for Rhythm",
        "description": "Hold ENV for 1.3 s on FM-1 to enter USB host discovery.",
        "requires_pc_bridge": False,
        "executable_fixture": True,
        "lcd_status": "Looking for Rhythm",
        "pack_name": "",
        "sample_name": "",
    },
    {
        "id": "connect_rhythm",
        "phase": "boot_and_connect",
        "phase_title": "Boot and connect",
        "title": "Cold/hot plug Circuit Rhythm -> Rhythm connected",
        "description": "Connect Circuit Rhythm over USB; verify FM-1 enters Rhythm connected.",
        "requires_pc_bridge": False,
        "executable_fixture": True,
        "lcd_status": "Rhythm connected",
        "pack_name": "",
        "sample_name": "",
    },
    {
        "id": "read_disposable_pack",
        "phase": "read_before_writing",
        "phase_title": "Read before writing",
        "title": "Buddy Grid on disposable pack (pack name & slot)",
        "description": "Read disposable pack 04_Backbeat.ncs and slot 37 without writing to the SD card.",
        "requires_pc_bridge": False,
        "executable_fixture": True,
        "lcd_status": "Pack read: 04_Backbeat.ncs",
        "pack_name": "04_Backbeat.ncs",
        "sample_name": "37_Backbeat Kick.wav",
    },
    {
        "id": "tap_drum_row",
        "phase": "read_before_writing",
        "phase_title": "Read before writing",
        "title": "Tap drum row -> sample name & waveform on FM-1",
        "description": "Tap drum row 1 (AF 77 01) and verify sample name, slot 37, and peak 127 on FM-1.",
        "requires_pc_bridge": False,
        "executable_fixture": True,
        "lcd_status": "37_Backbeat Kick.wav",
        "pack_name": "04_Backbeat.ncs",
        "sample_name": "37_Backbeat Kick.wav",
    },
    {
        "id": "track2_follow",
        "phase": "play_as_one_machine",
        "phase_title": "Play it as one machine",
        "title": "Track 2 -> FM-1 follows",
        "description": "Select Track 2 on Buddy Grid and confirm FM-1 follows the active slot/engine.",
        "requires_pc_bridge": True,
        "executable_fixture": False,
        "lcd_status": "Track 2 Follow",
        "pack_name": "04_Backbeat.ncs",
        "sample_name": "37_Backbeat Kick.wav",
    },
    {
        "id": "wts_both_faces",
        "phase": "play_as_one_machine",
        "phase_title": "Play it as one machine",
        "title": "WTS from both faces & FX follows WTS",
        "description": "Control WTS from both FM-1 and Rhythm faces, verify FX follows WTS, then return to kit.",
        "requires_pc_bridge": True,
        "executable_fixture": False,
        "lcd_status": "WTS / FX Follow",
        "pack_name": "04_Backbeat.ncs",
        "sample_name": "37_Backbeat Kick.wav",
    },
    {
        "id": "back_to_kit_overlap",
        "phase": "play_as_one_machine",
        "phase_title": "Play it as one machine",
        "title": "Back to kit: Track 1 kick+cymbal overlap + Track 8 Rings",
        "description": "Return to kit; play kick+cymbal overlap on Buddy Track 1 while Rings plays on native Track 8.",
        "requires_pc_bridge": True,
        "executable_fixture": False,
        "lcd_status": "Kit + Track 8 Rings",
        "pack_name": "04_Backbeat.ncs",
        "sample_name": "37_Backbeat Kick.wav",
    },
    {
        "id": "unplug_during_read",
        "phase": "break_on_purpose",
        "phase_title": "Break it on purpose",
        "title": "Unplug holding note & during read -> no stuck notes or stale pack names",
        "description": "Interrupt an in-flight WAV read with unplug; verify job clears and last valid slot 37 stays intact.",
        "requires_pc_bridge": False,
        "executable_fixture": True,
        "lcd_status": "Rhythm unplugged",
        "pack_name": "04_Backbeat.ncs",
        "sample_name": "37_Backbeat Kick.wav",
    },
    {
        "id": "reconnect_repeat_read",
        "phase": "break_on_purpose",
        "phase_title": "Break it on purpose",
        "title": "Reconnect & repeat read",
        "description": "Plug Circuit Rhythm back in, reject stale EOF, and read 09_Second.ncs -> 52_New.wav.",
        "requires_pc_bridge": False,
        "executable_fixture": True,
        "lcd_status": "52_New.wav",
        "pack_name": "09_Second.ncs",
        "sample_name": "52_New.wav",
    },
    {
        "id": "save_cold_reopen",
        "phase": "break_on_purpose",
        "phase_title": "Break it on purpose",
        "title": "Save & cold reopen last on spare copy only",
        "description": "Save and cold-reopen on a spare copy only; never write to the Rhythm SD card.",
        "requires_pc_bridge": True,
        "executable_fixture": False,
        "lcd_status": "Spare copy cold reopen",
        "pack_name": "09_Second.ncs",
        "sample_name": "52_New.wav",
    },
)


def run_host_fixture(script, host_bin=DEFAULT_HOST_BIN):
    """Run a script against circuitbuddy_host and return expectations, MIDI trace, and PNG bytes."""
    with tempfile.TemporaryDirectory(prefix="cb-rehearsal-") as tmp:
        tmp_path = Path(tmp)
        script_path = tmp_path / "rehearsal.txt"
        shot_name = "lcd.png"
        probe_lines = [
            "expect direct_connected >-1",
            "expect direct_job >-1",
            "expect cb_page >-1",
            "expect direct_slot >-1",
            "expect direct_peak >-1",
            "expect direct_title >-1",
            f"shot {shot_name}",
        ]
        script_path.write_text("\n".join([*script, *probe_lines]))
        proc = subprocess.run(
            [str(host_bin), str(script_path), tmp],
            cwd=tmp,
            capture_output=True,
            text=True,
            timeout=20,
        )
        midi_path = tmp_path / "midi_out.txt"
        midi_text = midi_path.read_text() if midi_path.exists() else ""
        shot_path = tmp_path / shot_name
        png_bytes = shot_path.read_bytes() if shot_path.is_file() else None
        probes = {}
        for name, val in re.findall(r"^\s*ok (\w+) == (-?\d+)", proc.stdout, re.M):
            probes[name] = int(val)
        return {
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
            "midi_text": midi_text,
            "png_bytes": png_bytes,
            "probes": probes,
        }


class RehearsalSession:
    """Thread-safe state machine for the Connection Rehearsal walkthrough."""

    def __init__(self, host_bin=None, runner=None, live_runner=None, runner_mode="fixture"):
        if runner_mode not in RUNNER_MODE_MAP:
            raise ValueError(f"Unknown rehearsal runner mode: {runner_mode}")
        self.host_bin = Path(host_bin) if host_bin is not None else DEFAULT_HOST_BIN
        self.runner = runner or run_host_fixture
        self.live_runner = live_runner
        self._live_bridge = None
        self.fixture_scripts = _build_fixture_scripts()
        self.lock = Lock()
        self._reset_locked(mode="direct_usb", runner_mode=runner_mode)

    def _reset_locked(self, mode, runner_mode=None):
        self.mode = mode
        if runner_mode is not None:
            self.runner_mode = runner_mode
        self.current_index = -1
        self.revision = 0
        self.lcd_png = None
        self.step_results = {}
        self.midi_trace = []
        self.lcd = {
            "status_text": "Standby — click Next step to begin",
            "connected": False,
            "job": 0,
            "page": 0,
            "pack_name": "",
            "sample_name": "",
            "slot": 0,
            "peak": 0,
            "image_url": None,
            "revision": 0,
        }
        self.rhythm = {
            "connected": False,
            "pack_name": "",
            "slot": 0,
            "sample_name": "",
            "mode_note": MODE_MAP[mode]["label"],
        }

    def close(self):
        with self.lock:
            self._close_live_bridge_locked()

    def _close_live_bridge_locked(self):
        if self._live_bridge is not None:
            try:
                self._live_bridge.close()
            finally:
                self._live_bridge = None

    def set_mode(self, mode):
        if mode not in MODE_MAP:
            raise ValueError(f"Unknown rehearsal mode: {mode}")
        with self.lock:
            self.mode = mode
            self.rhythm["mode_note"] = MODE_MAP[mode]["label"]
            if 0 <= self.current_index < len(STEPS):
                self._evaluate_current_locked()
            return self._snapshot_locked()

    def set_runner_mode(self, runner_mode):
        if runner_mode not in RUNNER_MODE_MAP:
            raise ValueError(f"Unknown rehearsal runner mode: {runner_mode}")
        with self.lock:
            self.runner_mode = runner_mode
            if 0 <= self.current_index < len(STEPS):
                self._evaluate_current_locked()
            return self._snapshot_locked()

    def reset(self):
        with self.lock:
            self._reset_locked(mode=self.mode, runner_mode=self.runner_mode)
            return self._snapshot_locked()

    def next_step(self):
        with self.lock:
            if self.current_index + 1 < len(STEPS):
                self.current_index += 1
            self._evaluate_current_locked()
            return self._snapshot_locked()

    def repeat(self):
        with self.lock:
            if self.current_index < 0:
                self.current_index = 0
            self._evaluate_current_locked()
            return self._snapshot_locked()

    def lcd_bytes(self):
        with self.lock:
            return self.lcd_png

    def snapshot(self):
        with self.lock:
            return self._snapshot_locked()

    def _cumulative_script_until(self, index):
        lines = []
        for idx in range(index + 1):
            step_id = STEPS[idx]["id"]
            if step_id in self.fixture_scripts:
                lines.extend(self.fixture_scripts[step_id])
        return lines

    def _live_base_script(self, step_id):
        s_hold_env = self.fixture_scripts["hold_env"]
        s_connect = self.fixture_scripts["connect_rhythm"]
        if step_id == "hold_env":
            return list(s_hold_env)
        if step_id == "connect_rhythm":
            return [*s_hold_env, *s_connect]
        if step_id == "read_disposable_pack":
            return [*s_hold_env, *s_connect, "usbh midi AF 77 01", "wait 50"]
        return []

    def _run_live_step_locked(self, step_id):
        base_script = self._live_base_script(step_id)
        if self.live_runner is not None:
            return self.live_runner(step_id, base_script)
        bridge_mod = _import_live_bridge()
        if self._live_bridge is None:
            bridge = bridge_mod.LiveRhythmBridge()
            bridge.start()
            self._live_bridge = bridge
        if step_id == "read_disposable_pack":
            live = bridge_mod.run_live_exchange(
                self._live_bridge,
                base_script,
                host_bin=self.host_bin,
                max_rounds=8,
                tick_ms_per_round=150,
            )
            host_out = dict(live["host"])
            host_out["rounds"] = live["rounds"]
            return host_out
        host_out = bridge_mod.run_circuitbuddy_host(base_script, host_bin=self.host_bin)
        host_out["rounds"] = []
        return host_out

    def _evaluate_current_locked(self):
        step = STEPS[self.current_index]
        step_id = step["id"]
        needs_bridge = step["requires_pc_bridge"] and self.mode in ("direct_usb", "powered_dock")
        self.revision += 1

        if needs_bridge:
            self.step_results[step_id] = {
                "status": "Requires PC bridge",
                "evidence": "fixture",
                "bridge_note": (
                    f"{step['title']} requires PC bridge; not substituted in "
                    f"{MODE_MAP[self.mode]['label']} mode."
                ),
            }
            self.lcd.update({
                "status_text": f"Requires PC bridge ({step['lcd_status']})",
                "pack_name": step["pack_name"],
                "sample_name": step["sample_name"],
                "revision": self.revision,
            })
            return

        if self.runner_mode == "live_emulators":
            if step_id not in LIVE_EXECUTABLE_STEPS:
                status = "Bench required" if not step["executable_fixture"] else "Unavailable"
                note = (
                    "Live Emulators covers hold_env, connect_rhythm, and read_disposable_pack; "
                    "switch to Fixture for fixture-only steps or use physical hardware."
                )
                self.step_results[step_id] = {
                    "status": status,
                    "evidence": "fixture",
                    "bridge_note": note,
                }
                self.lcd.update({
                    "status_text": step["lcd_status"],
                    "revision": self.revision,
                })
                return
            if self.live_runner is None and not _live_available(self.host_bin):
                self.step_results[step_id] = {
                    "status": "Unavailable",
                    "evidence": "fixture",
                    "bridge_note": "Renode 7474 stage or circuitbuddy_host is unavailable.",
                }
                return
            try:
                run_out = self._run_live_step_locked(step_id)
            except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
                self._close_live_bridge_locked()
                self.step_results[step_id] = {
                    "status": "Failed",
                    "evidence": "live_emulators",
                    "bridge_note": f"Live Emulators run failed: {exc}",
                }
                return
            if run_out.get("returncode", 1) != 0:
                self.step_results[step_id] = {
                    "status": "Failed",
                    "evidence": "live_emulators",
                    "bridge_note": "Live Emulators host run exited non-zero.",
                }
                return
            probes = run_out.get("probes", {})
            connected = bool(probes.get("direct_connected", 0))
            slot = probes.get("direct_slot", 0)
            peak = probes.get("direct_peak", 0)
            page = probes.get("cb_page", 0)
            job = probes.get("direct_job", 0)
            self.lcd_png = run_out.get("png_bytes")
            rounds = run_out.get("rounds") or []
            if rounds:
                self.midi_trace = parse_live_rounds_trace(rounds, step_id)
            else:
                self.midi_trace = parse_usbh_trace(run_out.get("midi_text", ""), step_id)
            sd_refused = step_id == "read_disposable_pack" and _has_sd_refusal(rounds)
            pack_name = "" if sd_refused else (step["pack_name"] if slot or step_id == "read_disposable_pack" else "")
            sample_name = "" if sd_refused else (step["sample_name"] if slot else "")
            lcd_status = "Rhythm refused SD read" if sd_refused else step["lcd_status"]
            self.lcd = {
                "status_text": lcd_status,
                "connected": connected,
                "job": job,
                "page": page,
                "pack_name": pack_name,
                "sample_name": sample_name,
                "slot": slot,
                "peak": peak,
                "image_url": f"/api/rehearsal/lcd.png?v={self.revision}" if self.lcd_png else None,
                "revision": self.revision,
            }
            self.rhythm = {
                "connected": connected,
                "pack_name": pack_name,
                "slot": slot,
                "sample_name": sample_name,
                "mode_note": MODE_MAP[self.mode]["label"],
            }
            self.step_results[step_id] = {
                "status": "Blocked" if sd_refused else "Passed",
                "evidence": "live_emulators",
                "bridge_note": (
                    "7474.bin in Renode replied with File session refused (03 05 ... 03): "
                    "no SD card mounted in Renode SDMMC."
                ) if sd_refused else None,
            }
            return

        if step["executable_fixture"] and (self.runner is not run_host_fixture or self.host_bin.is_file()):
            script = self._cumulative_script_until(self.current_index)
            run_out = self.runner(script, self.host_bin) if self.runner is run_host_fixture else self.runner(script)
            if run_out["returncode"] != 0:
                self.step_results[step_id] = {
                    "status": "Failed",
                    "evidence": "fixture",
                    "bridge_note": "Host fixture script exited non-zero.",
                }
                return
            probes = run_out["probes"]
            connected = bool(probes.get("direct_connected", 0))
            slot = probes.get("direct_slot", 0)
            peak = probes.get("direct_peak", 0)
            page = probes.get("cb_page", 0)
            job = probes.get("direct_job", 0)
            self.lcd_png = run_out.get("png_bytes")
            trace = parse_usbh_trace(run_out.get("midi_text", ""), step_id)
            self.midi_trace = trace
            self.lcd = {
                "status_text": step["lcd_status"],
                "connected": connected,
                "job": job,
                "page": page,
                "pack_name": step["pack_name"],
                "sample_name": step["sample_name"] if slot else "",
                "slot": slot,
                "peak": peak,
                "image_url": f"/api/rehearsal/lcd.png?v={self.revision}" if self.lcd_png else None,
                "revision": self.revision,
            }
            self.rhythm = {
                "connected": connected,
                "pack_name": step["pack_name"],
                "slot": slot,
                "sample_name": step["sample_name"] if slot else "",
                "mode_note": MODE_MAP[self.mode]["label"],
            }
            self.step_results[step_id] = {
                "status": "Passed",
                "evidence": "fixture",
                "bridge_note": None,
            }
            return

        # Non-executable steps (e.g. PC bridge-only steps when mode == pc_bridge, or when host binary is absent)
        status = "Bench required" if not step["executable_fixture"] else "Unavailable"
        self.step_results[step_id] = {
            "status": status,
            "evidence": "fixture",
            "bridge_note": "Executable host fixture covers USB host steps; live/physical checks require emulators or hardware.",
        }
        self.lcd.update({
            "status_text": step["lcd_status"],
            "pack_name": step["pack_name"],
            "sample_name": step["sample_name"],
            "revision": self.revision,
        })

    def _snapshot_locked(self):
        steps_out = []
        for step in STEPS:
            res = self.step_results.get(step["id"], {})
            steps_out.append({
                "id": step["id"],
                "phase": step["phase"],
                "phase_title": step["phase_title"],
                "title": step["title"],
                "description": step["description"],
                "requires_pc_bridge": step["requires_pc_bridge"],
                "status": res.get("status", "Pending"),
                "evidence": res.get("evidence", "fixture"),
                "bridge_note": res.get("bridge_note"),
            })
        current_step = steps_out[self.current_index] if 0 <= self.current_index < len(steps_out) else None
        return {
            "mode": self.mode,
            "mode_label": MODE_MAP[self.mode]["label"],
            "modes": list(MODES),
            "runner_mode": self.runner_mode,
            "runner_modes": list(RUNNER_MODES),
            "live_emulators_available": self.live_runner is not None or _live_available(self.host_bin),
            "audio_note": MODE_MAP[self.mode]["audio_note"],
            "evidence": self.runner_mode,
            "physical_checks": {
                "cable": "unverified",
                "dock_power": "unverified",
                "audio": "unverified",
            },
            "current_index": self.current_index,
            "total_steps": len(STEPS),
            "current_step": current_step,
            "steps": steps_out,
            "lcd": dict(self.lcd),
            "midi_trace": list(self.midi_trace),
            "rhythm": dict(self.rhythm),
        }
