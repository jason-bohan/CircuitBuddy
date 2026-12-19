"""Check the second screen end to end without an iPhone.

1. A scenario writes the exact SysEx stream the FM-1 would send (docs/SECOND_SCREEN.md).
2. The real decoder (ios/CircuitBuddyDisplay/LogicalState.c, via tests/firmware/logical_state_dump.c)
   turns it into state.
3. The views are drawn from that decoded state alone.

    python tools/second_screen_preview.py            # writes design/second-screen/preview-*.png
    python tools/second_screen_preview.py --stream   # only writes the .syx scenario files

Needs a C compiler: `cc` on PATH, or WSL (`wsl.exe`) on Windows.
"""
import json
import math
import shutil
import subprocess
import sys
import tarfile
import io
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "design/second-screen"
sys.path.insert(0, str(OUT))
import render_second_screen as R  # noqa: E402  (Screen, palette, fonts)

MAX = 16383
HEAD = [0xF0, 0x7D, 0x46, 0x53]


def u14(v):
    return [v & 127, (v >> 7) & 127]


def msg(cmd, payload):
    m = HEAD + [cmd] + list(payload) + [0xF7]
    assert len(m) <= 58 and all(0 <= b < 128 for b in payload), (cmd, len(m))
    return m


# ---------------------------------------------------------------- the FM-1 side: what it would send

def sample_editor_stream():
    s = msg(0x10, [1, 3])                                  # HELLO v1
    s += msg(0x11, [8, 3, 1] + u14(7))                     # PAGE: drum editor, track 3, kit, rev 7
    title = b"10_LO-FI TOM MID.WAV"
    s += msg(0x12, [0] + list(title))
    s += msg(0x13, [1, 38] + u14(71) + [2, 70] + u14(260))  # KNOBS: Loop in 71 ms / Loop out 260 ms
    s += msg(0x20, u14(0) + u14(int(MAX * .86)) + u14(int(MAX * .15)) + u14(int(MAX * .55)) + [1] + u14(474))
    peaks = []
    for i in range(100):
        a = R.tom(i / 99)
        peaks += [max(0, int(64 - a * 63)), min(127, int(64 + a * 63))]
    for first in range(0, 100, 20):
        s += msg(0x21, [first] + peaks[2 * first:2 * first + 40])
    s += msg(0x22, u14(int(MAX * .31)))                    # CURSOR while a key is held
    s += msg(0x14, [1, 0, 3, 40] + u14(1000) + [0])        # TRANSPORT
    return bytes(s)


def phrase_stream():
    s = msg(0x10, [1, 3]) + msg(0x11, [10, 4, 4] + u14(9))
    s += msg(0x12, [0] + list(b"BASS POLY"))
    s += msg(0x13, [3, 62] + u14(62) + [4, 38] + u14(38))
    for bar in range(3):
        notes = []
        for st, ln, p in ((0, 18, 40), (24, 12, 43), (48, 18, 40), (72, 12, 47), (0, 72, 52 - 4 * (bar % 2))):
            notes += u14(bar * 96 + st) + u14(ln) + [p, 100, 1]
        for i in range(0, len(notes), 35):                 # 5 notes per message max here
            s += msg(0x30, [4, 8, bar] + notes[i:i + 35])
    s += msg(0x14, [1 | 1 << 1, 3, 6, 40] + u14(1000) + [0])  # playing, overdub, bar 3
    return bytes(s)


def song_stream():
    s = msg(0x10, [1, 3]) + msg(0x11, [11, 1, 1] + u14(3)) + msg(0x12, [0] + list(b"BUDDY GRID"))
    rack = [(1, 2, 1), (2, 4, 1), (3, 1, 1), (4, 8, 2), (3, 1, 3), (2, 4, 1), (1, 2, 1), (0, 0, 0)]
    s += msg(0x31, [b for t in rack for b in t])
    s += msg(0x14, [1, 3, 6, 40] + u14(1000) + [0])
    return bytes(s)


def kit_stream():
    s = msg(0x10, [1, 3]) + msg(0x11, [11, 1, 1] + u14(4)) + msg(0x12, [0] + list(b"BUDDY BACKBEAT"))
    s += msg(0x32, [0b0000001, 0, 2] + list(range(8)))
    s += msg(0x13, [5, 0] + u14(0) + [6, 127] + u14(474))
    return bytes(s)


SCENARIOS = {"sample-editor": sample_editor_stream, "phrase": phrase_stream, "song": song_stream, "kit": kit_stream}


# ---------------------------------------------------------------- the phone side: decode with the real C

def decoder():
    src = ["ios/CircuitBuddyDisplay/LogicalState.c", "tests/firmware/logical_state_dump.c"]
    if shutil.which("cc"):
        exe = ROOT / "build/logical_state_dump"
        exe.parent.mkdir(exist_ok=True)
        subprocess.run(["cc", "-std=c11", "-O1", "-Wall", "-Werror", "-Iios/CircuitBuddyDisplay", *src, "-o", str(exe)],
                       cwd=ROOT, check=True)
        return lambda data: subprocess.run([str(exe)], input=data, capture_output=True, check=True).stdout
    if shutil.which("wsl.exe"):
        def run(data):
            pack = io.BytesIO()
            with tarfile.open(fileobj=pack, mode="w") as tar:
                for f in src + ["ios/CircuitBuddyDisplay/LogicalState.h"]:
                    tar.add(ROOT / f, arcname=f)
                info = tarfile.TarInfo("stream.syx"); info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            cmd = ("rm -rf /tmp/cbss && mkdir /tmp/cbss && cd /tmp/cbss && tar xf - && "
                   "cc -std=c11 -O1 -Wall -Werror -Iios/CircuitBuddyDisplay " + " ".join(src) + " -o d && ./d < stream.syx")
            out = subprocess.run(["wsl.exe", "-e", "bash", "-c", cmd], input=pack.getvalue(), capture_output=True)
            if out.returncode:
                raise RuntimeError(out.stderr.decode(errors="replace"))
            return out.stdout
        return run
    raise SystemExit("No C compiler: install one, or WSL on Windows.")


# ---------------------------------------------------------------- views, from decoded state only

KNOB_LABELS = {1: "Loop in", 2: "Loop out", 3: "Cutoff", 4: "Resonance", 5: "Start", 6: "Length", 7: "In", 8: "Out", 9: "Scan"}
MS_LABELS = (1, 2, 7, 8)  # Start/Length on the drum page are Rhythm values 0-127, not ms


def strip(sc, st, colour, hint):
    k1, k2 = st["k1"], st["k2"]
    sc.strip((f"K1  {KNOB_LABELS.get(k1[0], '')}", f"{k1[2]}" + (" ms" if k1[0] in MS_LABELS else ""), k1[1]),
             (f"K2  {KNOB_LABELS.get(k2[0], '')}", f"{k2[2]}" + (" ms" if k2[0] in MS_LABELS else ""), k2[1]),
             colour, (hint, R.GRAY))


def view_sample_editor(st):
    if st["trim"] == [0, 0]:  # drum page outside the editor: no markers, the whole file
        st = dict(st, trim=[0, MAX], loop=[0, MAX], active_pair=0)
    sc = R.Screen()
    loop = st["active_pair"] == 1
    sc.header("SAMPLE", "LOOP" if loop else "TRIM", R.MINT,
              [(f"PAD {st['track']}", R.WHITE)] + ([(f"{st['duration_ms']} ms", R.GRAY)] if st["duration_ms"] else []) + [(st["title"], R.WHITE)])
    x0, y0, w, h = 56, 72, R.W - 112, 196
    sc.rect(x0, y0, w, h, R.PANEL, 8)
    start, end = st.get("view", [0, MAX])
    X = lambda m: x0 + max(0, min(1, (m - start) / (end - start))) * w
    ti, to = st["trim"]; li, lo = st["loop"]
    if loop:
        sc.rect(X(li), y0 + 10, X(lo) - X(li), h - 20, (32, 27, 52))
    mid = y0 + h / 2
    peaks = st["peaks"]
    for i, (lo_p, hi_p) in enumerate(peaks):
        x = x0 + i / 100 * w
        inside = ti <= start + i / 100 * (end - start) <= to
        sc.rect(x, mid - (hi_p - 64) / 63 * (h / 2 - 16), w / 100 + .6,
                (hi_p - lo_p) / 63 * (h / 2 - 16) + 1, R.WAVE if inside else R.DIM)
    tc = R.mix(R.PANEL, R.TRIM, .5) if loop else R.TRIM
    for m, sgn in ((ti, 1), (to, -1)):
        sc.rect(X(m) - (1 if sgn < 0 else 0), y0 + 6, 2, h - 40, tc)
        sc.rect(X(m) if sgn > 0 else X(m) - 12, y0 + 6, 13, 4, tc)
    lc = R.LOOP if loop else R.mix(R.PANEL, R.LOOP, .5)
    for m, sgn, ms in ((li, 1, st["k1"][2]), (lo, -1, st["k2"][2])):
        sc.rect(X(m) - (2 if sgn < 0 else 0), y0 + 70, 3, h - 82, lc)
        sc.poly([(X(m), y0 + h - 30), (X(m) + 12 * sgn, y0 + h - 18), (X(m), y0 + h - 18)], lc)
        if loop:
            f = R.face("SemiBold", 13); label = f"{ms} ms"
            lx = X(m) + 8 if sgn > 0 else X(m) - 8 - sc.tw(f, label)
            sc.rect(lx - 5, y0 + 74, sc.tw(f, label) + 10, 20, (40, 32, 62), 4)
            sc.text(lx, y0 + 77, label, f, R.WHITE)
    sc.rect(X(li), y0 + h - 18, X(lo) - X(li), 2, lc)
    if st["cursor"] != 0x3FFF and start <= st["cursor"] <= end:
        sc.rect(X(st["cursor"]), y0 + 8, 2, h - 16, R.WHITE)
    if (start, end) != (0, MAX):
        sc.text(x0 + 8, y0 + 8, "ZOOM", R.face("Bold", 12), R.GRAY)
        sc.rect(x0, y0 + h - 4, w, 2, R.RULE)
        sc.rect(x0 + w * start / MAX, y0 + h - 4, max(2, w * (end - start) / MAX), 2, R.WHITE)
    if st["fine"]:
        sc.rect(R.W - 120, y0 + 10, 52, 20, R.WHITE, 4); sc.text(R.W - 94, y0 + 20, "FINE", R.face("Bold", 12), R.INK, "mm")
    strip(sc, st, R.LOOP if loop else R.TRIM, "Hold a key: plays In, then loops" if loop else "Hold a key: plays In to Out")
    return sc


def view_phrase(st):
    sc = R.Screen()
    rec = ["", "REC  OVERDUB", "REC  REPLACE"][min(st["record_mode"], 2)]
    sc.header(f"TRACK {st['phrase_track']}", st["title"], R.SKY,
              [(rec, R.REC), (f"BAR {st['bar']} / {st['phrase_bars']}", R.WHITE), (f"{st['bpm_x10'] / 10:g} BPM", R.GRAY)])
    notes = st["notes"]
    pitches = [n[2] for n in notes] or [60]
    low, high = min(pitches) - 2, max(pitches) + 2
    x0, y0, w, h = 96, 56, R.W - 152, 220
    rows = high - low + 1; rh = h / rows; bars = st["phrase_bars"]; bw = w / bars
    for r in range(rows):
        n = high - r; black = n % 12 in (1, 3, 6, 8, 10)
        sc.rect(x0, y0 + r * rh, w, rh, (14, 22, 29) if black else R.PANEL)
        sc.rect(56, y0 + r * rh + .5, 36, rh - 1, (30, 36, 42) if black else (200, 206, 212))
    for b in range(bars + 1):
        sc.rect(x0 + b * bw, y0, 1.5, h, R.RULE)
        if b < bars:
            sc.text(x0 + b * bw + 5, y0 - 13, str(b + 1), R.face("SemiBold", 11), R.WHITE if b + 1 == st["bar"] else R.GRAY)
    for start, length, pitch, vel, flags in notes:
        x = x0 + start / 96 * bw; y = y0 + (high - pitch) * rh
        done = start // 96 + 1 < st["bar"]
        sc.rect(x + 1, y + 1, length / 96 * bw - 2, rh - 2, R.SKY if done else R.mix(R.PANEL, R.SKY, .85), 2)
        if flags & 1:
            sc.rect(x + 1, y + 1, 3, rh - 2, R.WHITE, 1)
    px = x0 + ((st["bar"] - 1) + st["step"] / 16 + st["tick"] / 96 / 16) * bw
    sc.rect(px, y0 - 4, 2, h + 8, R.WHITE)
    strip(sc, st, R.SKY, "Hold a note for its gate and pitch")
    return sc


ENGINES = {1: ("Drum kit", "kit", R.MINT), 2: ("WTS", "wts", R.SKY), 3: ("Resample", "res", R.REC), 4: ("Bass", "bass", R.SKY)}


def view_song(st):
    sc = R.Screen()
    sc.header("SONG", st["title"], R.WHITE, [("PLAYING" if st["playing"] else "STOPPED", R.MINT if st["playing"] else R.GRAY),
                                             (f"BAR {st['bar']}", R.WHITE), (f"{st['bpm_x10'] / 10:g} BPM", R.GRAY)])
    x0, y0, w, rh = 236, 54, R.W - 292, 31
    bw = w / 8
    for i, (engine, bars, state) in enumerate(st["rack"]):
        y = y0 + 14 + i * rh
        name, icon, col = ENGINES.get(engine, ("Empty", None, R.DIM))
        sel, muted = state == 2, state == 3
        if sel:
            sc.frame(48, y - 2, R.W - 96, rh - 2, R.mix(R.INK, col, .7), 6)
        dot = R.WHITE if sel else (R.mix(R.INK, col, .6) if state == 1 else (28, 30, 34))
        sc.rect(58, y + 6, 16, 16, dot, 4)
        sc.text(66, y + 14, str(i + 1), R.face("Bold", 11), R.INK if state in (1, 2) else R.GRAY, "mm")
        if icon:
            R.ICON[icon](sc, 84, y + 9, R.DIM if muted else col)
        sc.text(112, y + 6, name, R.face("SemiBold", 13), R.GRAY if muted or not icon else R.WHITE)
        for b in range(8 if bars else 0):
            first = b < bars
            sc.rect(x0 + b * bw + 1.5, y + 2, bw - 3, rh - 8, R.mix(R.INK, R.DIM if muted else col, .55 if first else .22), 4)
    sc.rect(x0 + (st["bar"] - 1 + st["step"] / 16) * bw, y0 + 10, 2, 8 * rh + 4, R.WHITE)
    return sc


def view_kit(st):
    sc = R.Screen()
    sc.header("RHYTHM", "KIT", R.MINT, [(f"TRACK {st['track']}", R.WHITE), (st["title"], R.GRAY)])
    pw, ph, gap = 176, 118, 12
    for i in range(8):
        x, y = 56 + (i % 4) * (pw + gap), 56 + (i // 4) * (ph + gap)
        c = R.KIT[i]; held = st["kit_held"] >> i & 1; sel = st["kit_selected"] == i
        sc.rect(x, y, pw, ph, R.mix(R.INK, c, .85 if held else .16), 10)
        sc.frame(x, y, pw, ph, R.WHITE if sel else R.mix(R.INK, c, .75), 10, 3 if sel else 1.5)
        sc.text(x + 12, y + 10, str(i + 1), R.face("Bold", 22), R.INK if held else c)
    strip(sc, st, R.MINT, "Tap a pad to hear it  ·  SEL edits")
    return sc


VIEWS = {"sample-editor": view_sample_editor, "phrase": view_phrase, "song": view_song, "kit": view_kit}

if __name__ == "__main__":
    if "--syx" in sys.argv:  # draw from a captured stream: --syx FILE VIEW OUT.png
        i = sys.argv.index("--syx")
        data = Path(sys.argv[i + 1]).read_bytes()
        state = json.loads(decoder()(data))
        VIEWS[sys.argv[i + 2]](state).done("../" + Path(sys.argv[i + 3]).stem)
        print(f"{len(data)} bytes, {state['applied']} messages applied, page {state['page']}, title {state['title']!r}")
        raise SystemExit
    streams = {name: fn() for name, fn in SCENARIOS.items()}
    for name, data in streams.items():
        (OUT / f"scenario-{name}.syx").write_bytes(data)
    if "--stream" in sys.argv:
        raise SystemExit
    decode = decoder()
    for name, data in streams.items():
        state = json.loads(decode(data))
        assert state["logical"], name
        VIEWS[name](state).done(f"../preview-{name}")
        print(f"{name}: {len(data)} bytes, {state['applied']} messages applied")
