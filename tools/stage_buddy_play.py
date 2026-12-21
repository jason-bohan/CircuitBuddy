# SPDX-License-Identifier: MPL-2.0
"""Stage one Rhythm pack per Buddy Play category from the local Play install.

Example (Windows, with the local Play host Python):
  build/play-vst-host/Scripts/python.exe tools/stage_buddy_play.py \
      "Backups/Rhythm-2026-12-21/Rhythm/00_Buddy" build/buddy-play-packs

Each synth category becomes a pack holding a copy of Buddy Backbeat and its
eight track samples, plus one mono take per preset, named by its Buddy name
(`NN_Ember Bass.wav`). The FM-1 finds those names on whichever pack is loaded
and PRESETS steps through them. Each take is middle C held for an equal share
of the pack's free sample time. A preset that Play loops and whose level holds
(VOICING in play_presets.py) is cut to a seamless sustain loop instead, which
the FM-1 plays in the Rhythm's Loop mode. A drum kit category becomes a pack of
twelve hits per kit (`NN_Slate 01.wav`), with no Backbeat copy.

The renders are Novation's samples: they stay on this computer. The tool
writes a new staging directory only, never a card. Copy the staged
`Rhythm/NN_...` folders to the card yourself, with the Rhythm powered off.
"""
import argparse
import io
import math
import operator
import re
import shutil
import struct
import wave
from pathlib import Path

PACK_SECONDS = 220      # sample time the Rhythm loads for one pack
PACK_SLOTS = 128
MARGIN = 1.0            # seconds left free in each pack
MAX_TAKE = 20.0         # longest held take; Blunt's full take was 15.16 s
TAIL = 0.6              # release captured after the note-off
RATE = 48000
SLOTS_AT = 0x28CEC      # eight track sample slots in a native project
STEM = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,23}")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def wav_seconds(data):
    data = bytearray(data)
    # Rhythm-authored WAVs may leave RIFF length at zero. Repair in memory.
    if data[:8] == b"RIFF\0\0\0\0":
        struct.pack_into("<I", data, 4, len(data) - 8)
    with wave.open(io.BytesIO(bytes(data))) as w:
        return w.getnframes() / w.getframerate()


def backbeat(pack):
    """The Buddy Backbeat project and the WAVs its eight tracks play."""
    sessions = sorted((pack / "Sessions").glob("*_Buddy Backbeat.ncs"))
    check(len(sessions) == 1, "Expected one Buddy Backbeat project in the reference pack")
    image = sessions[0].read_bytes()
    check(image[:4] == b"RUSE", "Buddy Backbeat is not a native Rhythm project")
    wanted = set(image[SLOTS_AT:SLOTS_AT + 8])
    samples = {}
    for path in (pack / "PCM").iterdir():
        match = re.fullmatch(r"(\d+)_(.+)\.wav", path.name, re.I)
        if match and int(match[1]) in wanted:
            check(int(match[1]) not in samples, f"Duplicate sample slot {match[1]}")
            samples[int(match[1])] = path
    check(set(samples) == {s for s in wanted if s < PACK_SLOTS},
          "A Buddy Backbeat track sample is missing from the reference pack")
    seconds = sum(wav_seconds(p.read_bytes()) for p in samples.values())
    return sessions[0], samples, seconds


def free_pack_numbers(rhythm, count):
    used = {int(m[1]) for p in rhythm.iterdir() if (m := re.match(r"(\d\d)_", p.name))} if rhythm.is_dir() else set()
    free = [n for n in range(1, 32) if n not in used]
    check(len(free) >= count, f"The card needs {count} free pack numbers, only {len(free)} are free")
    return free[:count]


def pack_name(category):
    name = re.sub(r"[^A-Za-z0-9 &_-]+", " ", category).strip()
    return " ".join(name.split())[:20] or "Buddy Play"


def resample(samples, rate, half=16):
    """Convert mono samples to 48 kHz with a Hann-windowed sinc, without extra packages."""
    step = math.gcd(rate, RATE)
    up, down = RATE // step, rate // step
    phases = []
    for phase in range(up):
        taps = []
        for k in range(1 - half, half + 1):
            x = k - phase / up
            sinc = math.sin(math.pi * x) / (math.pi * x) if x else 1.0
            taps.append(sinc * (0.5 + 0.5 * math.cos(math.pi * x / half)))
        gain = sum(taps)
        phases.append([t / gain for t in taps])
    padded = [0.0] * (half - 1) + list(samples) + [0.0] * (half + 1)
    out = []
    for n in range(len(samples) * up // down):
        at, phase = divmod(n * down, up)
        out.append(sum(map(operator.mul, phases[phase], padded[at:at + 2 * half])))
    return out


def mono(path, frames=None):
    """Mix a stereo 16-bit capture to 48 kHz mono, trim it and fade its last 10 ms.

    Some Play kits are recorded at 44.1 kHz and are converted here.
    """
    import array
    import sys
    with wave.open(str(path)) as source:
        rate = source.getframerate()
        check(source.getparams()[:2] == (2, 2) and rate in (44100, RATE),
              f"Expected a stereo 16-bit 44.1 or 48 kHz capture: {path}")
        pcm = array.array("h", source.readframes(source.getnframes()))
    if sys.byteorder == "big":
        pcm.byteswap()
    mix = [(left + right) / 2 for left, right in zip(pcm[0::2], pcm[1::2])]
    if rate != RATE:
        mix = resample(mix, rate)
    if frames is not None:
        mix = mix[:frames]
    count = len(mix)
    fade = min(480, count)
    out = array.array("h", bytes(2 * count))
    peak = 0
    for i in range(count):
        value = mix[i]
        if i >= count - fade:
            value *= (count - 1 - i) / max(1, fade - 1)
        value = max(-32768, min(32767, round(value)))
        out[i] = value
        peak = max(peak, abs(value))
    check(count and peak >= 128, f"Silent capture: {path}")
    if sys.byteorder == "big":
        out.byteswap()
    return out


LOOP_FADE = 0.25        # seconds crossfaded where a sustain loop wraps


def loop_take(pcm, settle, held):
    """A seamless sustain loop from a held take (the Rhythm's Loop mode repeats the whole sample).

    It starts once the attack and decay have settled (at most half way into the hold) and runs to
    the note-off. Its last LOOP_FADE seconds fade into the audio just before its start, so the
    wrap continues the sound instead of jumping. The attack is left out: the FM-1 fades each
    looped note in."""
    import array
    end = min(len(pcm), round(held * RATE))
    start = min(round((settle + 0.1) * RATE), end // 2)
    fade = min(round(LOOP_FADE * RATE), (end - start) // 4, start)
    # Move the end back to where the waveform best matches the audio just before the start,
    # so the crossfade joins two copies in phase rather than cancelling (up to 50 ms, 20 Hz).
    probe = min(480, fade)
    reference = pcm[start - probe:start]
    best, best_score = end, None
    for e in range(end, max(start + 2 * fade, end - round(0.05 * RATE)), -1):
        window = pcm[e - probe:e]
        score = sum(a * b for a, b in zip(window, reference))
        if best_score is None or score > best_score:
            best, best_score = e, score
    end = best
    out = array.array("h", pcm[start:end])
    count = len(out)
    for i in range(fade):
        w = (i + 1) / (fade + 1)
        j = count - fade + i
        out[j] = max(-32768, min(32767, round(out[j] * (1 - w) + pcm[start - fade + i] * w)))
    return out


def write_mono(path, pcm):
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", ""))
        w.writeframes(pcm.tobytes())


def plan(presets, base_seconds, base_slots):
    """Each synth preset gets an equal share of the pack's free time."""
    check(len(presets) + base_slots <= PACK_SLOTS, "Too many presets for one pack")
    free = PACK_SECONDS - MARGIN - base_seconds
    share = min(MAX_TAKE, free / max(1, len(presets)))
    check(share >= 1.0, f"Only {share:.2f} s per preset; free some sample time in the reference pack")
    return share


def stage(reference, output, catalog=None, render_held=None, render_take=None):
    if catalog is None or render_held is None or render_take is None:
        import play_presets
        catalog = catalog or play_presets.catalog
        render_held = render_held or play_presets.render_held
        render_take = render_take or play_presets.render
    reference = reference.absolute()
    session, base, base_seconds = backbeat(reference)
    groups = {}
    for preset in catalog():
        groups.setdefault(preset["category"], []).append(preset)
    check(groups, "The Play catalog is empty")
    for presets in groups.values():
        for p in presets:
            check(STEM.fullmatch(p["name"]) and p["name"] == p["name"].strip(),
                  f"Buddy name unsuitable for a Rhythm file: {p['name']!r}")
    numbers = free_pack_numbers(reference.parent, len(groups))
    output.mkdir(parents=True, exist_ok=False)
    report = []
    for number, (category, presets) in zip(numbers, groups.items()):
        folder = output / "Rhythm" / f"{number:02}_{pack_name(category)}"
        pcm_dir = folder / "PCM"
        pcm_dir.mkdir(parents=True)
        kits = [p for p in presets if p.get("kit")]
        synths = [p for p in presets if not p.get("kit")]
        check(not (kits and synths), f"{category} mixes drum kits and instruments")
        used, slots, seconds = set(), [], 0.0
        if synths:
            (folder / "Sessions").mkdir()
            shutil.copyfile(session, folder / "Sessions" / session.name)
            for slot, path in base.items():
                shutil.copyfile(path, pcm_dir / path.name)
                used.add(slot)
            seconds = base_seconds
            share = plan(synths, base_seconds, len(base))
            for p in synths:
                take = mono(render_held(p["id"], share - TAIL), round(share * RATE))
                if p.get("loop"):   # Play loops it and its level holds: loop it on the Rhythm too
                    take = loop_take(take, p.get("settle", 0.0), share - TAIL)
                slots.append((p["name"], take))
        else:
            for p in kits:
                for i, t in enumerate(p["takes"]):
                    slots.append((f"{p['name'][:20]} {i + 1:02}", mono(render_take(p["id"], i))))
        free = (n for n in range(PACK_SLOTS) if n not in used)
        for name, pcm in slots:
            slot = next(free, None)
            check(slot is not None, f"{category}: more than {PACK_SLOTS} samples")
            write_mono(pcm_dir / f"{slot:02}_{name}.wav", pcm)
            seconds += len(pcm) / RATE
        check(seconds <= PACK_SECONDS, f"{category}: {seconds:.1f} s exceeds the pack's {PACK_SECONDS} s")
        report.append(f"{folder.name}: {len(slots)} samples, {seconds:.1f} of {PACK_SECONDS} s")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("reference_pack", type=Path, help="read-only copy of 00_Buddy, inside a copy of the card's Rhythm folder")
    parser.add_argument("output", type=Path, help="new staging directory")
    args = parser.parse_args()
    for line in stage(args.reference_pack, args.output):
        print(line)
