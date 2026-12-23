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

A wide preset, whose left and right sides differ (correlation under WIDE_CORRELATION),
is staged as a pair instead: `NN_Name.wav` holds the left side and `NN_Name R.wav`
the right, and the FM-1 plays each key on two tracks panned hard left and right.
When the pack has room (ZONE_MIN seconds a take), each synth preset is also captured
at low and high C (`NN_Name lo.wav`, `NN_Name hi.wav`, and `lo R`, `hi R` for a pair),
and the FM-1 plays each key from the nearest one. If there is still room, a mono preset
whose middle C has velocity layers or round robins in Play also gets `NN_Name soft.wav`
(its softest layer) and `NN_Name rr.wav` (its second round robin): the FM-1 plays the
soft take for soft keys and alternates the round robin on the others. Every synth take is brought to a
common loudness (TARGET_RMS_DB, peaks under CEILING_DB); each kit gets one gain for all
its hits. The report lists each preset's
width, how much the mono fold would lose, and the gain applied.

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


def stereo(path, frames=None):
    """A stereo 16-bit capture as two lists of 48 kHz samples (left, right), cut to frames.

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
    channels = [list(pcm[0::2]), list(pcm[1::2])]
    if rate != RATE:
        channels = [resample(c, rate) for c in channels]
    return [c[:frames] if frames is not None else c for c in channels]


def finish(samples, path, gain=1.0, fade_out=True):
    """16-bit samples with `gain` applied and, unless it is a loop, the last 10 ms faded out."""
    import array
    import sys
    count = len(samples)
    fade = min(480, count) if fade_out else 0
    out = array.array("h", bytes(2 * count))
    peak = 0
    for i in range(count):
        value = samples[i] * gain
        if i >= count - fade:
            value *= (count - 1 - i) / max(1, fade - 1)
        value = max(-32768, min(32767, round(value)))
        out[i] = value
        peak = max(peak, abs(value))
    check(count and peak >= 128, f"Silent capture: {path}")
    if sys.byteorder == "big":
        out.byteswap()
    return out


def mono(path, frames=None):
    """Mix a stereo 16-bit capture to 48 kHz mono, trim it and fade its last 10 ms."""
    left, right = stereo(path, frames)
    return finish([(a + b) / 2 for a, b in zip(left, right)], path)


# Width (#637). Folding a stereo take to one mono track as (L+R)/2 keeps all of a centred
# sound and half the power of two unrelated sides: a take whose sides differ loses level
# and its spread. Below WIDE_CORRELATION a synth take is staged as a left/right pair that
# the FM-1 plays on two tracks panned hard left and right.
WIDE_CORRELATION = 0.6
FOLD_REPORT_DB = 3.0    # the report flags takes that lose more than this in the fold


def width(left, right):
    """(L/R correlation, dB of power lost by folding to (L+R)/2)."""
    ll = sum(a * a for a in left)
    rr = sum(b * b for b in right)
    lr = sum(map(operator.mul, left, right))
    if not ll or not rr:
        return 1.0, 0.0
    folded = (ll + rr + 2 * lr) / 4
    lost = 10 * math.log10((ll + rr) / 2 / folded) if folded > 0 else 99.0
    return lr / math.sqrt(ll * rr), lost


# Level (#638). Each synth take is scaled to a common loudness, the RMS of its held part,
# unless that would push its peak past the ceiling. Kits keep their hits' relative levels
# and get one gain per kit, set by their loudest peak.
TARGET_RMS_DB = -18.0
CEILING_DB = -1.0


def db(value):
    return 20 * math.log10(value) if value > 0 else -120.0


def level_gain(channels, held):
    """The gain that brings the held part to TARGET_RMS_DB, capped so no peak passes CEILING_DB."""
    power = sum(v * v for c in channels for v in c[:held]) / max(1, held * len(channels))
    peak = max((abs(v) for c in channels for v in c), default=0)
    if not peak:
        return 1.0
    ceiling = 32767 * 10 ** (CEILING_DB / 20) / peak
    target = 32768 * 10 ** (TARGET_RMS_DB / 20) / math.sqrt(power) if power else ceiling
    return min(target, ceiling)


LOOP_FADE = 0.25        # seconds crossfaded where a sustain loop wraps


def loop_points(pcm, settle, held):
    """Where a seamless sustain loop runs in a held take: (start, end, crossfade frames).

    It starts once the attack and decay have settled (at most half way into the hold) and runs to
    the note-off, moved back to where the waveform best matches the audio just before the start
    (up to 50 ms, 20 Hz), so the crossfade joins two copies in phase rather than cancelling."""
    end = min(len(pcm), round(held * RATE))
    start = min(round((settle + 0.1) * RATE), end // 2)
    fade = min(round(LOOP_FADE * RATE), (end - start) // 4, start)
    probe = min(480, fade)
    reference = pcm[start - probe:start]
    best, best_score = end, None
    for e in range(end, max(start + 2 * fade, end - round(0.05 * RATE)), -1):
        window = pcm[e - probe:e]
        score = sum(map(operator.mul, window, reference))
        if best_score is None or score > best_score:
            best, best_score = e, score
    return start, best, fade


def loop_take(pcm, points):
    """The loop at points (the Rhythm's Loop mode repeats the whole sample).

    Its last crossfade frames fade into the audio just before its start, so the wrap continues
    the sound instead of jumping. The attack is left out: the FM-1 fades each looped note in.
    A left/right pair shares the points found on its mix, so both sides wrap together."""
    start, end, fade = points
    out = list(pcm[start:end])
    count = len(out)
    for i in range(fade):
        w = (i + 1) / (fade + 1)
        j = count - fade + i
        out[j] = out[j] * (1 - w) + pcm[start - fade + i] * w
    return out


def write_mono(path, pcm):
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", ""))
        w.writeframes(pcm.tobytes())


# Zones (#635). The Rhythm transposes one take for every key, so far from its root the
# timbre shifts and the take runs longer (down) or shorter (up). When a pack has the time,
# each synth preset is also captured at low and high C, and the FM-1 plays the nearest.
ROOTS = (60, 36, 84)                    # MIDI notes: middle C first, then C two octaves down and up
ZONE_SUFFIX = {60: "", 36: " lo", 84: " hi"}
ZONE_MIN = 4.0                          # zones only when every take still gets this many seconds


def layers(preset):
    """The middle-C layers Play has for a preset (#639): [(suffix, velocity, round robin)]. A
    soft take when its middle-C zone has more than one velocity layer, played at the softest
    layer's velocity, and a second round robin when the zone has one."""
    zone = [t for t in preset.get("takes", []) if t.get("noteStart", 0) <= 60 <= t.get("noteEnd", 127)]
    found = []
    velocities = sorted({t.get("velocity", 127) for t in zone})
    if len(velocities) > 1:
        found.append((" soft", velocities[0], 0))
    if any(t.get("rr", 0) > 0 for t in zone):
        found.append((" rr", 127, 1))
    return found


def plan(presets, base_seconds, base_slots, wide=0, zones=1, extra=0):
    """Each synth take gets an equal share of the pack's free time; a wide preset has two takes
    per zone, and `extra` layer takes are added at middle C."""
    takes = (len(presets) + wide) * zones + extra
    check(takes + base_slots <= PACK_SLOTS, "Too many presets for one pack")
    free = PACK_SECONDS - MARGIN - base_seconds
    share = min(MAX_TAKE, free / max(1, takes))
    check(share >= 1.0, f"Only {share:.2f} s per preset; free some sample time in the reference pack")
    return share


def capture(render_held, preset, share, note=60, **layer):
    """A preset's held take at `note` for this share: (left, right), correlation, dB lost in the fold.
    `layer` passes velocity and round_robin for a layer take."""
    sides = stereo(render_held(preset["id"], share - TAIL, note=note, **layer), round(share * RATE))
    held = round((share - TAIL) * RATE)
    return (sides,) + width(sides[0][:held], sides[1][:held])


def note_name(note):
    return f"C{note // 12 - 1}"


def synth_pack(synths, base_seconds, base_slots, render_held):
    """[(name, 16-bit take)] and report lines for a synth pack's presets.

    Every preset is captured at middle C at the mono share first and its width measured. Wide
    presets take two slots per zone, and low and high C are added when every take still gets
    ZONE_MIN seconds; when either changes the share, middle C is captured again to fit."""
    share = plan(synths, base_seconds, base_slots)
    takes = {p["id"]: capture(render_held, p, share) for p in synths}
    wide = {p["id"] for p in synths if takes[p["id"]][1] < WIDE_CORRELATION}
    try:
        roots = ROOTS if plan(synths, base_seconds, base_slots, len(wide), len(ROOTS)) >= ZONE_MIN else ROOTS[:1]
    except ValueError:
        roots = ROOTS[:1]
    # Layers (#639) come after the zones: a mono preset's soft take and second round robin,
    # only when the zones are staged and every take still gets ZONE_MIN seconds.
    extras = {p["id"]: layers(p) for p in synths if p["id"] not in wide} if len(roots) > 1 else {}
    count = sum(len(v) for v in extras.values())
    try:
        if count and plan(synths, base_seconds, base_slots, len(wide), len(roots), count) < ZONE_MIN:
            extras, count = {}, 0
    except ValueError:
        extras, count = {}, 0
    for p in synths:
        longest = p["name"] + max([ZONE_SUFFIX[r] for r in roots] + [s for s, _, _ in extras.get(p["id"], [])],
                                  key=len) + (" R" if p["id"] in wide else "")
        check(len(longest) <= 24, f"Name too long for its zone and side takes: {p['name']!r}")
    fitted = plan(synths, base_seconds, base_slots, len(wide), len(roots), count)
    if fitted != share:
        share = fitted
        takes = {p["id"]: (capture(render_held, p, share)[0],) + takes[p["id"]][1:] for p in synths}
    slots, lines = [], []
    if len(roots) > 1:
        lines.append(f"  zones at {', '.join(note_name(r) for r in sorted(roots))}, {share:.1f} s per take")
    if count:
        lines.append(f"  {count} layer takes at middle C (soft, second round robin)")
    for p in synths:
        (left, right), correlation, lost = takes[p["id"]]
        loop = bool(p.get("loop"))   # Play loops it and its level holds: loop it on the Rhythm too
        gain = None
        # (suffix, root, layer): the zones, then a mono preset's layers at middle C.
        variants = [(ZONE_SUFFIX[r], r, {}) for r in roots] + \
                   [(sfx, 60, dict(velocity=v, round_robin=rr)) for sfx, v, rr in extras.get(p["id"], [])]
        for suffix, root, layer in variants:
            if root != 60 or layer:
                (left, right), _, _ = capture(render_held, p, share, root, **layer)
            sides = [left, right] if p["id"] in wide else [[(a + b) / 2 for a, b in zip(left, right)]]
            held = round((share - TAIL) * RATE)
            if loop:
                points = loop_points([(a + b) / 2 for a, b in zip(left, right)], p.get("settle", 0.0), share - TAIL)
                sides = [loop_take(side, points) for side in sides]
                held = len(sides[0])
            # Middle C sets the preset's gain; the other zones share it, so the level follows the
            # keyboard as Play's does, lowered only where a zone would pass the ceiling. A soft
            # take is brought to the common loudness itself: it carries the soft timbre, and the
            # Rhythm already turns a soft note down by its velocity.
            if gain is None or layer.get("velocity", 127) < 127:
                zone_gain = level_gain(sides, held)
            else:
                zone_gain = min(gain, level_gain(sides, 0))
            gain = zone_gain if gain is None else gain
            name = p["name"] + suffix
            for side_name, side in zip([name, name + " R"], sides):
                slots.append((side_name, finish(side, side_name, zone_gain, fade_out=not loop)))
        lines.append(f"  {p['name']}: L/R correlation {correlation:+.2f}, fold loses {lost:.1f} dB"
                     f"{' (over %.0f dB)' % FOLD_REPORT_DB if lost > FOLD_REPORT_DB else ''}, "
                     f"{'left/right pair' if p['id'] in wide else 'mono'}, gain {db(gain):+.1f} dB")
    return slots, lines


def kit_pack(kits, render_take):
    """Twelve mono hits per kit, all of a kit's hits under one gain set by its loudest peak."""
    slots, lines = [], []
    for p in kits:
        hits = []
        for i, _ in enumerate(p["takes"]):
            left, right = stereo(render_take(p["id"], i))
            hits.append([(a + b) / 2 for a, b in zip(left, right)])
        gain = level_gain(hits, 0)
        for i, hit in enumerate(hits):
            name = f"{p['name'][:20]} {i + 1:02}"
            slots.append((name, finish(hit, name, gain)))
        lines.append(f"  {p['name']}: {len(hits)} hits, gain {db(gain):+.1f} dB")
    return slots, lines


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
            slots, lines = synth_pack(synths, base_seconds, len(base), render_held)
        else:
            slots, lines = kit_pack(kits, render_take)
        free = (n for n in range(PACK_SLOTS) if n not in used)
        for name, pcm in slots:
            slot = next(free, None)
            check(slot is not None, f"{category}: more than {PACK_SLOTS} samples")
            write_mono(pcm_dir / f"{slot:02}_{name}.wav", pcm)
            seconds += len(pcm) / RATE
        check(seconds <= PACK_SECONDS, f"{category}: {seconds:.1f} s exceeds the pack's {PACK_SECONDS} s")
        report.append(f"{folder.name}: {len(slots)} samples, {seconds:.1f} of {PACK_SECONDS} s")
        report.extend(lines)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("reference_pack", type=Path, help="read-only copy of 00_Buddy, inside a copy of the card's Rhythm folder")
    parser.add_argument("output", type=Path, help="new staging directory")
    args = parser.parse_args()
    for line in stage(args.reference_pack, args.output):
        print(line)
