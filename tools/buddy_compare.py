# SPDX-License-Identifier: MPL-2.0
"""Record Buddy Play on the hardware next to the simulator, and compare them (#640).

Three steps, all on the laptop that has Play installed:

  1. sim: render a held chord through the simulator's own Buddy Play voice
     (web/pressure-bloom.js and web/buddy-play-voice.js) in headless Chromium, offline:
       python tools/buddy_compare.py sim "Wide Arc" build/compare/wide-arc-sim.wav
  2. record: hold the same chord on the FM-1 (Buddy Play page, preset chosen, tracks
     3-8) and record the Rhythm's master out from an audio interface:
       python tools/buddy_compare.py record build/compare/wide-arc-hw.wav
     It counts down, records HOLD + TAIL seconds and finds the chord's start itself.
  3. compare: python tools/buddy_compare.py compare build/compare/wide-arc-sim.wav \
       build/compare/wide-arc-hw.wav

The report gives, for each recording, level (RMS over the held chord and peak), stereo
width (L/R correlation and side level under mid), how long it sounds and its spectrum
(centroid and octave bands), then the hardware's difference and whether it is within
the match limits. Width, length and spectrum don't depend on the interface's gain.
Level does: record the drums once (the same Buddy Backbeat bar in the simulator and on
the Rhythm), compare them with --hold set to the bar's length, and pass the level
difference as --level-offset.

Analysis uses the standard library only, so it runs in CI. `sim` needs Playwright
(pip install playwright; python -m playwright install chromium); `record` needs
sounddevice (pip install sounddevice). The Play renders stay on this computer.
"""
import argparse
import base64
import cmath
import json
import math
import mimetypes
import re
import struct
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RATE = 48000
CHORD = (60, 64, 67, 71)        # C-E-G-B around middle C
HOLD = 8.0                      # seconds the chord is held
TAIL = 2.0                      # seconds recorded after the release
BANDS = (63, 125, 250, 500, 1000, 2000, 4000, 8000)   # octave band centres, Hz
SETTLE = 0.5                    # the held window starts this long after the onset
FFT = 4096

# How close the hardware must be to count as a match.
LIMITS = dict(level_db=3.0, correlation=0.2, length_ratio=0.25, centroid_octaves=1 / 3, band_db=6.0)


def read_wav(path):
    """(rate, left, right) as floats in -1..1 from 8/16/24/32-bit PCM, mono or stereo."""
    with wave.open(str(path)) as w:
        channels, width, rate, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(frames)
    if channels not in (1, 2):
        raise ValueError(f"{path}: expected mono or stereo, not {channels} channels")
    count = len(raw) // width
    if width == 1:
        values = [(b - 128) / 128 for b in raw]
    elif width == 2:
        values = [v / 32768 for v in struct.unpack(f"<{count}h", raw)]
    elif width == 3:
        values = [int.from_bytes(raw[i:i + 3], "little", signed=True) / 8388608 for i in range(0, len(raw), 3)]
    elif width == 4:
        values = [v / 2147483648 for v in struct.unpack(f"<{count}i", raw)]
    else:
        raise ValueError(f"{path}: unsupported sample width {width}")
    if channels == 1:
        return rate, values, values
    return rate, values[0::2], values[1::2]


def write_wav(path, left, right, rate=RATE):
    """A stereo 24-bit WAV from floats in -1..1."""
    out = bytearray()
    for a, b in zip(left, right):
        for v in (a, b):
            out += max(-8388608, min(8388607, round(v * 8388607))).to_bytes(3, "little", signed=True)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setparams((2, 3, rate, 0, "NONE", ""))
        w.writeframes(bytes(out))


def db(power_or_amplitude, power=False):
    if power_or_amplitude <= 0:
        return -120.0
    return (10 if power else 20) * math.log10(power_or_amplitude)


def fft(values):
    """Radix-2 FFT of a real list whose length is a power of two."""
    n = len(values)
    data = [complex(v) for v in values]
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            data[i], data[j] = data[j], data[i]
    size = 2
    while size <= n:
        step = cmath.exp(-2j * math.pi / size)
        for start in range(0, n, size):
            w = 1
            for k in range(size // 2):
                a, b = data[start + k], data[start + k + size // 2] * w
                data[start + k], data[start + k + size // 2] = a + b, a - b
                w *= step
        size *= 2
    return data


def spectrum(mono, rate, start, end, frames=16):
    """Average power per FFT bin over up to `frames` Hann windows in [start, end)."""
    window = [0.5 - 0.5 * math.cos(2 * math.pi * i / (FFT - 1)) for i in range(FFT)]
    span = end - start - FFT
    if span < 0:
        raise ValueError("The held part is shorter than one analysis window")
    count = max(1, min(frames, span // (FFT // 2) + 1))
    power = [0.0] * (FFT // 2)
    for f in range(count):
        at = start + (span * f // (count - 1) if count > 1 else 0)
        bins = fft([mono[at + i] * window[i] for i in range(FFT)])
        for k in range(FFT // 2):
            power[k] += abs(bins[k]) ** 2 / count
    return power


def analyse(path, hold=HOLD):
    """Level, width, length and spectrum of one recording of a held chord."""
    rate, left, right = read_wav(path)
    mono = [(a + b) / 2 for a, b in zip(left, right)]
    peak = max((abs(v) for v in left + right), default=0.0)
    if peak < 1e-4:
        raise ValueError(f"{path}: silent")
    onset = next(i for i, v in enumerate(mono) if abs(v) >= peak * 0.05)
    start = min(len(mono), onset + round(SETTLE * rate))
    end = min(len(mono), onset + round(hold * rate))
    if end - start < FFT:
        raise ValueError(f"{path}: the chord is held for less than {SETTLE + FFT / rate:.2f} s")
    held_l, held_r = left[start:end], right[start:end]
    ll = sum(v * v for v in held_l)
    rr = sum(v * v for v in held_r)
    lr = sum(a * b for a, b in zip(held_l, held_r))
    mid = sum(((a + b) / 2) ** 2 for a, b in zip(held_l, held_r))
    side = sum(((a - b) / 2) ** 2 for a, b in zip(held_l, held_r))
    # How long it sounds: from the onset to the last 50 ms window within 30 dB of the loudest.
    block = round(0.05 * rate)
    energies = [sum(v * v for v in mono[i:i + block]) / block for i in range(onset, len(mono) - block + 1, block)]
    loudest = max(energies)
    last = max(i for i, e in enumerate(energies) if e >= loudest * 1e-3)
    power = spectrum(mono, rate, start, end)
    hz = [k * rate / FFT for k in range(FFT // 2)]
    total = sum(power[1:]) or 1e-30
    centroid = sum(f * p for f, p in zip(hz[1:], power[1:])) / total
    bands = {}
    for centre in BANDS:
        lo, hi = centre / math.sqrt(2), centre * math.sqrt(2)
        bands[centre] = db(sum(p for f, p in zip(hz, power) if lo <= f < hi) / total, power=True)
    return dict(
        file=str(path), onset=onset / rate,
        rms_db=db(((ll + rr) / (2 * len(held_l))), power=True), peak_db=db(peak),
        correlation=lr / math.sqrt(ll * rr) if ll and rr else 1.0,
        side_db=db(side / mid, power=True) if mid else 0.0,
        length=(last + 1) * block / rate, centroid=centroid, bands=bands)


def compare(sim, hw, level_offset=0.0):
    """Rows of (what, simulator, hardware, difference, within the limit) for two analyses."""
    rows = []
    level = hw["rms_db"] - level_offset - sim["rms_db"]
    rows.append(("Level (RMS dB)", sim["rms_db"], hw["rms_db"] - level_offset, level, abs(level) <= LIMITS["level_db"]))
    rows.append(("Peak (dBFS)", sim["peak_db"], hw["peak_db"] - level_offset, hw["peak_db"] - level_offset - sim["peak_db"], None))
    corr = hw["correlation"] - sim["correlation"]
    rows.append(("L/R correlation", sim["correlation"], hw["correlation"], corr, abs(corr) <= LIMITS["correlation"]))
    rows.append(("Side under mid (dB)", sim["side_db"], hw["side_db"], hw["side_db"] - sim["side_db"], None))
    ratio = hw["length"] / sim["length"] - 1
    rows.append(("Sounds for (s)", sim["length"], hw["length"], ratio, abs(ratio) <= LIMITS["length_ratio"]))
    octaves = math.log2(hw["centroid"] / sim["centroid"]) if sim["centroid"] and hw["centroid"] else 0.0
    rows.append(("Centroid (Hz)", sim["centroid"], hw["centroid"], octaves, abs(octaves) <= LIMITS["centroid_octaves"]))
    for centre in BANDS:
        diff = hw["bands"][centre] - sim["bands"][centre]
        loud = max(hw["bands"][centre], sim["bands"][centre]) > -30   # only bands that carry the sound
        rows.append((f"{centre} Hz band (dB of total)", sim["bands"][centre], hw["bands"][centre], diff,
                     abs(diff) <= LIMITS["band_db"] if loud else None))
    return rows


def report(sim, hw, level_offset=0.0):
    rows = compare(sim, hw, level_offset)
    units = {"Sounds for (s)": "{:+.0%}", "Centroid (Hz)": "{:+.2f} oct"}
    lines = [f"Simulator: {sim['file']}", f"Hardware:  {hw['file']}"
             + (f" (level offset {level_offset:+.1f} dB)" if level_offset else ""), "",
             f"{'':28}{'simulator':>11}{'hardware':>11}{'difference':>13}"]
    for what, a, b, diff, ok in rows:
        mark = "" if ok is None else ("  match" if ok else "  DIFFERS")
        lines.append(f"{what:28}{a:11.2f}{b:11.2f}{units.get(what, '{:+.2f}').format(diff):>13}{mark}")
    failed = [r[0] for r in rows if r[4] is False]
    lines += ["", "Matches the simulator within the limits." if not failed else "Differs: " + ", ".join(failed)]
    return "\n".join(lines), not failed


PAGE = "<!doctype html><meta charset=utf-8><title>Buddy Play render</title>"
RENDER = """async ({takes, patch, chord, hold, tail, rate}) => {
  const {bloomPlayer} = await import('/web/pressure-bloom.js');
  const frames = Math.round((hold + tail) * rate);
  const ctx = new OfflineAudioContext(2, frames, rate);
  const player = bloomPlayer(takes);
  if (patch) player.setPatch(patch);
  await player.load(ctx, chord.map(pitch => ({pitch, velocity: 127})));
  chord.forEach((pitch, i) => player.attack(ctx, ctx.destination, null, 'key' + i, pitch, 127, 0));
  chord.forEach((pitch, i) => player.release('key' + i, hold));
  const buffer = await ctx.startRendering();
  const pcm = new Int16Array(frames * 2), l = buffer.getChannelData(0), r = buffer.getChannelData(1);
  for (let i = 0; i < frames; i++) {
    pcm[2 * i] = Math.max(-32768, Math.min(32767, Math.round(l[i] * 32767)));
    pcm[2 * i + 1] = Math.max(-32768, Math.min(32767, Math.round(r[i] * 32767)));
  }
  const bytes = new Uint8Array(pcm.buffer);
  let text = '';
  for (let i = 0; i < bytes.length; i += 32768) text += String.fromCharCode(...bytes.subarray(i, i + 32768));
  return btoa(text);
}"""


def render_sim(takes, out, take_file, patch=None, chord=CHORD, hold=HOLD, tail=TAIL, executable=None):
    """Render `chord` held for `hold` seconds through the simulator's Buddy Play voice.

    takes: the preset's take list as the simulator gets it (tools/play_presets.py catalog);
    take_file(url_path) gives the local WAV for each take's `file`. Writes a 16-bit stereo WAV."""
    from playwright.sync_api import sync_playwright
    origin = "http://buddy-compare.local"

    def serve(route):
        path = route.request.url[len(origin):].split("?")[0]
        if path == "/":
            return route.fulfill(status=200, content_type="text/html", body=PAGE)
        if path.startswith("/web/"):
            local = (ROOT / path.lstrip("/")).resolve()
            if (ROOT / "web") in local.parents and local.is_file():
                kind = "text/javascript" if local.suffix in (".js", ".mjs") else mimetypes.guess_type(local.name)[0]
                return route.fulfill(status=200, content_type=kind or "application/octet-stream", body=local.read_bytes())
        local = take_file(path)
        if local is not None:
            return route.fulfill(status=200, content_type="audio/wav", body=Path(local).read_bytes())
        route.fulfill(status=404, body="")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=executable, args=["--mute-audio"])
        try:
            page = browser.new_page()
            page.route(origin + "/**", serve)
            page.goto(origin + "/")
            encoded = page.evaluate(RENDER, dict(takes=takes, patch=patch, chord=list(chord),
                                                 hold=hold, tail=tail, rate=RATE))
        finally:
            browser.close()
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setparams((2, 2, RATE, 0, "NONE", ""))
        w.writeframes(base64.b64decode(encoded))
    return out


def sim_preset(name, out, chord=CHORD, hold=HOLD, tail=TAIL):
    """The simulator's rendering of one Buddy Play preset, by its Buddy name or Play id."""
    sys.path.insert(0, str(ROOT / "tools"))
    import play_presets
    entry = next((p for p in play_presets.catalog() if name in (p["name"], p["id"], p["source"])), None)
    if entry is None:
        raise SystemExit(f"No Play preset named {name!r}")

    def take_file(path):
        match = re.fullmatch(r"/api/play/([a-z0-9-]+)/(\d+)\.wav", path)
        return play_presets.render(match[1], int(match[2])) if match and match[1] == entry["id"] else None

    return render_sim(entry["takes"], out, take_file, entry.get("patch"), chord, hold, tail)


def record(out, seconds, device=None, countdown=3):
    """Record the interface's first two inputs for `seconds` after a countdown."""
    import time
    try:
        import sounddevice
    except ModuleNotFoundError:
        raise SystemExit("Recording needs sounddevice: pip install sounddevice")
    for n in range(countdown, 0, -1):
        print(f"Hold the chord in {n}...", flush=True)
        time.sleep(1)
    print(f"Recording {seconds:.1f} s: hold the chord for {HOLD:.0f} s, then let go.", flush=True)
    audio = sounddevice.rec(round(seconds * RATE), samplerate=RATE, channels=2, dtype="float32", device=device)
    sounddevice.wait()
    write_wav(out, [float(f[0]) for f in audio], [float(f[1]) for f in audio])
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sim", help="render the simulator's Buddy Play voice offline")
    s.add_argument("preset", help="Buddy name, such as 'Wide Arc'")
    s.add_argument("out", type=Path)
    r = sub.add_parser("record", help="record the Rhythm's master out from an audio interface")
    r.add_argument("out", type=Path)
    r.add_argument("--device", help="input device name or number (python -m sounddevice lists them)")
    c = sub.add_parser("compare", help="compare a simulator and a hardware recording")
    c.add_argument("sim", type=Path)
    c.add_argument("hw", type=Path)
    c.add_argument("--level-offset", type=float, default=0.0,
                   help="dB the hardware recording runs hotter than the simulator on the same drums")
    c.add_argument("--json", action="store_true", help="print the two analyses as JSON as well")
    c.add_argument("--hold", type=float, default=HOLD,
                   help="seconds analysed from each start (8 for the chord; a drum bar's length to calibrate)")
    a = sub.add_parser("analyse", help="analyse one recording")
    a.add_argument("wav", type=Path)
    a.add_argument("--hold", type=float, default=HOLD)
    args = parser.parse_args(argv)
    if args.command == "sim":
        print(sim_preset(args.preset, args.out))
    elif args.command == "record":
        device = int(args.device) if args.device and args.device.isdigit() else args.device
        print(record(args.out, HOLD + TAIL + 1.0, device))
    elif args.command == "analyse":
        print(json.dumps(analyse(args.wav, args.hold), indent=2))
    else:
        sim, hw = analyse(args.sim, args.hold), analyse(args.hw, args.hold)
        text, ok = report(sim, hw, args.level_offset)
        print(text)
        if args.json:
            print(json.dumps(dict(simulator=sim, hardware=hw), indent=2))
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
