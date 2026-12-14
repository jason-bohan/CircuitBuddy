"""Render two short notes and their solo controls through the shipped Rings DSP."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys


RINGS_SHA256 = "c264bad645c457ae8cf3e4670eca3063ab2044e61c72d1070f064b9506ef1849"
PITCHES = (261.625565, 369.994423)  # MIDI 60 and 66
BLOCK = 32
GATE = 96
SECOND = 192
END = 1200
WINDOW = (344 * BLOCK, 536 * BLOCK)  # after both note-offs
SCENES = {"low": (0,), "high": (1,), "pair": (0, 1)}


def make_scene(rig, lanes):
    scene = rig.Scene("Rings")
    scene.block()
    # Sound 9 (Str pluck), both selector rows set to Sound. Lengthen damping and release.
    scene.opening([64, 64, 104, 64, 108, 64, 64, 36, 8, 0, 64, 64], [(16, 15)])
    first = len(scene.blocks)
    for lane, spacing in ((0, SECOND), (1, END - SECOND)):
        if lane in lanes:
            scene.note(lane, PITCHES[lane], 100)
        scene.block(GATE)
        if lane in lanes:
            scene.release_all([lane])
        scene.block(spacing - GATE)
    return scene, first


def tone_dbfs(samples, hz, rate):
    """Hann-windowed amplitude at one pitch, in dB relative to a full-scale sine."""
    real = imag = total = 0.0
    for index, sample in enumerate(samples):
        weight = 0.5 - 0.5 * math.cos(2 * math.pi * index / (len(samples) - 1))
        phase = 2 * math.pi * hz * index / rate
        real += weight * sample * math.cos(phase)
        imag += weight * sample * math.sin(phase)
        total += weight
    amplitude = 2 * math.hypot(real, imag) / (total * 2**23)
    return 20 * math.log10(max(1e-15, amplitude))


def assess(renders, rate):
    levels = {}
    for name, samples in renders.items():
        if len(samples) != END * BLOCK:
            raise ValueError(f"{name}: incomplete audio")
        tail = samples[slice(*WINDOW)]
        levels[name] = [tone_dbfs(tail, hz, rate) for hz in PITCHES]
    passed = all(
        levels["pair"][i] >= -65
        and abs(levels["pair"][i] - levels[solo][i]) <= 6
        and levels["pair"][i] - levels[other][i] >= 12
        for i, solo, other in ((0, "low", "high"), (1, "high", "low"))
    )
    return {"tail_levels_dbfs": levels, "both_tails_pass": passed}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sdk", type=Path, required=True, help="trusted local Arrhythmia checkout")
    ap.add_argument("--harness", type=Path, required=True, help="built SDK dsp-harness executable")
    ap.add_argument("--out", type=Path, required=True, help="new directory for WAVs and traces")
    args = ap.parse_args()
    sdk = args.sdk.resolve(strict=True)
    harness = args.harness.resolve(strict=True)
    engine = sdk / "web/engines/rings.dse"
    if hashlib.sha256(engine.read_bytes()).hexdigest() != RINGS_SHA256:
        ap.error("this fixture requires the catalogued Rings 1.2.2 binary")
    sys.path.insert(0, str(sdk / "tools/dsp/emulator/runners"))
    import measure
    import rig
    from abi3 import FS

    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    # The harness LOAD command accepts a single token. A local filename also works
    # when the SDK, harness executable or output directory contains spaces.
    os.chdir(out)
    body = Path("rings.u24be")
    body.write_bytes(measure.engine_body(engine))
    renders = {}
    for name, lanes in SCENES.items():
        scene, first = make_scene(rig, lanes)
        run = rig.execute(harness, out, name, rig.stimulus(scene, body))
        if len(run["blocks"]) != len(scene.blocks) or not all(
            b["done"] and b["entered"] and b["returned"] and b["mixed"] for b in run["blocks"]
        ):
            raise ValueError(f"{name}: incomplete harness run")
        renders[name] = rig.audio(run, scene, first)
        rig.write_wav(out / f"{name}.wav", renders[name], rate=round(FS))
    result = {"engine_sha256": RINGS_SHA256, "sample_rate_hz": FS,
              "window_samples": WINDOW, **assess(renders, FS)}
    report = json.dumps(result, indent=2) + "\n"
    (out / "result.json").write_text(report, encoding="utf-8")
    print(report, end="")
    return 0 if result["both_tails_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
