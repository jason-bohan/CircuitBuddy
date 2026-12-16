"""Stage the personal Blunt rehearsal from a read-only snapshot of 00_Buddy."""
import argparse
import io
import re
import struct
import wave
from pathlib import Path

from play_presets import ROOT, catalog, render
from package_arrhythmia_modules import verify_module


def pack_space(pack):
    if not any((pack / "Sessions").glob("*_Buddy Backbeat.ncs")):
        raise ValueError("Expected the Buddy Backbeat project in the reference pack")
    slots = set()
    seconds = 0
    for path in (pack / "PCM").iterdir():
        if path.suffix.lower() != ".wav":
            continue
        match = re.fullmatch(r"(\d+)_(.+)\.wav", path.name, re.I)
        if not match or int(match[1]) in slots or int(match[1]) >= 128:
            raise ValueError(f"Unrecognized or duplicate sample slot: {path.name}")
        if match[2].casefold() == "blunt":
            raise ValueError("This pack already contains Blunt")
        slots.add(int(match[1]))
        data = bytearray(path.read_bytes())
        # Rhythm-authored WAVs may leave RIFF length at zero. Repair in memory.
        if data[:8] == b"RIFF\0\0\0\0":
            struct.pack_into("<I", data, 4, len(data) - 8)
        with wave.open(io.BytesIO(data)) as w:
            seconds += w.getnframes() / w.getframerate()
    slot = next((i for i in range(128) if i not in slots), None)
    if slot is None:
        raise ValueError("Pack has no free sample slot")
    return slot, seconds


def stage(pack, output):
    import numpy as np
    slot, used = pack_space(pack)
    preset = next(p for p in catalog() if p["id"] == "blunt-force")
    index = next(i for i, t in enumerate(preset["takes"])
                 if (t["root"], t["rr"], t["velocity"]) == (60, 0, 127))
    with wave.open(str(render(preset["id"], index))) as source:
        if source.getparams()[:3] != (2, 2, 48000):
            raise ValueError("Expected a stereo 16-bit 48 kHz capture")
        pcm = np.frombuffer(source.readframes(source.getnframes()), "<i2")
    mono = pcm.reshape(-1, 2).mean(axis=1)
    if used + len(mono)/48000 > 220:
        raise ValueError("Not enough sample time in this pack for the full take")
    mono[-480:] *= np.linspace(1, 0, 480)
    if max(abs(mono)) < 128:
        raise ValueError("Silent mono capture")
    module = ROOT / "rhythm-companion/blunt/08blunt.mod"
    image = module.read_bytes()
    verify_module(module.name, image)
    card = output / "card-additions"
    card.mkdir(parents=True, exist_ok=False)
    pcm_dir = card / "Rhythm/00_Buddy/PCM"
    pcm_dir.mkdir(parents=True)
    dest = pcm_dir / f"{slot:02}_Blunt.wav"
    with wave.open(str(dest), "wb") as w:
        w.setparams((1, 2, 48000, 0, "NONE", ""))
        w.writeframes(mono.round().astype("<i2").tobytes())
    (card / "Modules").mkdir()
    (card / "Modules" / module.name).write_bytes(image)
    print(f"{dest.name}: {len(mono)} frames. Pack rehearsal: {used:.2f} + {len(mono)/48000:.2f} seconds.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference_pack", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    stage(args.reference_pack, args.output)
