#!/usr/bin/env python3
"""Compare matched sustained-tone PCM WAV captures without touching either file.

Low RMS spans are candidate dropouts, not a diagnosis of USB, firmware,
FM-1 xruns, the H2 input, or the Rhythm's audio. For the owner bench only.
"""
import argparse
import json
import math
import statistics
import struct
import sys
import wave
from pathlib import Path

FLOOR_DB = -180.0
QUIET_DB = -45.0
MATCH_DB = 6.0
BASELINE_SPREAD_DB = 6.0
CONTROL_MARGIN_DB = 6.0


def db_rms(square_sum, frames, scale):
    if not square_sum:
        return FLOOR_DB
    return max(FLOOR_DB, 10 * math.log10(square_sum / frames / (scale * scale)))


def pcm_values(data, width):
    if width == 1:
        return (v - 128 for v in data)
    if width == 2 or width == 4:
        return (v[0] for v in struct.iter_unpack("<h" if width == 2 else "<i", data))
    if width == 3:
        return (int.from_bytes(data[i:i + 3], "little", signed=True)
                for i in range(0, len(data), 3))
    raise ValueError("unsupported PCM sample width")


def measure(wav, start, windows, window_frames):
    width = wav.getsampwidth()
    channels = wav.getnchannels()
    scale = 1 << (width * 8 - 1)
    levels = [[] for _ in range(channels)]
    fullscale = [0] * channels
    wav.setpos(start)
    for _ in range(windows):
        raw = wav.readframes(window_frames)
        if len(raw) != window_frames * width * channels:
            raise ValueError("truncated PCM capture")
        squares = [0] * channels
        for i, value in enumerate(pcm_values(raw, width)):
            ch = i % channels
            squares[ch] += value * value
            if value == -scale or value == scale - 1:
                fullscale[ch] += 1
        for ch in range(channels):
            levels[ch].append(db_rms(squares[ch], window_frames, scale))
    return levels, fullscale


def percentile(values, p):
    ordered = sorted(values)
    at = (len(ordered) - 1) * p
    low = int(at)
    return ordered[low] + (ordered[min(low + 1, len(ordered) - 1)] - ordered[low]) * (at - low)


def low_spans(levels, reference, threshold, min_windows, window_seconds, start_seconds):
    """Contiguous whole low-RMS windows; boundaries are quantized, not sample exact."""
    spans = []
    first = None
    for i, level in enumerate([*levels, math.inf]):
        if level <= reference - threshold:
            if first is None:
                first = i
        elif first is not None:
            if i - first >= min_windows:
                minimum = min(levels[first:i])
                spans.append({
                    "start_s": round(start_seconds + first * window_seconds, 6),
                    "end_s": round(start_seconds + i * window_seconds, 6),
                    "duration_ms": round((i - first) * window_seconds * 1000, 3),
                    "min_dbfs": round(minimum, 2),
                    "drop_db": round(reference - minimum, 2),
                })
            first = None
    return spans


def control_region(wav, start, count, window_frames, tone_start, tone_windows):
    end = start + count * window_frames
    if end > wav.getnframes():
        raise ValueError("tone-off region exceeds its capture")
    tone_end = tone_start + tone_windows * window_frames
    if start < tone_end and end > tone_start:
        raise ValueError("tone-off region must not overlap the analyzed tone")
    return measure(wav, start, count, window_frames)


def audit(baseline, sample_read, *, baseline_start=0.0, read_start=0.0,
          duration=None, window_ms=5.0, threshold_db=18.0, min_ms=10.0,
          baseline_off_start=None, read_off_start=None, off_duration=0.5):
    for value in (window_ms, threshold_db, min_ms):
        if not math.isfinite(value) or value <= 0:
            raise ValueError("window, threshold and minimum span must be positive and finite")
    for value in (baseline_start, read_start):
        if not math.isfinite(value) or value < 0:
            raise ValueError("capture starts must be nonnegative and finite")
    if duration is not None and (not math.isfinite(duration) or duration <= 0):
        raise ValueError("duration must be positive and finite")
    if min_ms < window_ms:
        raise ValueError("minimum span must be at least one analysis window")
    if (baseline_off_start is None) != (read_off_start is None):
        raise ValueError("provide both tone-off start offsets or neither")
    if not math.isfinite(off_duration) or off_duration <= 0:
        raise ValueError("tone-off duration must be positive and finite")
    controls = baseline_off_start is not None
    if controls and any(not math.isfinite(v) or v < 0 for v in (baseline_off_start, read_off_start)):
        raise ValueError("tone-off starts must be nonnegative and finite")
    with wave.open(str(baseline), "rb") as a, wave.open(str(sample_read), "rb") as b:
        shape = (a.getframerate(), a.getnchannels(), a.getsampwidth())
        if shape != (b.getframerate(), b.getnchannels(), b.getsampwidth()):
            raise ValueError("captures must have the same rate, channel count and PCM width")
        rate, channels, width = shape
        if channels < 1 or rate < 1 or width not in (1, 2, 3, 4):
            raise ValueError("unsupported PCM format")
        window_frames = round(rate * window_ms / 1000)
        if window_frames < 1:
            raise ValueError("window must contain at least one sample")
        window_seconds = window_frames / rate
        min_windows = max(1, math.ceil(min_ms / (1000 * window_seconds) - 1e-9))
        start_a, start_b = round(baseline_start * rate), round(read_start * rate)
        remain_a, remain_b = a.getnframes() - start_a, b.getnframes() - start_b
        if duration is None:
            if abs(remain_a - remain_b) >= window_frames:
                raise ValueError("captures need matched duration; trim both using --duration and starts")
            frames = min(remain_a, remain_b)
        else:
            frames = round(duration * rate)
            if frames > min(remain_a, remain_b):
                raise ValueError("requested duration exceeds a capture")
        windows = frames // window_frames
        if windows < max(20, min_windows) or windows * window_seconds < 0.25:
            raise ValueError("duration must contain at least 0.25 s and 20 complete windows")
        base_levels, base_clip = measure(a, start_a, windows, window_frames)
        read_levels, read_clip = measure(b, start_b, windows, window_frames)
        if controls:
            off_a, off_b = round(baseline_off_start * rate), round(read_off_start * rate)
            off_windows = round(off_duration * rate) // window_frames
            if off_windows < max(20, min_windows) or off_windows * window_seconds < .25:
                raise ValueError("tone-off duration must contain at least 0.25 s and 20 complete windows")
            off_levels_a, off_clip_a = control_region(a, off_a, off_windows, window_frames, start_a, windows)
            off_levels_b, off_clip_b = control_region(b, off_b, off_windows, window_frames, start_b, windows)

    details = []
    for ch, (base, measured) in enumerate(zip(base_levels, read_levels, strict=True)):
        reference = statistics.median(base)
        median_read = statistics.median(measured)
        spread = percentile(base, .9) - percentile(base, .1)
        baseline_spans = low_spans(base, reference, threshold_db, min_windows,
                                   window_seconds, start_a / rate)
        problems = []
        if reference < QUIET_DB:
            problems.append("baseline too quiet")
        if spread > BASELINE_SPREAD_DB:
            problems.append("baseline not sustained")
        if baseline_spans:
            problems.append("baseline has low-level spans")
        if base_clip[ch]:
            problems.append("baseline contains full-scale samples")
        if read_clip[ch]:
            problems.append("read contains full-scale samples")
        if abs(median_read - reference) > MATCH_DB:
            problems.append("capture median differs from baseline")
        spans = [] if problems else low_spans(measured, reference, threshold_db, min_windows,
                                              window_seconds, start_b / rate)
        sensitivity = "not-checked"
        control_report = {}
        if controls:
            # Use the loudest observed tone-off window of either capture, not
            # an optimistic average that hides intermittent noise.
            floor_a, floor_b = max(off_levels_a[ch]), max(off_levels_b[ch])
            separation = reference - max(floor_a, floor_b)
            clipped_control = off_clip_a[ch] or off_clip_b[ch]
            if clipped_control or separation < threshold_db:
                sensitivity = "insufficient"
            elif separation < threshold_db + CONTROL_MARGIN_DB:
                sensitivity = "limited-margin"
            else:
                sensitivity = "adequate"
            control_report = {
                "baseline_off_max_dbfs": round(floor_a, 2),
                "read_off_max_dbfs": round(floor_b, 2),
                "off_separation_db": round(separation, 2),
                "baseline_off_fullscale_samples": off_clip_a[ch],
                "read_off_fullscale_samples": off_clip_b[ch],
            }
        # An observed low span remains evidence even if a high tone-off floor
        # limits sensitivity to other gaps. Only a negative is inconclusive.
        state = "inconclusive" if problems or (not spans and sensitivity == "insufficient") else (
            "candidates" if spans else "no-candidates")
        details.append({
            "channel": ch + 1,
            "state": state,
            "sensitivity": sensitivity,
            **control_report,
            "problems": problems,
            "baseline_median_dbfs": round(reference, 2),
            "baseline_p10_p90_spread_db": round(spread, 2),
            "read_median_dbfs": round(median_read, 2),
            "baseline_fullscale_samples": base_clip[ch],
            "read_fullscale_samples": read_clip[ch],
            "baseline_spans": baseline_spans,
            "spans": spans,
        })
    states = {c["state"] for c in details}
    status = "inconclusive" if "inconclusive" in states else "candidates" if "candidates" in states else "no-candidates"
    return {
        "status": status,
        "note": "Low-level candidates only: this comparison does not establish their cause or prove glitch-free audio.",
        "sample_rate_hz": rate,
        "bits_per_sample": width * 8,
        "baseline_start_s": start_a / rate,
        "read_start_s": start_b / rate,
        "analyzed_seconds": windows * window_seconds,
        "window_ms": window_seconds * 1000,
        "threshold_db": threshold_db,
        "minimum_span_ms": min_windows * window_seconds * 1000,
        "channels": details,
        "tone_off_control": ({
            "baseline_start_s": off_a / rate, "read_start_s": off_b / rate,
            "analyzed_seconds": off_windows * window_seconds,
            "recommended_margin_db": CONTROL_MARGIN_DB,
        } if controls else None),
    }


def summary(report):
    lines = [
        (f'{report["status"]}: {report["analyzed_seconds"]:.3f}s, '
         f'{report["window_ms"]:.3f}ms windows, threshold {report["threshold_db"]:.1f} dB below baseline'),
    ]
    for ch in report["channels"]:
        lines.append(f'Channel {ch["channel"]}: {ch["state"]}; '
                     f'baseline {ch["baseline_median_dbfs"]:.1f} dBFS; read {ch["read_median_dbfs"]:.1f} dBFS')
        if ch["sensitivity"] == "not-checked":
            lines.append("  tone-off sensitivity not checked; noise may mask a gap")
        else:
            lines.append(f'  tone-off sensitivity: {ch["sensitivity"]}; '
                         f'{ch["off_separation_db"]:.1f} dB below baseline at loudest control window')
        for problem in ch["problems"]:
            lines.append(f"  {problem}")
        for span in ch["spans"]:
            lines.append(f'  candidate {span["start_s"]:.3f}–{span["end_s"]:.3f}s '
                         f'({span["duration_ms"]:.1f}ms), {span["drop_db"]:.1f} dB below baseline')
        for span in ch["baseline_spans"]:
            lines.append(f'  baseline low-level span {span["start_s"]:.3f}–{span["end_s"]:.3f}s')
    lines.append(report["note"])
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline", type=Path)
    p.add_argument("sample_read", type=Path)
    p.add_argument("--baseline-start", type=float, default=0.0, help="baseline offset in seconds")
    p.add_argument("--read-start", type=float, default=0.0, help="sample-read offset in seconds")
    p.add_argument("--duration", type=float, help="equal region length in seconds")
    p.add_argument("--window-ms", type=float, default=5.0)
    p.add_argument("--threshold-db", type=float, default=18.0)
    p.add_argument("--min-ms", type=float, default=10.0)
    p.add_argument("--baseline-off-start", type=float, help="baseline tone-off offset, seconds")
    p.add_argument("--read-off-start", type=float, help="sample-read tone-off offset, seconds")
    p.add_argument("--off-duration", type=float, default=0.5, help="equal tone-off duration, seconds")
    p.add_argument("--summary", action="store_true", help="human-readable instead of JSON")
    args = p.parse_args(argv)
    try:
        report = audit(args.baseline, args.sample_read, baseline_start=args.baseline_start,
                       read_start=args.read_start, duration=args.duration, window_ms=args.window_ms,
                       threshold_db=args.threshold_db, min_ms=args.min_ms,
                       baseline_off_start=args.baseline_off_start, read_off_start=args.read_off_start,
                       off_duration=args.off_duration)
    except (ValueError, wave.Error, OSError, EOFError) as error:
        print(f"Cannot compare captures: {error}", file=sys.stderr)
        return 2
    print(summary(report) if args.summary else json.dumps(report, indent=2, allow_nan=False))
    return {"no-candidates": 0, "candidates": 1, "inconclusive": 2}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
