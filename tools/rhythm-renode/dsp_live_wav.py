"""The emulated Rhythm's audio on the main chip's clock (roadmap step 6).

`rhythm-dsp --serve ... --wav live.wav` records the DSP's output in DSP time: live.wav (24-bit stereo),
live.wav.times.txt (a DSP time every 4,800 frames) and, in its --out report, a LINK_OFFSET line each time the
DSP ran ahead of the link. This turns that into a 16-bit stereo WAV at 48,046.875 Hz whose frame 0 is link time 0,
so dsp_trace.py's scenario marks (the "M us text" lines of its trace.txt) fall on the right frames, and the
result can stand in for tools/rhythm_voice.py's sample player (RecordedVoices).

    python tools/rhythm-renode/dsp_live_wav.py build/rhythm-renode/dsp-link-n8 --out build/rhythm-renode/n8-link.wav
    python tools/rhythm-renode/dsp_live_wav.py build/rhythm-renode/dsp-link-n8 --marks   # level and pitch per mark

The recordings are Novation's sound program at work on the card's samples: keep them and their output under
build/. Stdlib only.
"""
import argparse
import array
import bisect
import math
import re
import sys
import wave
from pathlib import Path

RATE = 48046.875


def read_run(run):
    """(frames as two lists of floats -1..1, [(frame, dsp_us)], [(link_us, offset_us)]) from a run dir."""
    run = Path(run)
    with wave.open(str(run / "live.wav")) as w:
        channels, width, n = w.getnchannels(), w.getsampwidth(), w.getnframes()
        raw = w.readframes(n)
    if width != 3 or channels != 2:
        raise ValueError(f"expected 24-bit stereo, got {8 * width}-bit x {channels}")
    left, right, scale = [], [], float(1 << 23)
    for i in range(0, len(raw) - 5, 6):
        a = raw[i] | raw[i + 1] << 8 | raw[i + 2] << 16
        b = raw[i + 3] | raw[i + 4] << 8 | raw[i + 5] << 16
        left.append((a - (1 << 24) if a & 0x800000 else a) / scale)
        right.append((b - (1 << 24) if b & 0x800000 else b) / scale)
    times = []
    for line in (run / "live.wav.times.txt").read_text().splitlines():
        if line and not line.startswith("#"):
            frame, us = line.split()[:2]
            times.append((int(frame), float(us)))
    offsets = [(int(m.group(1)), int(m.group(2))) for m in
               re.finditer(r"^LINK_OFFSET link_us (\d+) offset_us (\d+)", (run / "live.txt").read_text(), re.M)]
    return (left, right), times, offsets


def read_marks(run):
    """[(link_us, text)] from the run's Renode trace (dsp_trace.py run --out <run>/renode)."""
    marks = []
    trace = Path(run) / "renode" / "trace.txt"
    if trace.exists():
        with open(trace, encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("M "):
                    _, us, text = line.rstrip("\n").split(" ", 2)
                    marks.append((float(us), text))
    return marks


class LinkClock:
    """Maps link time (the main chip's clock) to a frame of live.wav."""

    def __init__(self, times, offsets):
        if len(times) < 2:
            raise ValueError("live.wav.times.txt needs two or more lines")
        self.frames, self.dsp = [f for f, _ in times], [u for _, u in times]
        self.link, self.offset = [lk for lk, _ in offsets], [o for _, o in offsets]

    def dsp_us(self, link_us):
        i = bisect.bisect_right(self.link, link_us) - 1
        return link_us + (self.offset[i] if i >= 0 else 0)

    def frame(self, link_us):
        us = self.dsp_us(link_us)
        i = min(max(bisect.bisect_right(self.dsp, us) - 1, 0), len(self.dsp) - 2)
        f0, f1, u0, u1 = self.frames[i], self.frames[i + 1], self.dsp[i], self.dsp[i + 1]
        return int(round(f0 + (f1 - f0) * (us - u0) / (u1 - u0)))


def link_pcm(run, start_us=0, end_us=None):
    """16-bit little-endian stereo at RATE from start_us to end_us of link time (to the recording's end)."""
    (left, right), times, offsets = read_run(run)
    clock = LinkClock(times, offsets)
    if end_us is None:
        last = offsets[-1][1] if offsets else 0
        end_us = clock.dsp[-1] - last + (len(left) - clock.frames[-1]) / RATE * 1e6
    out = array.array("h")
    n = max(0, int((end_us - start_us) * RATE / 1e6))
    for i in range(n):
        f = clock.frame(start_us + i * 1e6 / RATE)
        if 0 <= f < len(left):
            out.append(max(-32768, min(32767, int(left[f] * 32767))))
            out.append(max(-32768, min(32767, int(right[f] * 32767))))
        else:
            out.extend((0, 0))
    if sys.byteorder != "little":
        out.byteswap()
    return out.tobytes()


def level_db(samples):
    if not samples:
        return -240.0
    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
    return 20 * math.log10(rms) if rms > 1e-12 else -240.0


def crossings_hz(samples, rate):
    """A rough pitch: zero crossings of the mean-removed signal."""
    if len(samples) < 2:
        return 0.0
    mean = sum(samples) / len(samples)
    n = sum(1 for a, b in zip(samples, samples[1:]) if (a - mean) * (b - mean) < 0)
    return n / 2 / (len(samples) / rate)


def mark_table(run):
    """[(link_ms, text, left dB, right dB, Hz)] for each scenario mark after the boot, to the next mark."""
    (left, right), times, offsets = read_run(run)
    clock = LinkClock(times, offsets)
    marks = [m for m in read_marks(run) if m[0] > 0]
    rows = []
    for (us, text), nxt in zip(marks, marks[1:] + [(marks[-1][0] + 300000, "")] if marks else []):
        a, b = clock.frame(us), clock.frame(nxt[0])
        a, b = max(0, a), min(len(left), b)
        rows.append((us / 1000, text, level_db(left[a:b]), level_db(right[a:b]), crossings_hz(left[a:b], RATE)))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("run", help="the --serve run's folder (live.wav, live.wav.times.txt, live.txt)")
    ap.add_argument("--out", help="write the link-time WAV here")
    ap.add_argument("--from-ms", type=float, default=0.0)
    ap.add_argument("--to-ms", type=float)
    ap.add_argument("--marks", action="store_true", help="print level and pitch for each scenario mark")
    args = ap.parse_args(argv)
    if args.out:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from rhythm_voice import wav_bytes
        pcm = link_pcm(args.run, args.from_ms * 1000, None if args.to_ms is None else args.to_ms * 1000)
        Path(args.out).write_bytes(wav_bytes(pcm))
        print(f"{args.out}: {len(pcm) // 4} frames")
    if args.marks:
        for ms, text, lt, rt, hz in mark_table(args.run):
            print(f"{ms:9.0f} {text[:32]:32s} L {lt:7.1f} R {rt:7.1f} dB  {hz:6.0f} Hz")
    if not args.out and not args.marks:
        ap.error("give --out, --marks or both")


if __name__ == "__main__":
    main()
