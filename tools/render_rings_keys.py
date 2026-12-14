"""Render the browser's seven Str pluck keys with the Arrhythmia DSP harness."""

import argparse
from contextlib import chdir
import hashlib
import math
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import wave

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse_rings import BLOCK, RINGS_SHA256

ROOTS = (48, 54, 60, 66, 72, 78, 84)
HELD_BLOCKS = 3200
FADE_SECONDS = 0.12


def write_key(path, samples, rate):
    # Keep the original gain relationship between keys. Taper only the end of
    # the finite recording so a held voice can reach silence at the file edge.
    fade = round(FADE_SECONDS * rate)
    frames = bytearray()
    for i, sample in enumerate(samples):
        left = len(samples) - 1 - i
        gain = 0.5 - 0.5 * math.cos(math.pi * left / fade) if left < fade else 1.0
        pcm = round(sample * gain / 256)
        if not -32768 < pcm < 32767:
            raise ValueError(f"{path.name}: sample reached a 16-bit rail")
        frames.extend(struct.pack("<h", pcm))
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, round(rate), 0, "NONE", "not compressed"))
        wav.writeframes(frames)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sdk", required=True, type=Path, help="trusted Arrhythmia SDK checkout")
    ap.add_argument("--harness", required=True, type=Path, help="built SDK dsp-harness executable")
    ap.add_argument("--out", required=True, type=Path, help="new directory for the seven WAVs")
    args = ap.parse_args()
    sdk = args.sdk.resolve(strict=True)
    harness = args.harness.resolve(strict=True)
    out = args.out.resolve()
    engine = sdk / "web/engines/rings.dse"
    if hashlib.sha256(engine.read_bytes()).hexdigest() != RINGS_SHA256:
        ap.error("this render requires the catalogued Rings 1.2.2 binary")
    sys.path.insert(0, str(sdk / "tools/dsp/emulator/runners"))
    import measure
    import rig
    from abi3 import FS

    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        ap.error("choose a new output directory")
    # LOAD uses an unquoted filename. Stage the body beside the transient traces,
    # then publish a complete set on the same volume even if a render fails.
    with TemporaryDirectory(dir=out.parent) as temporary, chdir(temporary):
        body = Path("rings.u24be")
        body.write_bytes(measure.engine_body(engine))
        keys = Path("keys")
        keys.mkdir()
        for note in ROOTS:
            scene = rig.Scene(str(note))
            scene.block()
            scene.opening([64, 64, 104, 64, 108, 64, 64, 36, 8, 0, 64, 64], [(16, 15)])
            first = len(scene.blocks)
            scene.note(0, 440 * 2 ** ((note - 69) / 12), 100)
            scene.block(HELD_BLOCKS)
            run = rig.execute(harness, Path("."), "key", rig.stimulus(scene, body))
            if len(run["blocks"]) != len(scene.blocks) or not all(
                b["done"] and b["entered"] and b["returned"] and b["mixed"] for b in run["blocks"]
            ):
                raise ValueError(f"MIDI {note}: incomplete DSP run")
            samples = rig.audio(run, scene, first)
            if len(samples) != HELD_BLOCKS * BLOCK or not any(samples):
                raise ValueError(f"MIDI {note}: missing audio")
            write_key(keys / f"{note}.wav", samples, FS)
        keys.rename(out)


if __name__ == "__main__":
    main()
