"""Serve the playable Rhythm and a local, file-backed Buddy Backbeat test card."""
import argparse
import hashlib
import tempfile
import os
import shutil
import subprocess
import sys
from functools import lru_cache
import json
import re
import threading
import secrets
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import project_store
from native_grid import valid_wts_notes

ROOT = Path(__file__).resolve().parents[1]
API = "/api/simulator/buddy-backbeat"
RINGS_API = API + "/rings"
GRID_PACK_API = "/api/simulator/grid-fx-pack"
IDENTITY = {"pack": "00_Buddy", "project": 1, "bank": "lab-drums-v1"}
LAUNCH = "/?pattern=buddy-backbeat&engine=organ&take=rotor&card=sim"  # Organ rehearsal
GRID_LAUNCH = "/?pattern=buddy-backbeat&card=sim&keys=drums&view=kit-grid"


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def step_count(n):
    return integer(n, 8, 64) and n % 8 == 0


def new_backbeat():
    colors = ["#ffa977", "#80d3ff", "#8ce5a6", "#e1b2ff", "#ff878c", "#f1ce80", "#a3b6ff", "#82d9ce"]
    tracks = [dict(sound=i, mute=False, color=color, macro=[64, 0, 127, 64, 0, 0, 127, 0])
              for i, color in enumerate(colors)]
    steps = [dict(on=i in (0, 8, 10, 68, 76), velocity=96, repeats=1) for i in range(512)]
    return dict(version=3, bpm=100, patternLength=16, tracks=tracks, steps=steps,
                engine="WTS", organ=dict(stops=1, speed=0), organLoop=dict(length=16, notes=[], rotor={}),
                scan=48, chorus=dict(on=False, mode=0, tone=70), master=75, filter=0, arpMode=0, gridEffect="")


def card_projects(card):
    """Index actual simulator saves by pack and project, never a client-supplied path."""
    entries = {}
    if card.is_dir():
        for folder in sorted(card.glob("*/*")):
            pack = folder.parent.name
            if (not re.fullmatch(r"[0-9]{2}_.+", pack) or not folder.is_dir()
                    or not folder.resolve().is_relative_to(card.resolve())):
                continue
            try:
                revisions, _ = project_store.read_revisions(folder)
            except (OSError, project_store.ProjectError):
                continue
            if revisions:
                identity = revisions[-1][2]["rhythm"]
                if (identity.get("pack") == pack and identity.get("bank") == IDENTITY["bank"]
                        and integer(identity.get("project"), 1, 64)):
                    entries[pack, folder.name] = (folder, identity)
    return entries


def current_backbeat(folder, identity=IDENTITY):
    try:
        return project_store.load(folder, identity)
    except project_store.ProjectError as exc:
        if str(exc) != "Project not found":
            raise
        return new_backbeat(), 0, False


def valid_rings(lane):
    try:
        return (lane["length"] == 16 and integer(lane["level"], 0, 100)
                and lane["base"] in (48, 60, 72) and type(lane["base"]) is int
                and valid_phrase(dict(length=lane["length"], notes=lane["notes"], rotor={})))
    except (KeyError, TypeError, AttributeError):
        return False


def valid_revision(value):
    return type(value) is int and value >= 0


def valid_rings_edit(edit):
    return (isinstance(edit, dict) and valid_revision(edit.get("revision"))
            and valid_rings(edit.get("rings")) and isinstance(edit.get("hits"), list)
            and len(edit["hits"]) <= 32 and all(isinstance(h, list) and len(h) == 3
                and integer(h[0], 0, 1) and integer(h[1], 0, 15) and type(h[2]) is bool
                for h in edit["hits"]))


def valid_sample_slice(region):
    return (isinstance(region, dict) and set(region) == {"index", "count"}
            and integer(region["count"], 4, 16) and region["count"] in (4, 8, 16)
            and integer(region["index"], 0, region["count"] - 1))


def valid_stock_macro_automation(points):
    return (isinstance(points, dict) and 0 < len(points) <= 8
            and all(isinstance(key, str) and re.fullmatch(r"[0-7]", key) and integer(value, 0, 127)
                    for key, value in points.items()))


def valid_stock_mixer_automation(points):
    return (isinstance(points, dict) and bool(points)
            and all(integer(value, 0, 127) if key in ("volume", "delay", "reverb")
                    else key == "pan" and integer(value, -100, 100)
                    for key, value in points.items()))


def valid_step(s):
    return (isinstance(s, dict) and type(s.get("on")) is bool
            and integer(s.get("velocity"), 1, 127) and integer(s.get("repeats"), 1, 4)
            and ("muted" not in s or type(s["muted"]) is bool)
            and all(field not in s or s["on"] and integer(s[field], 0, 127)
                    for field in ("buddyKitStart","buddyKitDrive","buddyKitCutoff"))
            and ("sampleFlip" not in s or integer(s["sampleFlip"], 0, 7))
            and ("samplePitch" not in s or integer(s["samplePitch"], -36, 48))
            and ("sampleSlice" not in s or valid_sample_slice(s["sampleSlice"]))
            and ("stockMacroAutomation" not in s or valid_stock_macro_automation(s["stockMacroAutomation"]))
            and ("stockMixerAutomation" not in s or valid_stock_mixer_automation(s["stockMixerAutomation"])))


def valid_slides(region, frames, length):
    if "slides" not in region:
        return True
    lane = region["slides"]
    return (step_count(length) and isinstance(lane, dict) and "0" in lane and
            lane.keys() <= {str(i) for i in range(length)} and
            all(integer(position, 0, frames - 1) for position in lane.values()))


def valid_pad_regions(regions, length=64):
    return isinstance(regions, list) and len(regions) == 4 and all(
        isinstance(r, dict) and integer(r.get("loop"), 0, 1) and integer(r.get("loopStart"), 0, 285600)
        and integer(r.get("loopEnd"), r["loopStart"] + 2400, 288000)
        and valid_slides(r, 288000, length) for r in regions)


def valid_slice_trims(trims):
    if not isinstance(trims, dict):
        return False
    for key, trim in trims.items():
        match = re.fullmatch(r"[0-7]:(4|8|16):([0-9]|1[0-5])", key)
        if (not match or int(match[2]) >= int(match[1]) or not isinstance(trim, list)
                or len(trim) != 2 or not integer(trim[0], 0, 4095)
                or not integer(trim[1], 1, 4096 - trim[0])):
            return False
    return True


def valid_beat_match(match):
    if not isinstance(match, dict) or set(match) != {"sound", "direction", "rate", "steps", "bpm"}:
        return False
    rate = match["rate"]
    return (integer(match["sound"], 0, 7) and integer(match["steps"], 4, 128)
            and match["steps"] in (4, 8, 16, 32, 64, 128) and integer(match["bpm"], 40, 240)
            and type(rate) in (int, float) and .5 <= rate <= 2
            and ((match["direction"] == "shorter" and rate > 1)
                 or (match["direction"] == "longer" and rate < 1)))


def valid_kit(tracks, steps):
    return (isinstance(steps, list) and len(steps) == 512 and all(map(valid_step, steps))
        and isinstance(tracks, list) and len(tracks) == 8 and all(
            type(t["mute"]) is bool and re.fullmatch("#[a-fA-F0-9]{6}", t["color"])
            and integer(t["sound"], 0, 7) and isinstance(t["macro"], list) and len(t["macro"]) == 8
            and type(t.get("sampleChoke", False)) is bool
            and integer(t.get("stockMixerLevel", 100), 0, 127)
            and integer(t.get("stockMixerPan", 0), -100, 100)
            and integer(t.get("stockDelaySend", 0), 0, 127)
            and integer(t.get("stockReverbSend", 0), 0, 127)
            and integer(t.get("sideChainPreset", 0), 0, 7)
            and integer(t.get("sideChainSource", 0), 0, 7)
            and t.get("sampleNoteMode", "keyboard") in ("keyboard", "slice")
            and ("sampleBeatMatch" not in t or valid_beat_match(t["sampleBeatMatch"]))
            and integer(t.get("sampleSliceCount", 16), 4, 16)
            and t.get("sampleSliceCount", 16) in (4, 8, 16)
            and valid_slice_trims(t.get("sampleSliceTrims", {}))
            and all(integer(v, 0, 127) for v in t["macro"])
            and ("stockStepLength" not in t or integer(t["stockStepLength"], 16, 32)
                 and t["stockStepLength"] in (16, 32))
            and integer(t.get("stockStart", 0), 0, 31)
            and integer(t.get("stockEnd", 31), 0, 31)
            and t.get("stockStart", 0) <= t.get("stockEnd", 31)
            and t.get("stockPlayOrder", "forward") in ("forward", "reverse", "ping-pong", "random")
            and integer(t.get("stockSyncRate", 4), 0, 7)
            for t in tracks))


def valid_phrase(loop):
    length, notes = loop["length"], loop["notes"]
    if not step_count(length) or not isinstance(notes, list) or len(notes) > 128 * length:
        return False
    positions = {str(i) for i in range(length)}
    return (all(integer(n["step"], 0, length-1) and integer(n["pitch"], 0, 127)
                and integer(n["velocity"], 1, 127) and integer(n["gate"], 1, length) for n in notes)
            and len({(n["step"], n["pitch"]) for n in notes}) == len(notes)
            and all(k in positions and integer(v, 0, 127) for k, v in loop["rotor"].items()))


def valid_pad_motion(motion, length):
    if not step_count(length):
        return False
    steps = {str(i) for i in range(length)}
    return (isinstance(motion, dict) and all(
        name in ("cutoff", "resonance", "bloom") and isinstance(lane, dict)
        and all(step in steps and integer(value, 0, 100) for step, value in lane.items())
        for name, lane in motion.items()))


def valid_pad_patch(patch):
    return (isinstance(patch, list) and len(patch) == 17 and all(
        integer(v, 0, 100) and (i < 13 or v in (0, 100)) for i, v in enumerate(patch)))


def valid_track_two(track):
    return (isinstance(track, dict)
            and track.keys() in ({"engine", "cutoff"}, {"engine", "cutoff", "resonance"})
            and track["engine"] in ("WTS", "Bass") and integer(track["cutoff"], 0, 127)
            and ("resonance" not in track or integer(track["resonance"], 0, 127)))


# Simulator-only pack metadata. No claim about the Rhythm's on-card format.
DEFAULT_GRID_SLOTS = ["repeat:1", "repeat:2", "repeat:4", "repeat:8", "repeat:3", "repeat:6",
                      "reverser:1", "reverser:4", "gater:1", "gater:2", "gater:4", "gater:8",
                      "phaser:1", "phaser:2", "vinyl:1", "vinyl:2"]
GRID_PRESETS = frozenset([*DEFAULT_GRID_SLOTS, "digitise:1", "autofilter:1"])


def valid_grid_slots(slots):
    return (isinstance(slots, list) and len(slots) == 16 and
            all(slot is None or isinstance(slot, str) and slot in GRID_PRESETS for slot in slots))


def grid_layout_key(slots):
    return "|".join(slot or "-" for slot in slots)


def valid_stock_grid_latch(value):
    if not isinstance(value, dict) or not integer(value.get("version"), 1, 2):
        return False
    keys = {"version", "enabled", "pads"}
    if value["version"] == 2:
        keys.add("layout")
    if (set(value) != keys or type(value["enabled"]) is not bool
            or not isinstance(value["pads"], list) or len(value["pads"]) > 7
            or (not value["enabled"] and value["pads"])):
        return False
    slots = DEFAULT_GRID_SLOTS
    if value["version"] == 2:
        layout = value["layout"]
        if not isinstance(layout, str) or len(layout) > 256:
            return False
        slots = [None if slot == "-" else slot for slot in layout.split("|")]
        if not valid_grid_slots(slots) or grid_layout_key(slots) != layout:
            return False
    seen = set()
    for pad in value["pads"]:
        if not integer(pad, 17, 32) or slots[pad-17] is None:
            return False
        family = slots[pad-17].split(":", 1)[0]
        if family in seen:
            return False
        seen.add(family)
    return True


def grid_latch_matches_pack(latch, slots):
    return (latch["version"] == 1 and slots == DEFAULT_GRID_SLOTS or
            latch["version"] == 2 and latch["layout"] == grid_layout_key(slots))


GRID_PARAM_MAX = {
    "repeat": {"mix": 100}, "reverser": {}, "gater": {},
    "digitise": {"sampleReduction": 100, "bitcrush": 100},
    "autofilter": {"rate": 6, "shape": 3, "depth": 100, "type": 2, "frequency": 100, "resonance": 100},
    "phaser": {"rate": 6, "depth": 100, "feedback": 100, "centre": 100},
    "vinyl": {"wobble": 100, "crackle": 100, "hiss": 100, "filter": 100},
}


def valid_grid_pack_edits(edits, slots):
    if not isinstance(edits, dict) or len(edits) > 16:
        return False
    for key, edit in edits.items():
        if not isinstance(key, str) or not re.fullmatch(r"(?:1[7-9]|2[0-9]|3[0-2])", key):
            return False
        code = slots[int(key)-17]
        if code is None or not isinstance(edit, dict) or not edit or set(edit)-{"division", "params"}:
            return False
        family = code.split(":", 1)[0]
        allowed = [1, 2, 4, 8] if family == "reverser" else [1, 1.5, 2, 3, 4, 6, 8, 12] if family in ("repeat", "gater") else []
        if "division" in edit and (type(edit["division"]) not in (int, float) or edit["division"] not in allowed):
            return False
        if "params" in edit:
            params, limits = edit["params"], GRID_PARAM_MAX[family]
            if not isinstance(params, dict) or not params or not all(k in limits and integer(v, 0, limits[k]) for k, v in params.items()):
                return False
    return True


def grid_pack_revision(value):
    canonical = value if value is not None else {"version": 1, "slots": DEFAULT_GRID_SLOTS}
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def write_grid_pack_map(folder, card, value):
    path = folder.parent / "sim-grid-fx.json"
    if not path.parent.resolve().is_relative_to(card.resolve()) or path.is_symlink():
        raise project_store.ProjectError("Invalid simulator Grid FX pack mapping")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=".sim-grid-fx-", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, sort_keys=True, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def pack_grid_map(folder, card):
    """Read optional, explicit pack fixture, never client-provided paths."""
    path = folder.parent / "sim-grid-fx.json"
    if not path.parent.resolve().is_relative_to(card.resolve()) or path.is_symlink():
        raise project_store.ProjectError("Invalid simulator Grid FX pack mapping")
    if not path.exists():
        return None
    try:
        if not path.is_file() or path.stat().st_size > 4096:
            raise ValueError("Expected a small map")
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or not integer(value.get("version"), 1, 2) or not valid_grid_slots(value.get("slots")):
            raise ValueError("Invalid slots")
        if (value["version"] == 1 and set(value) != {"version", "slots"}
                or value["version"] == 2 and (set(value) != {"version", "slots", "edits"}
                    or not valid_grid_pack_edits(value.get("edits"), value["slots"]))):
            raise ValueError("Invalid pack edits")
        return value
    except (OSError, ValueError, UnicodeError, RecursionError) as exc:
        raise project_store.ProjectError("Invalid simulator Grid FX pack mapping") from exc


def valid_snapshot(p):
    if (not isinstance(p, dict) or p.get("version") != 3
            or any(k in p for k in ("stockGridFxSlots", "stockGridFxPackRevision", "stockGridFxPackWritable", "stockGridFxParams"))):
        return False
    try:
        pad_length = p.get("pressureBloom", {}).get("length", p["patternLength"])
        return (step_count(p["patternLength"]) and integer(p["bpm"], 40, 240)
            and integer(p.get("swing", 50), 20, 80)
            and integer(p.get("stockReverbPreset", 2), 1, 8)
            and integer(p.get("stockDelayPreset", 11), 1, 16)
            and valid_kit(p["tracks"], p["steps"]) and valid_phrase(p["organLoop"])
            and ("simNativeWts" not in p or valid_wts_notes(p["simNativeWts"], p["patternLength"],
                any(hit["on"] for hit in p["steps"][6*64:7*64])))
            and ("stockGridFxLatch" not in p or valid_stock_grid_latch(p["stockGridFxLatch"]))
            and ("trackTwo" not in p or valid_track_two(p["trackTwo"]))
            and ("bassLoop" not in p or (isinstance(p["bassLoop"], dict) and p["bassLoop"].get("rotor") == {} and valid_phrase(p["bassLoop"])))
            and ("padMotion" not in p or valid_pad_motion(
                p["padMotion"], pad_length))
            and ("padPatch" not in p or valid_pad_patch(p["padPatch"]))
            and ("padPreset" not in p or p["padPreset"]=="pressure-bloom" or (
                isinstance(p["padPreset"],str) and p["padPreset"] in installed_programs()))
            and ("padRegions" not in p or (valid_pad_regions(p["padRegions"], pad_length) if
                 p.get("padPreset","pressure-bloom")=="pressure-bloom" else
                 valid_program_regions(p["padRegions"],installed_programs()[p["padPreset"]]["takes"],pad_length)))
            and ("pressureBloom" not in p or
                 (isinstance(p["pressureBloom"], dict) and valid_phrase(dict(p["pressureBloom"], rotor={}))))
            and ("fillEdits" not in p or (isinstance(p["fillEdits"], list) and len(p["fillEdits"]) == 128
                 and all(s is None or valid_step(s) for s in p["fillEdits"])))
            and p["engine"] in ("Organ", "WTS") and integer(p["organ"]["stops"], 0, 3)
            and integer(p["organ"]["speed"], 0, 127) and integer(p["scan"], 0, 127)
            and type(p["chorus"]["on"]) is bool and integer(p["chorus"]["mode"], 0, 2)
            and integer(p["chorus"]["tone"], 0, 127)
            and ("tape" not in p or (isinstance(p["tape"], dict) and type(p["tape"]["on"]) is bool
                and all(integer(p["tape"][key], 0, 100) for key in ("drive", "wow", "flutter", "mix"))))
            and p["gridEffect"] in ("", "Beat Repeat", "Reverser", "Gater", "Auto Filter",
                                    "Digitiser", "Phaser", "Vinyl")
            and integer(p["arpMode"], 0, 3) and integer(p["master"], 0, 100)
            and ("engineArps" not in p or isinstance(p["engineArps"], dict)
                 and all(integer(p["engineArps"].get(name), 0, 3) for name in ("WTS", "Organ", "Rings")))
            and integer(p["filter"], -64, 63))
    except (TypeError, KeyError, AttributeError):
        return False


@lru_cache(maxsize=1)
def installed_programs():
    from play_presets import catalog
    return {preset["id"]: preset for preset in catalog()}


def valid_program_regions(regions, takes, length=64):
    return isinstance(regions,list) and len(regions)==len(takes) and all(
        isinstance(r,dict) and integer(r.get("loop"),0,1) and
        integer(r.get("loopStart"),0,t["frames"]-1) and integer(r.get("loopEnd"),r["loopStart"]+1,t["frames"])
        and valid_slides(r,t["frames"],length)
        for r,t in zip(regions,takes))


class Handler(SimpleHTTPRequestHandler):
    def serve_play(self):
        host = self.headers.get("Host")
        if (host not in (f"localhost:{self.server.server_port}", f"127.0.0.1:{self.server.server_port}")
                or self.headers.get("Sec-Fetch-Site") == "cross-site"):
            return self.reply(403, dict(error="Open Play in the local simulator"))
        try:
            programs = installed_programs()
            if self.path == "/api/play/catalog":
                return self.reply(200,list(programs.values()))
            match=re.fullmatch(r"/api/play/([a-z0-9-]+)/([0-9]{1,4})\.wav",self.path)
            if not match or match[1] not in programs or int(match[2])>=len(programs[match[1]]["takes"]):
                return self.reply(404,dict(error="Unknown Play take"))
            key,index=match[1],int(match[2])
            audio=ROOT/"build"/"play-presets"/key/f"{index}.wav"
            if not audio.is_file():
                with self.server.render_lock:
                    if not audio.is_file():
                        venv=ROOT/"build/play-vst-host/Scripts/python.exe"
                        python=os.getenv("CB_PLAY_PYTHON") or (str(venv) if venv.is_file() else sys.executable)
                        subprocess.run([python,str(ROOT/"tools/play_presets.py"),key,str(index)],
                                       cwd=ROOT,timeout=180,check=True)
            with audio.open("rb") as stream:
                self.send_response(200)
                self.send_header("Content-Type","audio/wav")
                self.send_header("Content-Length",str(audio.stat().st_size))
                self.send_header("Cache-Control","private, max-age=86400")
                self.end_headers()
                shutil.copyfileobj(stream,self.wfile)
        except (BrokenPipeError,ConnectionResetError):
            return
        except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
            self.reply(503,dict(error=f"Local Play render unavailable: {error}"))


    def reply(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def card_target(self):
        query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
        if not query:
            return self.server.song_dir, IDENTITY
        if set(query) == {"pack", "project"} and all(len(v) == 1 for v in query.values()):
            key = query["pack"][0], query["project"][0]
            entry = card_projects(self.server.song_dir.parent.parent).get(key)
            if entry:
                return entry
        raise project_store.ProjectError("Project not found")

    def do_GET(self):
        if self.path.startswith("/api/play/"):
            return self.serve_play()
        if self.path == "/api/simulator/packs":
            with self.server.card_lock:
                entries = card_projects(self.server.song_dir.parent.parent)
                return self.reply(200, [{"pack": pack, "project": name, "slot": target[1]["project"]}
                                        for (pack, name), target in entries.items()])
        if self.path == "/":
            self.send_response(302)
            self.send_header("Location", GRID_LAUNCH + ("&module=buddy-grid" if self.server.native_sessions is not None else ""))
            self.end_headers()
            return
        endpoint = urlsplit(self.path).path
        if endpoint not in (API, RINGS_API):
            return super().do_GET()
        try:
            with self.server.card_lock:
                folder, identity = self.card_target()
                if endpoint == RINGS_API:
                    song, revision, recovered = current_backbeat(folder, identity)
                    grid_map = None
                else:
                    grid_map = pack_grid_map(folder, self.server.song_dir.parent.parent)
                    song, revision, recovered = project_store.load(folder, identity)
            payload = dict(pattern=song, revision=revision, recovered=recovered)
            if grid_map is not None:
                payload["stockGridFxSlots"] = grid_map
            if endpoint == API and self.server.grid_fx_pack_edits:
                payload["stockGridFxPackWritable"] = True
                payload["stockGridFxPackRevision"] = grid_pack_revision(grid_map)
            self.reply(200, payload)
        except (OSError, project_store.ProjectError) as exc:
            self.reply(404 if str(exc) == "Project not found" else 409, dict(error=str(exc)))

    def native_grid(self):
        if self.server.native_sessions is None:
            return self.reply(503, dict(error="Start the simulator with --native-grid and Unicorn installed"))
        try:
            size = int(self.headers.get("Content-Length", 0))
            if self.headers.get_content_type() != "application/json" or not 0 < size <= 2048:
                raise ValueError("Expected a rehearsal command")
            cmd = json.loads(self.rfile.read(size))
            if not isinstance(cmd, dict):
                raise ValueError("Invalid rehearsal command")
            with self.server.native_lock:
                sessions = self.server.native_sessions
                now = time.monotonic()
                for key in [k for k, (_, last) in sessions.items() if last < now-300]:
                    del sessions[key]
                if cmd.get("kind") == "open":
                    if len(sessions) >= 12:
                        return self.reply(429, dict(error="All rehearsal sessions are in use"))
                    from native_grid import NativeGrid, draft_song
                    with self.server.card_lock:
                        folder, identity = self.card_target()
                        song, revision, _ = project_store.load(folder, identity)
                    if cmd.get("revision") != revision:
                        return self.reply(409, dict(error="Reload the saved project before starting the module"))
                    if "draft" in cmd:
                        song = draft_song(cmd["draft"])
                    grid = NativeGrid(song, revision)
                    token = secrets.token_urlsafe(24)
                    sessions[token] = (grid, now)
                    state = dict(grid.snapshot(), session=token)
                else:
                    token = cmd.get("session")
                    if not isinstance(token, str) or token not in sessions:
                        return self.reply(409, dict(error="Reopen Buddy Grid to start a fresh module session"))
                    grid, _ = sessions[token]
                    if cmd.get("kind") == "close":
                        del sessions[token]
                        state = {"closed": True}
                    else:
                        sessions[token] = (grid, now)
                        state = grid.apply(cmd)
            return self.reply(200, state)
        except (OSError, ImportError, ValueError, project_store.ProjectError) as error:
            return self.reply(400, dict(error=str(error)))

    def save_grid_pack(self):
        if not self.server.grid_fx_pack_edits:
            return self.reply(403, dict(error="Simulator pack editing is disabled"))
        try:
            size = int(self.headers.get("Content-Length", 0))
            if self.headers.get_content_type() != "application/json" or not 0 < size <= 4096:
                raise ValueError("Expected a small pack edit")
            record = json.loads(self.rfile.read(size))
            if (not isinstance(record, dict) or set(record) not in ({"revision", "edits"}, {"revision", "edits", "slots"})
                    or not isinstance(record["revision"], str) or not re.fullmatch(r"[a-f0-9]{64}", record["revision"])):
                raise ValueError("Invalid pack edit revision")
        except (ValueError, RecursionError) as exc:
            return self.reply(400, dict(error=str(exc)))
        with self.server.card_lock:
            try:
                folder, _ = self.card_target()
                card = self.server.song_dir.parent.parent
                current = pack_grid_map(folder, card)
            except project_store.ProjectError as exc:
                return self.reply(409, dict(error=str(exc)))
            if record["revision"] != grid_pack_revision(current):
                return self.reply(409, dict(error="Grid FX pack changed. Reload before saving."))
            slots = record.get("slots", DEFAULT_GRID_SLOTS if current is None else current["slots"])
            if not valid_grid_slots(slots):
                return self.reply(400, dict(error="Invalid Grid FX pack slots"))
            # Validate parameters against the proposed map, never the old slot
            # family. Project latches remain untouched and must match layout
            # on their next explicit save.
            if not valid_grid_pack_edits(record["edits"], slots):
                return self.reply(400, dict(error="Invalid Grid FX pack edits"))
            value = dict(version=2, slots=slots, edits=record["edits"])
            try:
                write_grid_pack_map(folder, card, value)
            except (OSError, project_store.ProjectError) as exc:
                return self.reply(503, dict(error=f"Simulator pack save failed: {exc}"))
        return self.reply(200, dict(stockGridFxSlots=value, stockGridFxPackRevision=grid_pack_revision(value)))

    def do_POST(self):
        endpoint = urlsplit(self.path).path
        if endpoint not in (API, RINGS_API, GRID_PACK_API, "/api/simulator/native-grid"):
            return self.reply(404, dict(error="Unknown simulator project"))
        host = self.headers.get("Host")
        if (host not in (f"localhost:{self.server.server_port}", f"127.0.0.1:{self.server.server_port}")
                or self.headers.get("Origin") not in (None, f"http://{host}")):
            return self.reply(403, dict(error="Use the local simulator"))
        if endpoint == "/api/simulator/native-grid":
            return self.native_grid()
        if endpoint == GRID_PACK_API:
            return self.save_grid_pack()
        try:
            size = int(self.headers.get("Content-Length", 0))
            if self.headers.get_content_type() != "application/json" or not 0 < size <= 1048576:
                raise ValueError("Expected a project snapshot under 1 MiB")
            snapshot = json.loads(self.rfile.read(size))
            expected_revision = None
            if endpoint == RINGS_API:
                if not valid_rings_edit(snapshot):
                    raise ValueError("Invalid Rings edit")
                expected_revision = snapshot["revision"]
            elif isinstance(snapshot, dict) and "pattern" in snapshot and "version" not in snapshot:
                expected_revision = snapshot.get("revision")
                snapshot = snapshot["pattern"]
                if not valid_revision(expected_revision):
                    raise ValueError("Expected a nonnegative project revision")
                if not valid_snapshot(snapshot):
                    raise ValueError("Incomplete Buddy Backbeat snapshot")
                if snapshot.get("rings") is not None and not valid_rings(snapshot["rings"]):
                    raise ValueError("Invalid Rings lane")
            elif valid_snapshot(snapshot):
                # Legacy clients own the kit and Organ. Other parts may be stale copies.
                snapshot.pop("trackTwo", None)
                snapshot.pop("simNativeWts", None)
                snapshot.pop("bassLoop", None)
                snapshot.pop("rings", None)
                snapshot.pop("pressureBloom", None)
                snapshot.pop("padRegions", None)
                snapshot.pop("tape", None)
                snapshot.pop("padPatch", None)
                snapshot.pop("padPreset", None)
                snapshot.pop("padMotion", None)
            else:
                raise ValueError("Incomplete Buddy Backbeat snapshot")
        except (ValueError, RecursionError) as exc:
            return self.reply(400, dict(error=str(exc)))
        try:
            with self.server.card_lock:
                try:
                    folder, identity = self.card_target()
                except project_store.ProjectError as exc:
                    return self.reply(404, dict(error=str(exc)))
                try:
                    grid_map = pack_grid_map(folder, self.server.song_dir.parent.parent)
                except project_store.ProjectError as exc:
                    return self.reply(409, dict(error=str(exc)))
                slots = DEFAULT_GRID_SLOTS if grid_map is None else grid_map["slots"]
                # A project latch is a reference to the confirmed pack map, not
                # an authority to edit that map. Older clients omitting the
                # latch field may still save other project data unchanged.
                if (endpoint != RINGS_API and "stockGridFxLatch" in snapshot
                        and not grid_latch_matches_pack(snapshot["stockGridFxLatch"], slots)):
                    return self.reply(409, dict(error="Grid FX pack mapping changed. Reload before saving."))
                current, revision, _ = current_backbeat(folder, identity)
                if expected_revision is not None and revision != expected_revision:
                    return self.reply(409, dict(error="The saved project changed. Reload it before saving."))
                if endpoint == RINGS_API:
                    current["rings"] = snapshot["rings"]
                    for row, step, on in snapshot["hits"]:
                        current["steps"][64*row+step]["on"] = on
                    snapshot = current
                elif "rings" not in snapshot and "rings" in current:
                    snapshot["rings"] = current["rings"]
                elif snapshot.get("rings") is None:
                    # Explicit null clears the optional lane in a revision-checked save.
                    snapshot.pop("rings", None)
                if "stockGridFxLatch" not in snapshot and "stockGridFxLatch" in current:
                    snapshot["stockGridFxLatch"] = current["stockGridFxLatch"]
                if "trackTwo" not in snapshot and "trackTwo" in current:
                    snapshot["trackTwo"] = current["trackTwo"]
                if "simNativeWts" not in snapshot and "simNativeWts" in current:
                    snapshot["simNativeWts"] = current["simNativeWts"]
                if ("simNativeWts" in snapshot and not valid_wts_notes(
                        snapshot["simNativeWts"], snapshot["patternLength"],
                        any(hit["on"] for hit in snapshot["steps"][6*64:7*64]))):
                    return self.reply(409, dict(error="Saved native WTS phrase conflicts with Track 7 or pattern length."))
                if "bassLoop" not in snapshot and "bassLoop" in current:
                    snapshot["bassLoop"] = current["bassLoop"]
                if "tape" not in snapshot and "tape" in current:
                    snapshot["tape"] = current["tape"]
                if "fillEdits" not in snapshot and "fillEdits" in current:
                    snapshot["fillEdits"] = current["fillEdits"]
                if "pressureBloom" not in snapshot and "pressureBloom" in current:
                    snapshot["pressureBloom"] = current["pressureBloom"]
                if "padMotion" not in snapshot and "padMotion" in current:
                    snapshot["padMotion"] = current["padMotion"]
                    if not valid_snapshot(snapshot):
                        return self.reply(409, dict(error="The saved pad automation needs its original phrase length."))
                if "padPatch" not in snapshot and "padPatch" in current:
                    snapshot["padPatch"] = current["padPatch"]
                if "padPreset" not in snapshot and "padRegions" not in snapshot and "padPreset" in current:
                    snapshot["padPreset"] = current["padPreset"]
                if ("padRegions" not in snapshot and "padRegions" in current and
                        snapshot.get("padPreset","pressure-bloom")==current.get("padPreset","pressure-bloom")):
                    snapshot["padRegions"] = current["padRegions"]
                    if not valid_snapshot(snapshot):
                        return self.reply(409, dict(error="The saved loop movement needs its original phrase length."))
                revision = project_store.save(folder, snapshot, identity)
        except (OSError, project_store.ProjectError) as exc:
            return self.reply(503, dict(error=f"Card save failed: {exc}"))
        self.reply(200, dict(revision=revision))


def server_for(card, port, *, native_grid=False, grid_fx_pack_edits=False):
    server = ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(ROOT / "web")))
    server.song_dir = Path(card) / "00_Buddy" / "Buddy Backbeat"
    server.native_sessions = {} if native_grid else None
    server.grid_fx_pack_edits = grid_fx_pack_edits
    server.native_lock = threading.Lock()
    server.card_lock = threading.Lock()
    server.render_lock = threading.Lock()
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--card", type=Path, default=ROOT / "build/one-press-simulator/card")
    parser.add_argument("--port", type=int, default=8734)
    parser.add_argument("--native-grid", action="store_true", help="Execute the shipped Buddy Grid module using Unicorn")
    parser.add_argument("--grid-fx-pack-edits", action="store_true", help="Enable explicit simulator-only pack fixture saves on a disposable card")
    args = parser.parse_args()
    with server_for(args.card, args.port, native_grid=args.native_grid, grid_fx_pack_edits=args.grid_fx_pack_edits) as server:
        print(f"http://127.0.0.1:{server.server_port}{GRID_LAUNCH}" + ("&module=buddy-grid" if args.native_grid else ""), flush=True)
        server.serve_forever()
