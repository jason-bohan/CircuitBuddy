"""Render Accent and Slide controls through the pinned Arrhythmia 303 DSP."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys


ENGINE_SHA256 = "d3049668c2c92ff8123ea0dd04fbcca76280d5fb52b36460f84dba5df83ae93a"
BLOCK = 32
NEXT = 188  # one sixteenth at ~120 BPM, rounded to a DSP block
SECOND_GATE = 420
TAIL = 150
SCENES = ("ordinary", "accent", "retrigger", "slide")


def make_scene(rig, abi, name):
    scene = rig.Scene("303")
    scene.block()
    # Classic Acid: neutral macros except a deliberately long slide time.
    # Untransposed selector, preset 1 (index zero), and default engine-page knobs.
    scene.opening([64, 64, 64, 64, 64, 64, 64, 127, 0, 0, 64, 64],
                  [(16, 0), (17, 64), (18, 19), (19, 64), (20, 64)])
    first = len(scene.blocks)
    scene.note(0, 110, 127 if name == "accent" else 96)
    scene.block(NEXT)
    # An ended gate sends RELEASE. On an overlapping different pitch the host
    # reuses the mono lane with KILL then ONSET and no previous RELEASE.
    scene.publish((abi.kill if name == "slide" else abi.release)(0, scene.gen[0]))
    if name in ("retrigger", "slide"):
        scene.note(0, 220, 96)
    scene.block(SECOND_GATE)
    if name in ("retrigger", "slide"):
        scene.release_all([0])
    scene.block(TAIL)
    return scene, first


def window(samples, rate, start, end):
    return samples[round(start * rate):round(end * rate)]


def dbfs(samples):
    rms = math.sqrt(sum(x * x for x in samples) / len(samples))
    return 20 * math.log10(max(1e-15, rms / 2**23))


def peak_hz(samples, rate):
    """Strongest Hann-windowed bin in the expected fundamental band."""
    # Downsample only for this narrow-band analysis of the fixed engine fixture.
    signal = samples[::3]
    mean = sum(signal) / len(signal)
    weights = [(value - mean) * (1 - math.cos(2 * math.pi * i / (len(signal) - 1))) / 2
               for i, value in enumerate(signal)]

    def power(frequency):
        step = math.tau * frequency * 3 / rate
        real = sum(value * math.cos(i * step) for i, value in enumerate(weights))
        imag = sum(value * math.sin(i * step) for i, value in enumerate(weights))
        return real * real + imag * imag

    return max(range(42, 130), key=power)


def assess(samples, rate):
    expected = BLOCK * (NEXT + SECOND_GATE + TAIL)
    if set(samples) != set(SCENES) or any(len(wave) != expected for wave in samples.values()):
        raise ValueError("Missing or incomplete 303 fixture audio")
    prefix = NEXT * BLOCK
    same_first_note = samples["ordinary"][:prefix] == samples["retrigger"][:prefix] == samples["slide"][:prefix]
    attack = {name: dbfs(window(samples[name], rate, .02, .10)) for name in ("ordinary", "accent")}
    release = {name: dbfs(window(samples[name], rate, .15, .19)) for name in ("ordinary", "accent")}
    ranges = [(.030, .100), (.135, .195), (.20, .26), (.29, .37)]
    pitches = {name: [peak_hz(window(samples[name], rate, lo, hi), rate) for lo, hi in ranges]
               for name in ("retrigger", "slide")}
    retrigger, slide = pitches["retrigger"], pitches["slide"]
    return {
        "same_ordinary_first_note": same_first_note,
        "attack_rms_dbfs": attack, "release_rms_dbfs": release,
        "pitch_windows_sec": ranges, "pitch_hz": pitches,
        "accent_pass": (attack["ordinary"] > -50 and
                        attack["accent"] - attack["ordinary"] >= 4 and
                        release["accent"] > -65 and release["ordinary"] < -90),
        "slide_pass": (same_first_note and 50 <= retrigger[0] <= 60 and
                       all(107 <= value <= 113 for value in retrigger[1:]) and
                       66 <= slide[1] <= 90 and slide[1] + 8 <= slide[2] and
                       slide[2] + 4 <= slide[3] and abs(slide[3] - retrigger[3]) <= 7),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sdk", type=Path, required=True, help="trusted pinned local Arrhythmia SDK")
    ap.add_argument("--harness", type=Path, required=True, help="externally built SDK dsp-harness")
    ap.add_argument("--out", type=Path, required=True, help="new folder for WAVs and traces")
    args = ap.parse_args()
    sdk, harness = args.sdk.resolve(strict=True), args.harness.resolve(strict=True)
    engine = sdk / "web/engines/303.dse"
    if hashlib.sha256(engine.read_bytes()).hexdigest() != ENGINE_SHA256:
        ap.error("the fixture requires the catalogued 303.dse 1.0.0")
    sys.path.insert(0, str(sdk / "tools/dsp/emulator/runners"))
    import abi3
    import measure
    import rig

    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    os.chdir(out)
    data = Path("303.u24be")
    data.write_bytes(measure.engine_body(engine))
    waves = {}
    for name in SCENES:
        scene, first = make_scene(rig, abi3, name)
        run = rig.execute(harness, out, name, rig.stimulus(scene, data))
        if len(run["blocks"]) != len(scene.blocks) or not all(
            b["done"] and b["entered"] and b["returned"] and b["mixed"] for b in run["blocks"]
        ):
            raise ValueError(f"{name}: incomplete DSP harness run")
        waves[name] = rig.audio(run, scene, first)
        rig.write_wav(out / f"{name}.wav", waves[name], rate=round(abi3.FS))
    result = {"engine_sha256": ENGINE_SHA256, "sample_rate_hz": abi3.FS, **assess(waves, abi3.FS)}
    report = json.dumps(result, indent=2) + "\n"
    (out / "result.json").write_text(report, encoding="utf-8")
    print(report, end="")
    return 0 if result["accent_pass"] and result["slide_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
