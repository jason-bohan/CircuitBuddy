"""Build Buddy Afterglow's native Rhythm pack and stereo listening demo offline."""
import argparse
import io
import json
import math
import struct
import sys
import wave
import zipfile
from array import array
from pathlib import Path

if __package__:
    from .rhythm_project_format import (
        PATTERN_LOCKS_AT, PATTERN_STRIDE, PROJECT_MAGIC, PROJECT_SIZE, PROJECT_VERSION,
        SAMPLE_PARAMS_AT, SAMPLE_PARAMS_STRIDE, SAMPLE_SLOTS_AT, pattern_offset)
    from .package_arrhythmia_modules import verify_module
else:
    from rhythm_project_format import (
        PATTERN_LOCKS_AT, PATTERN_STRIDE, PROJECT_MAGIC, PROJECT_SIZE, PROJECT_VERSION,
        SAMPLE_PARAMS_AT, SAMPLE_PARAMS_STRIDE, SAMPLE_SLOTS_AT, pattern_offset)
    from package_arrhythmia_modules import verify_module


SOUNDS = Path(__file__).resolve().parents[1] / "web" / "afterglow-sounds"
PACK = "Rhythm/04_Afterglow"
# Two bars of sixteenths. Each note is (step, semitones above sample root, velocity).
PARTS = (
    [(0, 3, 78), (6, 7, 69), (11, 10, 61), (16, 0, 76), (22, 3, 70), (29, 7, 65)],
    [(0, 0, 108), (7, 7, 76), (10, 0, 89), (16, -4, 106), (23, 3, 77), (26, -4, 92)],
    [(3, 12, 70), (9, 15, 60), (14, 7, 79), (19, 10, 67), (25, 12, 73), (30, 7, 59)],
    [(0, 0, 74), (16, -4, 79)],
    [(0, 0, 112), (8, 0, 98), (11, 0, 70), (16, 0, 110), (24, 0, 102), (30, 0, 74)],
    [(4, 0, 98), (12, 0, 106), (20, 0, 97), (27, 0, 46), (28, 0, 105)],
    [(i, 0, (76, 52, 63, 48)[i // 2 % 4]) for i in range(0, 32, 2)],
    [(7, 0, 60), (15, 0, 69), (22, 0, 56), (31, 0, 68)],
)


def grid_fx():
    """Sixteen authored repeat/reverse/gater settings, seven bytes per pad."""
    return b"".join(bytes((effect, rate, 0, 0, 0, 0, 0)) for effect in (2, 0, 1, 2)
                    for rate in (1, 3, 5, 7))


def session(bpm, demo=False):
    """Native RUSE v1. Build from fields, so no donor project or private data is embedded."""
    data = bytearray(PROJECT_SIZE)
    struct.pack_into("<4sIII", data, 0, PROJECT_MAGIC, len(data), PROJECT_VERSION, 1)
    data[16:48] = (b"Afterglow Demo" if demo else b"Buddy Afterglow").ljust(32)
    data[0x34:0x37] = bytes((bpm, 50, 3))  # straight sixteenths
    empty = bytes((0, 6, 0, 0, 7, 255, 0, 0))
    for track, notes in enumerate(PARTS):
        data[SAMPLE_SLOTS_AT + track] = track        # native PCM file slot
        data[0x28CF4 + track] = 72           # play the recorded pitch
        data[0x28D06 + track] = 3
        params = SAMPLE_PARAMS_AT + SAMPLE_PARAMS_STRIDE * track
        data[params + 5] = 16
        # Tune, start, length, slope, distortion, HP, LP, resonance.
        data[params + 10:params + 18] = bytes((64, 0, 127, 64, 0, 0, 127, 0))
        data[params + 19] = 127
        data[params + 26:params + 28] = bytes((100, 64))  # mixer level and pan
        for pattern in range(8):
            base = pattern_offset(track, pattern)
            data[base:base + 256] = empty * 32
            data[base + 0x100:base + 0x104] = bytes((31 if pattern == 0 else 15, 0, 3, 0))
            data[base + PATTERN_LOCKS_AT:base + PATTERN_STRIDE] = b"\xff" * (12 * 192)  # no parameter locks
            if pattern == 0 and (demo or track != 0):  # keep track 1 free for the module
                for step, pitch, velocity in notes:
                    pos = base + 8 * step
                    data[pos:pos + 8] = bytes((72 + pitch, 6, 1, velocity, 7, 255, 0, 0))
    # Stock slice boundaries: sixteen equally spaced points per track.
    for track in range(8):
        for index in range(16):
            struct.pack_into("<HH", data, 0x28E9A + 64 * track + 4 * index, index * 1024, 1023)
    data[0x2909C:0x2909C + 112] = grid_fx()
    return bytes(data)


def samples(presets):
    result = []
    for row in presets:
        raw = (SOUNDS / row["file"]).read_bytes()
        with wave.open(io.BytesIO(raw), "rb") as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 48000):
                raise ValueError(f"Expected mono 16-bit 48 kHz PCM in {row['file']}")
            pcm = array("h", wav.readframes(wav.getnframes()))
        if sys.byteorder != "little":
            pcm.byteswap()
        result.append((raw, pcm))
    return result


def pack_bytes(manifest, sources):
    pack_files = {"Sessions/00_Buddy Afterglow.ncs": session(manifest["bpm"]),
                  "Sessions/01_Afterglow Demo.ncs": session(manifest["bpm"], demo=True),
                  "engine.cfg": b"none\n", "meta/00_META.ncm": bytes((1, 0)),
                  "GridFx/00_GRIDFX.ncg": grid_fx()}
    for row, (raw, _) in zip(manifest["presets"], sources, strict=True):
        pack_files[f"PCM/{row['slot'] - 1:02}_{row['name']}.wav"] = raw
    files = {f"{PACK}/{name}": data for name, data in pack_files.items()}
    module = SOUNDS.parents[1] / "rhythm-companion" / "afterglow" / "07bdplay.mod"
    data = module.read_bytes()
    verify_module(module.name, data)
    files[f"Modules/{module.name}"] = data
    for name, path in (("README.txt", SOUNDS / "README.txt"),
                       ("Original sound sketch.txt", SOUNDS / "Original sound sketch.txt"),
                       ("licenses/Arrhythmia.txt", module.parents[1] / "ARRHYTHMIA-LICENSE.txt"),
                       ("licenses/MPL-2.0.txt", SOUNDS.parents[1] / "LICENSE")):
        files[name] = path.read_text(encoding="utf-8").encode("utf-8")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name)  # fixed timestamp, no local paths
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_STORED)
    return buffer.getvalue()


def demo_bytes(bpm, sources):
    rate = 24000
    step_length = rate * 60 / bpm / 4
    size = math.ceil(64 * step_length) + 2 * rate
    left, right = array("f", [0.0]) * size, array("f", [0.0]) * size
    pans = (-.34, 0, .45, .18, 0, .1, -.24, .38)
    for track, (notes, (_, pcm)) in enumerate(zip(PARTS, sources, strict=True)):
        for repeat in (0, 32):
            for step, pitch, velocity in notes:
                at = round((repeat + step) * step_length)
                stride = 48000 / rate * 2 ** (pitch / 12)
                end = min(size - at, int((len(pcm) - 1) / stride))
                level = velocity / 127
                for i in range(end):
                    position = i * stride
                    frame = int(position)
                    sample = (pcm[frame] + (pcm[frame + 1] - pcm[frame]) * (position - frame)) * level
                    left[at + i] += sample * (1 - pans[track])
                    right[at + i] += sample * (1 + pans[track])
    peak = max(max(abs(v) for v in ch) for ch in (left, right))
    gain = 29000 / peak
    stereo = array("h")
    for i in range(size):
        fade = min(1, (size - 1 - i) / (.05 * rate))
        stereo.extend((round(left[i] * gain * fade), round(right[i] * gain * fade)))
    if sys.byteorder != "little":
        stereo.byteswap()
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((2, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(stereo.tobytes())
    return buffer.getvalue()


def build(directory):
    manifest = json.loads((SOUNDS / "manifest.json").read_text(encoding="utf-8"))
    source = samples(manifest["presets"])
    directory.mkdir(parents=True, exist_ok=True)
    (directory / manifest["pack"]).write_bytes(pack_bytes(manifest, source))
    (directory / manifest["demo"]).write_bytes(demo_bytes(manifest["bpm"], source))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="local output directory")
    build(parser.parse_args().directory)
