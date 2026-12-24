"""Connection Rehearsal state machine and fixture/live-emulator runner for the Firmware Bench."""
from dataclasses import dataclass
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

try:
    from tools.rhythm_sysex import (
        RHYTHM_FILE_SYSEX_ID,
        build_file_sysex,
        encode_u32_nibbles,
        pack_7bit,
    )
    from tools.rhythm_project_format import SAMPLE_SLOTS_AT, blank_project
    from tools.usb_midi import sysex_to_usb_packets
except ImportError:
    if str(REPO_ROOT / "tools") not in sys.path:
        sys.path.insert(0, str(REPO_ROOT / "tools"))
    from rhythm_sysex import (
        RHYTHM_FILE_SYSEX_ID,
        build_file_sysex,
        encode_u32_nibbles,
        pack_7bit,
    )
    from rhythm_project_format import SAMPLE_SLOTS_AT, blank_project
    from usb_midi import sysex_to_usb_packets

PREFIX = [0xF0, *RHYTHM_FILE_SYSEX_ID]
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
        "audio_note": ("On hardware, the PC hosts both USB devices and the FM-1 stays in device mode. "
                       "This rehearsal runs the emulated FM-1 host link. Route FM-1 analog out to Rhythm Sample In."),
    },
    {
        "id": "direct_usb",
        "label": "Direct USB",
        "audio_note": ("The FM-1 hosts the Rhythm over USB. Power both instruments separately. The emulated link "
                       "leaves direct-cable detection unverified. Route FM-1 analog out to Rhythm Sample In."),
    },
    {
        "id": "powered_dock",
        "label": "Powered dock",
        "audio_note": ("The FM-1 hosts the Rhythm through a powered hub. The emulated link leaves hub enumeration "
                       "and power unverified. Route FM-1 analog out to Rhythm Sample In."),
    },
)
MODE_MAP = {item["id"]: item for item in MODES}


def _frame(data):
    script = []
    for index, packet in enumerate(sysex_to_usb_packets([*data, 247])):
        script.append("usbh pkt " + packet)
        if index % 40 == 39:          # every 120 bytes
            script.append("wait 20")
    return script + ["wait 20"]


def _file_frames(kind, slot, data, bad_crc=False):
    handle = [kind, 1, slot]
    yield _frame(build_file_sysex(4)[:-1])
    yield _frame(build_file_sysex(1, [*encode_u32_nibbles(0), *handle, 1, *encode_u32_nibbles(len(data))])[:-1])
    count = 1
    for pos in range(0, len(data), 8192):
        block = data[pos:pos + 8192]
        yield _frame(build_file_sysex(2, [*encode_u32_nibbles(count), *handle, *pack_7bit(block)])[:-1])
        count += 1
    yield _frame(build_file_sysex(3, [*encode_u32_nibbles(count), *handle,
                                      *encode_u32_nibbles(zlib.crc32(data) ^ int(bad_crc))])[:-1])


def _file_read(kind, slot, data, bad_crc=False):
    return [line for block in _file_frames(kind, slot, data, bad_crc) for line in block]


def _listing(kind, id_, name):
    return (_frame(build_file_sysex(4)[:-1]) + _frame(build_file_sysex(11, [kind, 1, 1, 0])[:-1]) +
            _frame(build_file_sysex(12, [kind, 1, id_, *name.encode()])[:-1]))


def _settings():
    return _frame(PREFIX[:6] + [9, *range(8), *([0] * 10), 1])


def _native_project(kick_slot=37):
    data = blank_project()
    data[SAMPLE_SLOTS_AT] = kick_slot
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


@dataclass
class LiveObservation:
    status: str
    caption: str
    note: str | None = None
    connected: bool | None = None
    pack_name: str = ""
    sample_name: str = ""


def _live_read_result(rounds, probes):
    """Match guest directory entries to completed file handles and the FM-1 editor."""
    bridge = _import_live_bridge()
    names, completed = {}, set()
    for exchange in rounds:
        for msg in bridge.decode_usb_midi_sysex(exchange.get("rhythm_to_fm1", ())):
            if msg[:7] != PREFIX or len(msg) < 9 or msg[-1] != 247:
                continue
            if msg[7] == 5 and len(msg) == 21:
                return LiveObservation("Blocked", "Rhythm refused SD read",
                                       f"The guest refused the file session (code {msg[-2]:02X}). "
                                       "Check the emulator SD setup and retry this step.", connected=True)
            if msg[7] == 12 and len(msg) > 12:
                names[tuple(msg[8:11])] = bytes(msg[11:-1]).split(b"\0")[0].decode("ascii")
            if msg[7] == 3 and len(msg) == 28:
                completed.add(tuple(msg[16:19]))

    if probes.get("cb_page") == 8 and probes.get("direct_job") == 0:
        for kind, pack, slot in completed:
            sample = names.get((kind, pack, slot))
            if (kind == 5 and slot == probes.get("direct_slot") and sample
                    and title_checksum(sample) == probes.get("direct_title")):
                projects = [names[handle] for handle in completed
                            if handle[:2] == (3, pack) and handle in names]
                if len(projects) == 1:
                    return LiveObservation("Passed", f"Project read: {projects[0]}", connected=True,
                                           pack_name=projects[0], sample_name=sample)
    return LiveObservation("Waiting", "Waiting for pack read",
                           "The FM-1 has not confirmed a named read. Retry this step to request the files again.",
                           connected=True)


def _live_observation(step_id, output):
    probes = output.get("probes", {})
    link = probes.get("direct_connected")
    connected = bool(link) if link in (0, 1) else None
    if step_id != "hold_env":
        identity = output.get("enum_info") or {}
        vid, pid = identity.get("vid"), identity.get("pid")
        if not vid or not pid:
            return LiveObservation("Waiting", "Waiting for Rhythm identity",
                                   "Renode has not reported a USB identity. Retry this step to enumerate again.")
        if (vid, pid) != ("1235", "0138"):
            return LiveObservation("Wrong device", "Wrong USB device",
                                   f"Guest reported {vid}:{pid}. Check the Circuit Rhythm guest image and retry this step.",
                                   connected=False)
    if output.get("returncode") != 0:
        return LiveObservation("Failed", "FM-1 host failed",
                               "The FM-1 host did not finish successfully. Check its build and retry this step.")
    if connected is None:
        return LiveObservation("Waiting", "Waiting for FM-1 link",
                               "The FM-1 did not report its link state. Retry this step.")
    if step_id == "hold_env":
        if connected:
            return LiveObservation("Failed", "Unexpected FM-1 link",
                                   "The FM-1 reported a link before the plug step. Retry this step.", connected=True)
        return LiveObservation("Passed", "Looking for Rhythm", connected=False)
    if step_id == "connect_rhythm":
        if connected:
            return LiveObservation("Passed", "Rhythm connected",
                                   "Renode enumerated Circuit Rhythm 1235:0138 and the FM-1 reported its host link.",
                                   connected=True)
        return LiveObservation("Waiting", "Waiting for FM-1 link",
                               "The FM-1 is still waiting for the Rhythm link. Retry this step.", connected=False)
    if not connected:
        return LiveObservation("Disconnected", "Rhythm disconnected",
                               "The FM-1 lost the Rhythm link. Retry this step to reconnect and repeat the read.",
                               connected=False)
    return _live_read_result(output.get("rounds") or (), probes)


def _live_error(exc):
    error = str(exc)
    if "guest did not report Circuit Rhythm 1235:0138" in error:
        return LiveObservation("Wrong device", "Rhythm identity rejected",
                               "Renode rejected the USB device descriptor. Check the guest image and retry this step.")
    if isinstance(exc, (ConnectionError, EOFError)) or "bridge socket closed" in error:
        return LiveObservation("Disconnected", "Emulator link disconnected",
                               "The local USB bridge connection closed. Retry this step to start a fresh guest.")
    if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)):
        return LiveObservation("Waiting", "Waiting for emulator response",
                               "The emulator timed out. Check the local guest and retry this step.")
    return LiveObservation("Failed", "Live emulator failed", f"Check the live runner and retry this step. {exc}")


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
    # The Rhythm names its project only by the Program Change it sends on load (#520).
    s_connect = ["usbh plug Circuit_Rhythm", "wait 220", "expect direct_connected 1",
                 "usbh midi CF 04 00", "wait 20"]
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
        payload[cut:] + eof + ["expect direct_job 0", "expect direct_slot 37",
                               "usbh midi CF 09 00", "wait 20"] +   # the Rhythm loads project 9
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
            if self.runner_mode != runner_mode:
                self._close_live_bridge_locked()
                self.step_results.clear()
            self.runner_mode = runner_mode
            if 0 <= self.current_index < len(STEPS):
                self._evaluate_current_locked()
            return self._snapshot_locked()

    def reset(self):
        with self.lock:
            self._close_live_bridge_locked()
            self._reset_locked(mode=self.mode, runner_mode=self.runner_mode)
            return self._snapshot_locked()

    def _can_advance_locked(self):
        if self.current_index + 1 >= len(STEPS):
            return False
        if self.current_index < 0 or self.runner_mode != "live_emulators":
            return True
        step_id = STEPS[self.current_index]["id"]
        return step_id not in LIVE_EXECUTABLE_STEPS or self.step_results[step_id]["status"] == "Passed"

    def next_step(self):
        with self.lock:
            if self._can_advance_locked():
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
        s_connect = ["usbh plug Circuit_Rhythm", "wait 220"]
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
        if step_id == "hold_env":
            return bridge_mod.run_circuitbuddy_host(base_script, host_bin=self.host_bin)
        if self._live_bridge is None:
            self._live_bridge = bridge_mod.LiveRhythmBridge()
            ping = self._live_bridge.start()
        else:
            ping = self._live_bridge.request({"cmd": "ping"})
        identity = ping.get("enum") or {}
        if (identity.get("vid"), identity.get("pid")) != ("1235", "0138"):
            return {"enum_info": identity}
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
        else:
            host_out = bridge_mod.run_circuitbuddy_host(base_script, host_bin=self.host_bin)
        host_out["enum_info"] = identity
        return host_out

    def _evaluate_live_locked(self, step):
        step_id = step["id"]
        output = {}
        self.midi_trace = []
        if step_id not in LIVE_EXECUTABLE_STEPS:
            status = "Unavailable" if step["executable_fixture"] else "Bench required"
            if step["requires_pc_bridge"] and self.mode != "pc_bridge":
                status = "Requires PC bridge"
            observation = LiveObservation(status, "No emulator observation",
                                          "Live Emulators covers hold ENV, connection and the first pack read.")
        elif self.live_runner is None and not _live_available(self.host_bin):
            observation = LiveObservation("Unavailable", "No emulator observation",
                                          "Build the FM-1 host and stage the Renode guest, then retry this step.")
        else:
            try:
                output = self._run_live_step_locked(step_id)
                rounds = output.get("rounds") or []
                self.midi_trace = (parse_live_rounds_trace(rounds, step_id) if rounds else
                                   parse_usbh_trace(output.get("midi_text", ""), step_id))
                observation = _live_observation(step_id, output)
            except (OSError, EOFError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
                observation = _live_error(exc)
        if observation.status != "Passed":
            self._close_live_bridge_locked()
        probes = output.get("probes", {})
        self.lcd_png = output.get("png_bytes")
        panel = {"connected": observation.connected, "pack_name": observation.pack_name,
                 "sample_name": observation.sample_name,
                 "slot": probes.get("direct_slot") if observation.sample_name else None}
        self.lcd = dict(panel, status_text=observation.caption, revision=self.revision,
                        job=probes.get("direct_job"), page=probes.get("cb_page"),
                        peak=probes.get("direct_peak") if observation.sample_name else None,
                        image_url=f"/api/rehearsal/lcd.png?v={self.revision}" if self.lcd_png else None)
        self.rhythm = dict(panel, mode_note=MODE_MAP[self.mode]["label"])
        self.step_results[step_id] = {"status": observation.status, "evidence": "live_emulators",
                                      "bridge_note": observation.note}

    def _evaluate_current_locked(self):
        step = STEPS[self.current_index]
        step_id = step["id"]
        needs_bridge = step["requires_pc_bridge"] and self.mode in ("direct_usb", "powered_dock")
        self.revision += 1

        if self.runner_mode == "live_emulators":
            self._evaluate_live_locked(step)
            return
        self._clear_fixture_observations_locked()
        if needs_bridge:
            self.step_results[step_id] = {
                "status": "Requires PC bridge",
                "evidence": "fixture",
                "bridge_note": (
                    f"{step['title']} requires PC bridge; not substituted in "
                    f"{MODE_MAP[self.mode]['label']} mode."
                ),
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

    def _clear_fixture_observations_locked(self):
        self.lcd_png = None
        self.midi_trace = []
        panel = {"connected": None, "pack_name": "", "sample_name": "", "slot": None}
        self.lcd = dict(panel, status_text="No fixture observation", job=None, page=None, peak=None,
                        image_url=None, revision=self.revision)
        self.rhythm = dict(panel, mode_note=MODE_MAP[self.mode]["label"])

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
                "evidence": res.get("evidence", self.runner_mode),
                "bridge_note": res.get("bridge_note"),
            })
        current_step = steps_out[self.current_index] if 0 <= self.current_index < len(steps_out) else None
        if self.runner_mode == "live_emulators":
            for step in steps_out:
                if step["id"] == "read_disposable_pack":
                    step["title"] = "Read the selected drum row from the guest"
                    step["description"] = "Verify the project and sample names from the guest replies and FM-1 readback."
                    break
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
            "can_advance": self._can_advance_locked(),
            "current_index": self.current_index,
            "total_steps": len(STEPS),
            "current_step": current_step,
            "steps": steps_out,
            "lcd": dict(self.lcd),
            "midi_trace": list(self.midi_trace),
            "rhythm": dict(self.rhythm),
        }
