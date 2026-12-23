"""Index the owner's local Play installation and audition a take through its VST3.

The simulator imports only the standard-library catalog. Run this script with
the local Play host Python (pedalboard and numpy) to render personal, stereo
previews. Source WAV metadata and marker frames are read from the instruments.
The WAVs contain the plug-in output, including the factory patch processing.
"""
import argparse
from contextlib import contextmanager
import errno
import functools
import json
import os
import re
import struct
import tempfile
import time
import wave
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
PLAY = Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Novation/Play"
VST = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Common Files/VST3/Play.vst3"
CACHE = ROOT / "build/play-presets"

# Display aliases belong to Buddy. The source identity and archive filename
# remain independent of the display name so saved projects survive renames.
ALIASES = dict(line.split("|") for line in """Arp This Strangely|Switchyard
Cheap Lawn|Plastic Meadow
Do You Like Our Owl|Night Perch
Hollow Rockets|Tin Rocket
Hot Mic|Red Lamp
Metallic Jelly|Mercury Coil
Slap That Chap|Snapback
Snowy Beach|Snowline
Stab Chap|Stiletto
Susan's Goose|Gander
Chopped Thoroughly|Chiselled
Crumbled Cookie|Crumb
Digital Descent|Downshaft
Digital Grind|Grindstone
Digital Punch|Knuckle
Electric Eels On Toast|Electric Current
Fizzle In|Ember Bass
Golden Reese|Gilt
Heavy Rider|Night Rider
Heavy Wander|Heavy Weather
Hot Shoe|Heel Tap
Notch A Best|Notchline
Tech Stabbed|Cold Cut
Techno Fog|Low Ceiling
Wimbledon Womp|Grass Court
Believe Me|True North
Bloom In Nora|Nora
Blunt Force|Blunt
Bubble Exception|Foam Glass
Cassette Brass|Oxide Horn
Cassette Flute|Fluted Tape
Cassette Strings|Ribbon Strings
Coiled Horn|Copper Coil
Decaying Softly|Soft Landing
Hold For Motion|Drift Hold
Impressive Attitude|Stance
Neon Brass|Tube Brass
Old Beckoner|Beacon
Regal Horns|Crest
Silver Strings|Silver Thread
Smooth Sally|Satin
Something Special|Keepsake
Static Signal|Shortwave
Troubled Beginnings|Crosswind
Unknown Organism|Spore
Unstable Brass|Bent Bell
Aphid Keys|Leaf Keys
Belonging Keys|Home Keys
Capricious Keys|Quicksilver
Digital Water|Ripple Keys
Flammed Hams|Double Tap
Flaunted Forth|Promenade
Friendly Possum|Soft Paws
Lower The Fi|Worn Keys
Right Places|Footprints
Road To Fidelity|Clear Road
Shapes Forthcoming|Outline
Small Stars|Pinlights
Vintage Value|Velvet Keys
Brocolli Breakfast|Greenhouse
Fallible Fawn|Fallow
Ghostly Gary|Apparition
Green Man Ensemble|Canopy
Mary Bo Bleep|Bleepbox
Nelly's Jacket|Windbreaker
Off You Pop|Bottle Pop
Space Rodent|Orbital Mouse
Swiftly Now|Slipstream
TH-Ex|Wide Arc
The Freys|Fray
Whined And Dined|Whistler
Bit Crush|Crushed Bits
Breeze Louise|Crossbreeze
Clean Strike|Dry Strike
Cold Stone|Slate
Large Tarp|Canvas
Old Tape|Spool
Red Top|Red Cap
Rough Vinyl|Needle Dust
Weird Length|Odd Measure
Winter Glow|Frostlight""".splitlines())

# How each keys preset holds and plays in Play, read from its own data on the owner's
# install (2026-12-21): (sustain loop in the zone at MIDI 60, AmpAttack s, AmpDecay s,
# AmpSustain 0-1, LegatoType). catalog() reads the same fields when Play is installed;
# this copy lets the FM-1 names header and CI follow them without it. LegatoType 0 is
# taken as poly and 1 or 2 as mono/legato (inferred: Play stores no labels).
VOICING = {
    "Switchyard": (1, 0.0016, 0.1411, 0, 0),
    "Plastic Meadow": (1, 0.0015, 0.598, 1, 2),
    "Night Perch": (1, 1.549, 0.598, 1, 0),
    "Tin Rocket": (1, 0.0015, 1.496, 1, 1),
    "Red Lamp": (1, 0.0015, 1.496, 1, 1),
    "Mercury Coil": (1, 0.0015, 1.022, 1, 0),
    "Snapback": (1, 0.0015, 1.186, 0, 1),
    "Snowline": (1, 1.549, 0.598, 1, 0),
    "Stiletto": (1, 0.0015, 0.2578, 0.045, 0),
    "Gander": (0, 0.0015, 1.022, 1, 0),
    "Chiselled": (1, 0.0015, 8, 1, 2),
    "Crumb": (0, 0.0015, 1.208, 0, 0),
    "Downshaft": (0, 0.0015, 0.598, 0.79, 1),
    "Grindstone": (1, 0.0015, 0.598, 0.79, 0),
    "Knuckle": (1, 0.0015, 0.598, 0.79, 0),
    "Electric Current": (1, 0.0015, 1.496, 0.99, 0),
    "Ember Bass": (0, 0.0015, 1.496, 1, 0),
    "Gilt": (1, 0.0015, 1.496, 1, 1),
    "Night Rider": (1, 0.0016, 0.598, 0.79, 1),
    "Heavy Weather": (1, 0.0016, 0.598, 0.79, 1),
    "Heel Tap": (1, 0.0016, 0.598, 1, 1),
    "Notchline": (1, 0.0015, 0.0466, 0.97, 1),
    "Cold Cut": (0, 0.0015, 1.186, 0, 0),
    "Low Ceiling": (1, 0.0015, 8, 0, 2),
    "Grass Court": (1, 0.0015, 1.208, 0, 0),
    "True North": (1, 0.2578, 0.598, 1, 0),
    "Nora": (1, 0.0016, 0.598, 0.79, 0),
    "Blunt": (1, 0.0015, 0.598, 0.79, 0),
    "Foam Glass": (1, 0.0015, 0.3282, 0.645, 0),
    "Oxide Horn": (0, 0.0186, 0.598, 1, 0),
    "Fluted Tape": (1, 0.0016, 0.598, 0.79, 0),
    "Ribbon Strings": (1, 0.2578, 0.598, 1, 0),
    "Copper Coil": (1, 0.045, 0.598, 0.79, 0),
    "Soft Landing": (1, 0.0016, 0.598, 0.79, 0),
    "Drift Hold": (1, 0.0016, 0.598, 0.79, 0),
    "Stance": (1, 0.0016, 0.598, 0.79, 0),
    "Tube Brass": (1, 0.4519, 0.598, 0.79, 0),
    "Beacon": (1, 1.549, 0.598, 1, 0),
    "Crest": (1, 0.0015, 0.598, 1, 0),
    "Silver Thread": (1, 0.0608, 0.598, 0.79, 0),
    "Satin": (1, 0.0016, 0.598, 0.79, 0),
    "Keepsake": (1, 0.0406, 0.598, 0.79, 0),
    "Shortwave": (1, 0.0016, 0.598, 0.79, 0),
    "Crosswind": (1, 0.0016, 0.598, 0.79, 0),
    "Spore": (1, 0.0406, 0.598, 0.79, 0),
    "Bent Bell": (1, 0.0016, 0.598, 0.79, 0),
    "Leaf Keys": (1, 0.0016, 0.598, 0.79, 0),
    "Home Keys": (1, 0.0016, 0.598, 0.79, 0),
    "Quicksilver": (1, 0.0016, 0.4323, 0, 0),
    "Ripple Keys": (1, 0.0016, 0.4323, 0, 0),
    "Double Tap": (1, 0.0016, 0.598, 0.79, 0),
    "Promenade": (1, 0.0015, 0.7643, 0.235, 0),
    "Soft Paws": (1, 0.0015, 1.022, 0.3075, 0),
    "Worn Keys": (1, 0.0015, 0.598, 0.79, 0),
    "Footprints": (1, 0.0015, 1.631, 0.0025, 0),
    "Clear Road": (1, 0.0016, 0.598, 0.3075, 0),
    "Outline": (1, 0.0015, 1.631, 0.0025, 0),
    "Pinlights": (1, 0.0015, 1.631, 0, 0),
    "Velvet Keys": (1, 0.0016, 0.598, 0.79, 0),
    "Greenhouse": (1, 0.0016, 0.598, 0.79, 1),
    "Fallow": (1, 0.5153, 1.631, 0.0025, 0),
    "Apparition": (1, 0.0015, 0.598, 0.79, 0),
    "Canopy": (1, 0.002, 0.598, 1, 0),
    "Bleepbox": (1, 0.1899, 0.0015, 0.9775, 0),
    "Windbreaker": (1, 0.002, 0.598, 0.79, 0),
    "Bottle Pop": (1, 0.0016, 0.0466, 0.97, 1),
    "Orbital Mouse": (1, 0.0016, 0.598, 0.79, 1),
    "Slipstream": (1, 0.0016, 0.598, 0.79, 0),
    "Wide Arc": (1, 0.0015, 0.0015, 0.9775, 0),
    "Fray": (1, 0.4828, 1.496, 1, 0),
    "Whistler": (1, 0.0016, 0.598, 0.79, 0),
}


def voicing_flags(loop, attack, decay, sustain, legato):
    """(loops, mono, settle seconds) for a keys preset on the Rhythm.

    It loops only when Play loops the sample and the amp envelope holds (a sound
    that fades while held keeps one pass). The loop starts once the attack, and
    the decay where the level falls to sustain, have passed."""
    loops = bool(loop) and sustain >= 0.05
    settle = attack + (decay if sustain < 0.99 else 0.0)
    return loops, legato != 0, settle


def play_voicing(xml, takes):
    """The VOICING fields from a preset's XML and its instrument takes."""
    state = xml.find("KEYSSTATE")
    params = {p.get("id"): p for p in state.iter("PARAM")} if state is not None else {}
    value = lambda name, default=0.0: float(params[name].get("value")) if name in params else default
    zone = next((t for t in takes if t["noteStart"] <= 60 <= t["noteEnd"]), takes[0] if takes else {})
    return (int(bool(zone.get("loop"))), value("AmpAttack"), value("AmpDecay"),
            value("AmpSustain", 1.0), round(value("LegatoType")))


def preset_files():
    return sorted((PLAY / "Factory Presets").glob("*/*.sampreset"))


def source_name(path):
    return re.sub(r"^\d+_", "", path.stem)


def preset_id(path):
    return re.sub(r"[^a-z0-9]+", "-", source_name(path).lower()).strip("-")


def preset_component(path):
    return path.read_bytes().split(b"VC2!", 1)[1]


def preset_xml(path):
    chunk = preset_component(path)
    length = struct.unpack_from("<I", chunk)[0]
    return ET.fromstring(chunk[4:4 + length].rstrip(b"\0"))


@functools.lru_cache(maxsize=64)
def instrument_records(path):
    with path.open("rb") as f:
        tag, count = struct.unpack("<4sI", f.read(8))
        if tag != b"ragk" or not 0 < count <= 5000:
            raise ValueError("Invalid instrument directory in " + path.name)
        f.seek(32)
        names = [f.read(64).split(b"\0", 1)[0].decode() for _ in range(count)]
        offsets = struct.unpack(f"<{count}I", f.read(4 * count))
        sizes = struct.unpack(f"<{count}I", f.read(4 * count))
        entries = dict(zip(names, zip(offsets, sizes)))
        offset, size = entries["instrument.json"]
        f.seek(offset)
        zones = json.loads(f.read(size).rstrip(b"\0"))["zones"]
        takes = []
        for zone_index, zone in enumerate(zones):
            for sample in zone["samples"]:
                name = sample["name"]
                f.seek(entries[name][0])
                header, _, frames = struct.unpack("<4sII", f.read(12))
                if header != b"vmgk" or frames < 1:
                    raise ValueError("Missing PCM frame count: " + name)
                match = re.search(r"RR\s*(\d+)\s*-\s*Velocity\s+(\d+)\s*-\s*(\d+)", name, re.I)
                if not match:
                    raise ValueError("Unknown sample mapping: " + name)
                rr, velocity, root = map(int, match.groups())
                takes.append(dict(sample, root=root, velocity=velocity, rr=rr - 1,
                                  zone=zone_index, noteStart=zone["noteStart"], noteEnd=zone["noteEnd"],
                                  frames=frames))
        return takes


@functools.lru_cache(maxsize=16)
def kit_records(path):
    data = path.read_bytes()
    # One vmgk payload per drum. Its prefix stores the original filename,
    # sample rate and frame count. Skip each payload by its own byte length.
    takes = []
    cursor = 0
    for i in range(12):
        pos = data.index(b"vmgk", cursor)
        size, frames = struct.unpack_from("<II", data, pos + 4)
        rate = round(struct.unpack_from("<d", data, pos - 24)[0])
        filename = re.search(rb"([\x20-\x7e]+\.(?:wav|aiff?))\x00$", data[cursor:pos - 24], re.I)
        # Play uses two rows of six pads on the Launchkey 4-by-4 drum map.
        root = (36, 37, 38, 39, 44, 45, 40, 41, 42, 43, 48, 49)[i]
        takes.append(dict(root=root, noteStart=root, noteEnd=root, rr=0, velocity=127,
                          name=unquote(filename.group(1).decode()) if filename else f"Drum {i + 1}",
                          samplerate=rate, frames=frames, loop=0, loopStart=0, loopEnd=frames,
                          zone=i, fundamental=None))
        cursor = pos + size
    return takes


@functools.lru_cache(maxsize=1)
def catalog():
    result = []
    for path in preset_files():
        identity, source = preset_id(path), source_name(path)
        xml = preset_xml(path)
        category = re.sub(r"^\d+_", "", path.parent.name)
        is_kit = xml.get("mode") == "1"
        state = xml.find("DRUMSSTATE" if is_kit else "KEYSSTATE")
        instrument = PLAY / state.attrib["FILE"]
        records = kit_records(instrument) if is_kit else instrument_records(instrument)
        controls = {x.get("id"): float(x.get("rawvalue")) for x in xml.findall("PARAM")}
        macros = [xml.find(f"MACRO{i}").get("NAME") for i in range(8)]
        knobs = [f"Knob{i+1}" for i in range(8)] + ["ReverbAmount", "DelayAmount", "CompressorAmount"]
        patch = [min(100, max(0, round(100 * controls[k]))) for k in knobs] + [50, 0, 0, 0, 0, 0]
        takes = [dict(t, file=f"/api/play/{identity}/{i}.wav") for i, t in enumerate(records)]
        entry = dict(id=identity, name=ALIASES.get(source, source), source=source, category=category,
                     kit=is_kit, macros=macros, patch=patch, takes=takes)
        if not is_kit:
            entry["loop"], entry["mono"], entry["settle"] = voicing_flags(*play_voicing(xml, records))
        result.append(entry)
    return result


def apply_preset(plugin, path):
    # Play saves a JUCE component state inside its own header. Put that state
    # in this installed VST's native preset wrapper, retaining its controller.
    original = plugin.preset_data
    table = struct.unpack_from("<Q", original, 40)[0]
    end = original.index(b"</PLUGINSTATE>") + len(b"</PLUGINSTATE>") + 1
    component = b"VC2!" + preset_component(path) + original[end:table]
    index = 48 + len(component)
    plugin.preset_data = (original[:40] + struct.pack("<Q", index) + component
                          + b"List" + struct.pack("<I", 2)
                          + b"Comp" + struct.pack("<QQ", 48, len(component))
                          + b"Cont" + struct.pack("<QQ", index, 0))
    # Play loads its sample bank asynchronously after applying component state.
    time.sleep(1)


def write_wav(path, pcm, rate):
    import numpy as np
    if not np.isfinite(pcm).all() or not np.any(np.abs(pcm) > 1e-7):
        raise RuntimeError("Play returned silent or invalid audio for " + path.parent.name)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".wav", delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        with wave.open(str(temp), "wb") as out:
            out.setparams((2, 2, rate, 0, "NONE", ""))
            out.writeframes(np.rint(np.clip(pcm.T, -1, 1) * 32767).astype("<i2").tobytes())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def host_lock():
    """Other local simulator instances can share both this host and its cache."""
    CACHE.mkdir(parents=True, exist_ok=True)
    with (CACHE / "host.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            if not lock.tell():
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            while True:
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as error:
                    if error.errno not in (errno.EAGAIN, errno.EACCES):
                        raise
                    time.sleep(.1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        # Closing the file releases the OS lock even on a crashed renderer.
        yield


def render(identity, index):
    preset = next((entry for entry in catalog() if entry["id"] == identity), None)
    if preset is None or not 0 <= index < len(preset["takes"]):
        raise ValueError("Unknown preset or take")
    folder = CACHE / identity
    selected = preset["takes"][index]
    pair = sorted(((i, t) for i, t in enumerate(preset["takes"])
                   if (t["zone"], t["velocity"]) == (selected["zone"], selected["velocity"])),
                  key=lambda item: item[1]["rr"])
    with host_lock():
        if any(not (folder / f"{i}.wav").is_file() for i, _ in pair):
            folder.mkdir(parents=True, exist_ok=True)
            path = next(p for p in preset_files() if preset_id(p) == identity)
            render_pair(path, pair, folder)
    return folder / f"{index}.wav"


RR_GAP = 4.0    # seconds between the hits that step Play's round robin, for tails to decay


def render_held(identity, seconds, note=60, velocity=127, tail=0.6, round_robin=0):
    """One note held for `seconds`, then `tail` seconds of release, as a cached stereo WAV.
    With `round_robin` N, N short hits first step Play's own round-robin counter in the same
    plug-in run, and the held note that follows plays its take N+1 (#639)."""
    preset = next((entry for entry in catalog() if entry["id"] == identity), None)
    if preset is None or not 0.5 <= seconds <= 30 or not 0 <= round_robin <= 3:
        raise ValueError("Unknown preset or hold length")
    folder = CACHE / identity
    rr = f"-rr{round_robin}" if round_robin else ""
    target = folder / f"held-{note}-{velocity}-{round(seconds * 1000)}{rr}.wav"
    with host_lock():
        if not target.is_file():
            from pedalboard import load_plugin
            folder.mkdir(parents=True, exist_ok=True)
            plugin = load_plugin(str(VST))
            apply_preset(plugin, next(p for p in preset_files() if preset_id(p) == identity))
            rate = 48000
            frames = round((seconds + tail) * rate)
            skip = round(round_robin * RR_GAP * rate)
            start = skip / rate
            messages = []
            for i in range(round_robin):
                messages += [(bytes((0x90, note, velocity)), i * RR_GAP), (bytes((0x80, note, 0)), i * RR_GAP + 0.2)]
            messages += [(bytes((0x90, note, velocity)), start), (bytes((0x80, note, 0)), start + seconds)]
            audio = plugin(messages, sample_rate=rate, duration=(skip + frames + 2) / rate, num_channels=2,
                           buffer_size=64)
            # The host rounds the duration down to whole frames, sometimes one
            # short. The two spare frames are trimmed off below.
            if audio.shape[0] != 2 or audio.shape[1] < skip + frames:
                raise RuntimeError("Incomplete stereo render for " + identity)
            write_wav(target, audio[:, skip:skip + frames], rate)
    return target


def render_pair(path, pair, folder):
    from pedalboard import load_plugin
    plugin = load_plugin(str(VST))
    apply_preset(plugin, path)
    # Trigger successive takes in the same plug-in run. Keep its native round-
    # robin counter and give release/FX tails time to decay between captures.
    messages, slices = [], []
    rate = int(pair[0][1]["samplerate"])
    cursor = 0
    for i, t in pair:
        start = cursor / rate
        end = (cursor + t["frames"]) / rate
        messages.extend([(bytes((0x90, t["root"], t["velocity"])), start),
                         (bytes((0x80, t["root"], 0)), end)])
        slices.append((i, cursor, cursor + t["frames"]))
        cursor = ((cursor + t["frames"] + 4 * rate + 63) // 64) * 64
    frames = slices[-1][2]
    audio = plugin(messages, sample_rate=rate, duration=(frames + 2) / rate, num_channels=2, buffer_size=64)
    if audio.shape[0] != 2 or audio.shape[1] < frames:
        raise RuntimeError("Incomplete stereo render for " + path.name)
    for i, start, end in slices:
        write_wav(folder / f"{i}.wav", audio[:, start:end], rate)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preset_id")
    parser.add_argument("take", type=int)
    args = parser.parse_args()
    print(render(args.preset_id, args.take))
