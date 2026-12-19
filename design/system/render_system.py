"""CircuitBuddy panel system: every main FM-1 screen at native 240 x 240.

One grid for every page, so the hands learn it once:

    y   0-17   header band   domain colour, "SECTION · PAGE" left, position right
    y  21-45   title         the thing you are playing or editing (23 px)
    y  50-151  stage         the hero graphic for this page
    y 156-199  knob strip    K1 left, K2 right: glyph, label, value; same place on every page
    y 206-236  keycaps       at most three buttons, each a keycap + verb

Shapes are rectangles, 1-px lines and small precomputed glyphs (knob rings, engine
icons), so the firmware can draw them with lcd_fill/cv_rect and a few bitmaps.
Fonts are the firmware's Barlow set (gen_font.py "barlow").

    python design/system/render_system.py
    python3 design/system/render_system.py --capture-formant   # also re-shoot Formant (host build)
"""
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "screens"
FONTS = ROOT / "platform/fm1-base/assets/fonts"


def face(name, px):
    return ImageFont.truetype(str(FONTS / f"BarlowSemiCondensed-{name}.ttf"), px)


T, XS, S, B, M, L = face("SemiBold", 10), face("SemiBold", 12), face("Medium", 15), face("Bold", 15), face("SemiBold", 23), face("Bold", 31)

# ---- palette: one hue per domain, one role per marker
INK, PANEL, RULE, GRID = (0, 0, 0), (10, 17, 23), (39, 54, 61), (24, 36, 43)
WHITE, GRAY, DIM = (240, 244, 246), (128, 140, 148), (70, 88, 98)
SKY = (135, 213, 251)      # FM-1 sound engines (WTS, Bass)
MINT = (134, 227, 193)     # Rhythm side (kit, samples, files)
LILAC = (212, 183, 250)    # inserts / FX
TRIM, LOOP, WAVE = (134, 200, 249), (196, 161, 244), (134, 220, 211)
REC, AMBER = (255, 92, 92), (240, 200, 120)
KIT = [(32, 200, 160), (224, 72, 104), (64, 112, 232), (164, 92, 224),
       (104, 216, 132), (224, 108, 182), (60, 182, 232), (180, 160, 220)]


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Panel:
    def __init__(self):
        self.im = Image.new("RGB", (240, 240), INK)
        self.d = ImageDraw.Draw(self.im)

    def rect(self, x, y, w, h, c):
        if w > 0 and h > 0:
            self.d.rectangle((x, y, x + w - 1, y + h - 1), fill=c)

    def frame(self, x, y, w, h, c):
        self.rect(x, y, w, 1, c); self.rect(x, y + h - 1, w, 1, c)
        self.rect(x, y, 1, h, c); self.rect(x + w - 1, y, 1, h, c)

    def tw(self, f, s):
        return self.d.textlength(s, font=f)

    def text(self, x, y, s, f, c, w=None, align=0):
        if w is not None:
            while s and self.tw(f, s) > w:
                s = s[:-1]
            if align == 2:
                x += w - self.tw(f, s)
            elif align == 1:
                x += (w - self.tw(f, s)) / 2
        self.d.text((x, y), s, font=f, fill=c, anchor="lt")

    # ---- zones
    def header(self, section, page, domain, right=""):
        self.rect(0, 0, 240, 18, mix(INK, domain, 0.22))
        self.rect(0, 17, 240, 1, mix(INK, domain, 0.55))
        self.text(8, 3, section, XS, domain)
        if page:
            self.text(8 + self.tw(XS, section) + 6, 3, "·  " + page, XS, WHITE)
        if right:
            self.text(124, 3, right, XS, WHITE, 108, 2)

    def title(self, s, sub=None, c=WHITE):
        f = M if self.tw(M, s) <= (224 - (self.tw(XS, sub) + 8 if sub else 0)) else B
        self.text(8, 22 if f is M else 26, s, f, c, 224)
        if sub:
            self.text(124, 30, sub, XS, GRAY, 108, 2)

    def stage(self, h=102):
        self.rect(8, 50, 224, h, PANEL)
        return 8, 50, 224, h

    def knob(self, x, y, value, c, size=15):
        """16 x 16 glyph: dim ring, lit arc to the value, pointer dot. 270-degree travel."""
        cx, cy, r = x + size // 2, y + size // 2, size // 2
        self.d.ellipse((x, y, x + size - 1, y + size - 1), outline=RULE, width=2)
        a0, a1 = 135, 135 + 270 * value / 127
        self.d.arc((x, y, x + size - 1, y + size - 1), a0, a1, fill=c, width=2)
        ang = math.radians(a1)
        self.d.ellipse((cx + (r - 4) * math.cos(ang) - 1, cy + (r - 4) * math.sin(ang) - 1,
                        cx + (r - 4) * math.cos(ang) + 1, cy + (r - 4) * math.sin(ang) + 1), fill=WHITE)

    def knobs(self, k1, k2, c):
        """k = (label, value text, 0..127 or None). Same two columns on every page."""
        for i, k in enumerate((k1, k2)):
            if not k:
                continue
            label, value, pos = k
            x = 8 if i == 0 else 124
            if pos is not None:
                self.knob(x, 160, pos, c)
            lx = x + (20 if pos is not None else 0)
            self.text(lx, 158, ("K1 " if i == 0 else "K2 ") + label, XS, c, 108 - (lx - x))
            self.text(lx, 172, value, B if self.tw(M, value) > 104 - (lx - x) else M, WHITE, 108 - (lx - x))

    def keycaps(self, caps, y=214):
        x = 8
        for key, verb, *hot in caps:
            w = int(self.tw(T, key)) + 8
            col = hot[0] if hot else GRAY
            self.rect(x, y, w, 15, mix(INK, col, 0.25))
            self.frame(x, y, w, 15, mix(INK, col, 0.7))
            self.text(x + 4, y + 2, key, T, WHITE)
            x += w + 4
            self.text(x, y + 1, verb, XS, GRAY if not hot else hot[0])
            x += int(self.tw(XS, verb)) + 10

    def toast(self, s, c=WHITE, y=128):
        w = int(self.tw(XS, s)) + 14
        x = 120 - w // 2
        self.rect(x, y, w, 18, (20, 30, 36)); self.frame(x, y, w, 18, c)
        self.text(x + 7, y + 3, s, XS, c)


# ---------------------------------------------------------------- waveforms

def tom_peak(f):
    t = f / 0.95
    a = 0.012 if t < 0 else math.exp(-5.4 * t) * (0.78 + 0.22 * math.cos(f * 170)) + 0.012
    return min(a, 1.0)


def draw_wave(p, x0, y0, w, h, amp, lo=0.0, hi=1.0, sel=None, lit=WAVE, dim=DIM, cols=None):
    mid = y0 + h // 2
    p.rect(x0, mid, w, 1, mix(PANEL, dim, 0.6))
    for x in range(w):
        f = lo + (hi - lo) * x / (w - 1)
        a = amp(f)
        half = max(1, int(a * (h // 2 - 4)))
        inside = sel is None or sel[0] <= f <= sel[1]
        c = (cols(f) if cols else lit) if inside else dim
        p.rect(x0 + x, mid - half, 1, 2 * half, c)


def mark_x(x0, w, f, lo=0.0, hi=1.0):
    return x0 + int((f - lo) / (hi - lo) * (w - 1))


def trim_brackets(p, x0, y0, w, h, a, b, c, weight=2):
    for x, s in ((a, 1), (b, -1)):
        p.rect(x - (weight - 1 if s < 0 else 0), y0 + 3, weight, h - 12, c)
        p.rect(x if s > 0 else x - 6, y0 + 3, 7, 3, c)


def loop_flags(p, x0, y0, w, h, a, b, c, weight=2):
    for x, s in ((a, 1), (b, -1)):
        p.rect(x - (weight - 1 if s < 0 else 0), y0 + 58, weight, h - 64, c)
        for i in range(6):
            p.rect(x + s * i, y0 + h - 12 + i, 1, 6 - i, c)
    p.rect(a, y0 + h - 7, b - a + 1, 1, c)


# ---------------------------------------------------------------- screens

def kit(readout=None, band=None):
    """readout = (param, target, value): SysEx 108 kind 2, the Rhythm Start/cutoff readout over the
    selected-sound row for 1.5 s (mint on the base sound, lilac on a lock). band = (tag, text): kind 0/1."""
    p = Panel()
    p.header("RHYTHM", "KIT", MINT, "TRACK 1  ·  REPLACE")
    p.title("Buddy Backbeat")
    names = ["KICK", "SNARE", "TOM MID", "HAT CL", "HAT OP", "CLAP", "RIM", "CRASH"]
    sel, held = 2, {0}
    for i in range(8):
        x, y = 8 + (i % 4) * 57, 50 + (i // 4) * 50
        c = KIT[i]
        lit = i in held
        p.rect(x, y, 53, 46, c if lit else mix(INK, c, 0.18))
        p.frame(x, y, 53, 46, WHITE if i == sel else mix(INK, c, 0.8))
        if i == sel:
            p.frame(x + 1, y + 1, 51, 44, WHITE)
        p.text(x + 5, y + 4, str(i + 1), B, INK if lit else c)
        p.text(x + 5, y + 27, names[i], T, INK if lit else mix(c, WHITE, 0.3), 45)
        # tiny waveform glyph at the pad's top-right: identifies the sound by shape
        decay = [0.18, 0.35, 0.22, 0.9, 0.12, 0.45, 0.8, 0.06][i]
        for k in range(16):
            a = int(7 * math.exp(-k * decay) * (0.7 + 0.3 * math.cos(k * 2.3)))
            if a < 1:
                break
            p.rect(x + 33 + k, y + 13 - a, 1, 2 * a, INK if lit else mix(INK, c, 0.85))
    p.rect(8, 152, 224, 1, RULE)
    if readout:
        param, target, value = readout
        c = LILAC if target.startswith("LOCK") else MINT
        p.knob(8, 160, value, c, size=21)
        p.text(38, 157, param, XS, c)
        p.text(38 + p.tw(XS, param) + 8, 157, target, XS, WHITE, 186 - p.tw(XS, param))
        p.text(38, 173, str(value), M, WHITE)
    else:
        p.text(8, 158, "10_LO-FI TOM MID", B, WHITE, 150)
        p.text(160, 160, "474 ms", XS, GRAY, 72, 2)
        draw_wave(p, 8, 176, 224, 26, tom_peak, lit=KIT[2], dim=KIT[2])
    if band:
        cue_band(p, *band)
    else:
        p.keycaps([("SEL", "Edit sound"), ("REC", "Arm", REC), ("EDIT", "Swap")])
    return p.im


def cue_band(p, tag, text):
    """firmware/app.c cb_band_frame: over the key-hint row, amber CUE while a section cue waits,
    mint LIVE for 1.5 s once it lands. A tinted rule on top, the tag as a keycap, the text in colour."""
    c = MINT if tag == "LIVE" else AMBER
    p.rect(0, 206, 240, 1, mix(INK, c, 0.4))
    w = int(p.tw(T, tag)) + 8
    p.rect(8, 214, w, 15, mix(INK, c, 0.25)); p.frame(8, 214, w, 15, mix(INK, c, 0.7))
    p.text(12, 216, tag, T, WHITE)
    p.text(w + 20, 215, text, XS, c, 224 - w - 12)


def editor(loop=False, dest=None, fine=False):
    p = Panel()
    p.header("SAMPLE", "LOOP" if loop else "TRIM", MINT, "PAD 3  ·  474 ms")
    p.title("10_LO-FI TOM MID")
    x0, y0, w, h = p.stage()
    ti, to, li, lo = 0.0, 0.86, 0.15, 0.55
    if loop:
        p.rect(mark_x(x0, w, li), y0 + 6, mark_x(x0, w, lo) - mark_x(x0, w, li) + 1, h - 12, (34, 28, 54))
    for g in range(1, 8):  # 8 divisions of the file, faint
        p.rect(x0 + g * 28, y0 + 6, 1, h - 12, GRID)
    draw_wave(p, x0, y0, w, h, tom_peak, sel=(ti, to))
    trim_brackets(p, x0, y0, w, h, mark_x(x0, w, ti), mark_x(x0, w, to),
                  TRIM if not loop else mix(PANEL, TRIM, 0.45), 2 if not loop else 1)
    loop_flags(p, x0, y0, w, h, mark_x(x0, w, li), mark_x(x0, w, lo),
               LOOP if loop else mix(PANEL, LOOP, 0.45), 2 if loop else 1)
    p.rect(mark_x(x0, w, 0.31), y0 + 6, 1, h - 12, WHITE)  # playhead while a key is held
    if fine:
        p.rect(186, 54, 42, 14, WHITE); p.text(186, 55, "FINE", XS, INK, 42, 1)
    if dest:
        d = dest - 1
        p.rect(8, 156, 224, 1, RULE)
        p.text(8, 160, "Save " + ("loop" if loop else "trim") + " to", XS, LOOP if loop else TRIM)
        for i in range(8):
            x, y = 130 + (i % 4) * 26, 159 + (i // 4) * 14
            p.rect(x, y, 23, 12, KIT[i] if i == d else mix(INK, KIT[i], 0.2))
            p.frame(x, y, 23, 12, WHITE if i == d else mix(INK, KIT[i], 0.7))
        p.text(8, 174, f"Pad {dest}", M, WHITE)
        p.text(8, 199, "Replaces SNARE 02  ·  original stays on SD", T, AMBER if dest == 3 else GRAY)
        p.keycaps([("SELECT", "Pad"), ("SEL", "Write", MINT), ("SEQ", "Cancel")], y=216)
        return p.im
    if loop:
        p.knobs(("Loop in", "71 ms", 38), ("Loop out", "260 ms", 70), LOOP)
    else:
        p.knobs(("In", "0 ms", 0), ("Out", "407 ms", 109), TRIM)
    p.keycaps([("SEL", "Trim" if loop else "Loop"), ("PLAY", "Fine"), ("SAVE", "To pad", MINT)])
    return p.im


def wts():
    p = Panel()
    p.header("ENGINE", "WTS", SKY, "SLOT 2  ·  POLY 4")
    p.title("Jacquard", "SHAPES 3/8")
    x0, y0, w, h = p.stage()
    scan = 48

    def shape(k, j):
        t = j / 127
        a = math.sin(2 * math.pi * t)
        b = (2 * t - 1) if k > 3 else math.sin(4 * math.pi * t) * 0.6
        m = k / 7
        return a * (1 - m) + b * m

    pos = scan * 7 / 127
    for k in range(7, -1, -1):
        depth = int(k * 5)
        c = SKY if abs(k - pos) < 0.5 else mix(PANEL, SKY, 0.18 + 0.05 * (7 - k))
        prev = None
        for x in range(170):
            j = x * 127 // 169
            y = y0 + 62 - depth - x * 8 // 169 - int(shape(k, j) * 16)
            xx = x0 + 10 + depth + x
            if prev is not None:
                top, bot = min(prev, y), max(prev, y)
                p.rect(xx, top, 1 if c != SKY else 2, bot - top + (3 if c == SKY else 1), c)
            prev = y
    # scan rail
    p.rect(x0 + 10, y0 + h - 10, 204, 2, RULE)
    p.rect(x0 + 10, y0 + h - 10, int(204 * scan / 127), 2, SKY)
    p.rect(x0 + 10 + int(204 * scan / 127) - 2, y0 + h - 14, 5, 10, WHITE)
    p.knobs(("Shape", "3", 50), ("Scan", "48", scan), SKY)
    p.keycaps([("SEL", "Engine"), ("FX", "Chorus I"), ("EDIT", "Files")])
    return p.im


def bass():
    p = Panel()
    p.header("ENGINE", "BASS", SKY, "SLOT 4")
    p.title("Bass")
    # mode chips in the title row: the state you must choose deliberately
    for i, (name, on) in enumerate((("MONO", False), ("POLY 4", True))):
        x = 132 + i * 50
        p.rect(x, 26, 46, 17, SKY if on else mix(INK, SKY, 0.15))
        p.text(x, 28, name, XS, INK if on else GRAY, 46, 1)
    x0, y0, w, h = p.stage(70)
    cutoff, res = 62, 38
    knee = x0 + 14 + cutoff * 182 // 127
    prev = None
    for x in range(x0, x0 + w):
        if (x - x0) % 28 == 0:
            p.rect(x, y0 + 6, 1, h - 12, GRID)
        d = x - knee
        y = y0 + 20 if d < 0 else min(y0 + h - 8, y0 + 20 + d)
        if abs(d) < 14:
            y -= res * (14 - abs(d)) // 100
        p.rect(x, y0 + h - 6, 1, 0, SKY)
        if prev is not None:
            p.rect(x, min(prev, y), 1, abs(y - prev) + 2, SKY)
        p.rect(x, y + 2, 1, y0 + h - 6 - y - 2, (16, 38, 52))  # filled passband
        prev = y
    # arp lane: Up 1/16, 16 steps; lit step = playing
    p.text(8, 125, "ARP", XS, SKY)
    p.text(32, 125, "Up  ·  1/16", XS, WHITE)
    notes = [0, 1, 2, 3] * 4
    for s in range(16):
        x = 8 + s * 14
        y = 148 - notes[s] * 4
        p.rect(x, y, 12, 3, WHITE if s == 5 else mix(PANEL, SKY, 0.65))
    p.knobs(("Cutoff", "62", cutoff), ("Resonance", "38", res), SKY)
    p.keycaps([("SEL", "Mono/Poly"), ("ARP", "Mode", SKY), ("REC", "Phrase", REC)])
    return p.im


def roll():
    p = Panel()
    p.header("GRID", "WTS", SKY, "BAR 3 / 8  ·  REC")
    p.title("Phrase", "OVERDUB")
    x0, y0, w, h = p.stage(96)
    cols, low, high = 16, 57, 64
    cw = w // cols
    for c in range(cols + 1):
        p.rect(x0 + c * cw, y0 + 4, 1, h - 16, RULE if c % 4 == 0 else GRID)
    rows = high - low + 1
    rh = (h - 16) // rows
    for r in range(rows):
        if (high - r) % 12 in (1, 3, 6, 8, 10):
            p.rect(x0, y0 + 4 + r * rh, w, rh, (14, 22, 29))  # black-key rows
    notes = [(0, 6, 60), (0, 3, 64), (4, 2, 62), (6, 4, 57), (8, 8, 60), (8, 3, 63), (12, 2, 64), (14, 2, 62)]
    for s, l, n in notes:
        x, y = x0 + s * cw + 1, y0 + 4 + (high - n) * rh
        p.rect(x, y, l * cw - 2, rh - 1, SKY)
        p.rect(x, y, 2, rh - 1, WHITE)  # attack mark: distinct from a held gate
    # offscreen-note hint (above the view)
    p.rect(x0 + 10 * cw + 4, y0 + 1, 6, 2, AMBER)
    # playhead + bar overview strip
    p.rect(x0 + 9 * cw, y0 + 4, 2, h - 16, WHITE)
    for b in range(8):
        p.rect(x0 + b * 28 + 1, y0 + h - 8, 26, 4, SKY if b == 2 else (REC if b < 2 else RULE))
    p.knobs(("Pitch", "C4", 60), ("Scan", "48", 48), SKY)
    p.keycaps([("HOLD", "Note: detail"), ("REC", "Replace", REC), ("PLAY", "Stop")])
    return p.im


def _bass_icon(p, x, y, c):
    # firmware panel_icon default: a flat line falling into a slope (Bass, and Organ for now)
    p.d.line((x, y + 3, x + 13, y + 3), fill=c); p.d.line((x, y + 4, x + 13, y + 4), fill=c)
    p.d.line((x + 13, y + 3, x + 24, y + 15), fill=c)


ICONS = {
    "Drum kit": lambda p, x, y, c: [p.rect(x + (i % 4) * 7, y + (i // 4) * 7, 5, 5, c) for i in range(8)],
    "Sampler": lambda p, x, y, c: [p.rect(x + (i % 4) * 7, y + (i // 4) * 7, 5, 5, c) for i in range(8)],
    "WTS": lambda p, x, y, c: [p.rect(x + k * 3, y + 9 - int(6 * math.sin(k / 2)) - k // 3, 2, 2, c) for k in range(10)],
    "Resample": lambda p, x, y, c: [p.d.ellipse((x + 4, y, x + 18, y + 14), outline=c, width=2), p.rect(x + 10, y + 6, 3, 3, c)],
    "Bass": _bass_icon,
    "Organ": _bass_icon,
    # stacked bars: the notes of a chord
    "Chord": lambda p, x, y, c: [p.rect(x + 2 + i * 3, y + 11 - i * 6, 18, 3, c) for i in range(3)],
    # four faders: the FM operator controls
    "FM": lambda p, x, y, c: [(p.rect(x + 2 + k * 5, y - 2, 1, 16, c), p.rect(x + k * 5, y + k * 3, 5, 3, c)) for k in range(4)],
}

# panel_engines in firmware/app.c: names, descriptions, accent per engine type
ENGINE_TYPES = [("Drum kit", "Rhythm drum sounds", MINT), ("WTS", "Wavetable synth", SKY),
                ("Resample", "Record the mix", REC), ("Bass", "Mono / Poly + arp", SKY),
                ("Sampler", "Whole sample or slices", MINT), ("Chord", "One key plays a chord", SKY),
                ("FM", "Two-operator sine FM", AMBER), ("Organ", "Tonewheels and rotor", SKY)]
ENGINES_LOCAL = [1, 4, 2, 3, 5, 7, 6]      # FM-1 · ENGINES order (local engine picker)
ENGINES_RACK = [0, 1, 2, 3, 5, 6, 7]       # SLOT n · ASSIGN order (a rack row's kind is row + 1)


def engines(rack=True, sel=5):
    """Five rows visible; the window scrolls so the selection is the last row once past row 4."""
    p = Panel()
    if rack:
        p.header("SLOT 3", "ASSIGN", SKY, "TRACK 3")
    else:
        p.header("FM-1", "ENGINES", SKY)
    p.title("Choose an engine")
    order = ENGINES_RACK if rack else ENGINES_LOCAL
    first = sel - 4 if sel > 4 else 0
    for i in range(5):
        row = first + i
        name, sub, c = ENGINE_TYPES[order[row]]
        y = 50 + i * 32
        on = row == sel
        p.rect(8, y, 224, 30, mix(INK, c, 0.2) if on else (10, 14, 18))
        p.frame(8, y, 224, 30, c if on else RULE)
        ICONS[name](p, 18, y + 9, c if on else DIM)
        p.text(52, y + 2, name, B, WHITE if on else GRAY)
        p.text(52, y + 17, sub, T, GRAY)
        if rack and on:
            p.text(174, y + 9, "keeps notes", T, c)
    p.keycaps([("SELECT", "Turn"), ("SEL", "Assign" if rack else "Choose", SKY), ("SEQ", "Back")])
    return p.im


def files():
    p = Panel()
    p.header("PACK 2", "SAMPLES", MINT, "14 / 64")
    p.title("Lo-Fi Kit")
    rows = ["09_LO-FI TOM LOW", "10_LO-FI TOM MID", "11_LO-FI TOM HI", "12_LO-FI RIM", "13_LO-FI SHAKER"]
    for i, r in enumerate(rows):
        y = 52 + i * 21
        on = i == 1
        if on:
            p.rect(8, y - 2, 224, 20, mix(INK, MINT, 0.22)); p.rect(8, y - 2, 3, 20, MINT)
        p.text(16, y, r, B if on else S, WHITE if on else GRAY, 160)
        p.text(180, y + 2, ["612 ms", "474 ms", "388 ms", "95 ms", "1.2 s"][i], T, GRAY, 48, 2)
    draw_wave(p, 8, 160, 224, 40, tom_peak, lit=MINT)
    p.rect(8 + int(224 * 0.37), 160, 1, 40, WHITE)  # preview playhead
    p.keycaps([("PLAY", "Preview"), ("SEL", "Load", MINT), ("SEQ", "Back")])
    return p.im


def resample():
    p = Panel()
    p.header("RESAMPLE", "SLOT 5", REC, "22 kHz  ·  1.48 s")
    p.title("Recording")
    p.d.ellipse((206, 25, 224, 43), fill=REC)
    x0, y0, w, h = p.stage(80)
    filled = 0.62

    def amp(f):
        return 0.15 + 0.6 * abs(math.sin(f * 37)) * math.exp(-((f * 8) % 1) * 3) if f < filled else 0
    draw_wave(p, x0, y0, w, h, amp, lit=REC, dim=RULE, sel=(0, filled))
    p.rect(mark_x(x0, w, filled), y0 + 4, 2, h - 8, WHITE)
    # capacity bar = how much RAM take is left
    p.rect(8, 136, 224, 4, RULE); p.rect(8, 136, int(224 * filled), 4, REC)
    p.text(8, 142, "0.92 s of 1.48 s", T, GRAY)
    p.text(132, 142, "before chorus", T, GRAY, 100, 2)
    p.knobs(("Input", "-6 dB", 100), None, REC)
    p.keycaps([("REC", "Stop", REC), ("PLAY", "Hear"), ("SAVE", "To SD", MINT)])
    return p.im


def chorus(mode=2):
    """firmware/chorus-panel.h: the L/R delay sweep in opposite phase, then three mode chips."""
    modes = ["Off", "I", "II", "I + II"]
    rate, depth, span = [0, .5, .83, 8.0], [0, 26, 18, 8], [3, 3, 3, 1]   # Hz, px, s
    p = Panel()
    p.header("INSERT", "CHORUS", LILAC, "FM-1 OUT")
    p.title("Juno chorus", "STEREO" if mode else "BYPASS")
    x0, y0, w, h = p.stage()
    mid = y0 + 36
    p.rect(x0 + 8, mid, 208, 1, GRID)
    back = mix(PANEL, LILAC, 0.45)
    for x in range(208):
        ph = 2 * math.pi * rate[mode] * span[mode] * x / 207
        l = int(depth[mode] * math.sin(ph))
        p.rect(x0 + 8 + x, mid + l, 1, 2, back)     # right channel, behind
        p.rect(x0 + 8 + x, mid - l, 1, 2, LILAC)    # left
    p.text(x0 + 8, y0 + 4, "L", T, LILAC)
    p.text(x0 + 18, y0 + 4, "R", T, back)
    p.text(x0 + 116, y0 + 4, "3 s" if span[mode] > 1 else "1 s", T, GRAY, 100, 2)
    for i in range(3):
        x, on = x0 + 8 + i * 72, mode == i + 1
        p.rect(x, y0 + 74, 64, 22, LILAC if on else mix(INK, LILAC, 0.15))
        p.text(x, y0 + 77, modes[i + 1], B, INK if on else GRAY, 64, 1)
    p.knobs(("Mode", modes[mode], mode * 127 // 3), ("Tone", "70", 70), LILAC)
    p.keycaps([("HOME", "WTS"), ("SEL", "Next mode", LILAC)])
    return p.im


NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def chord(page=1):
    """firmware/app.c panel_chord: the chord's notes on a two-octave keyboard, a dark dot on the root."""
    p = Panel()
    p.header("ENGINE", "CHORD", SKY, "SLOT 4")
    p.title("G Min7")
    x0, y0, w, h = p.stage(70)
    base, root, notes = 48, 55, {55, 58, 62, 65}           # G3 Bb3 D4 F4
    white, black_at, black_x = [0, 2, 4, 5, 7, 9, 11], [1, 3, 6, 8, 10], [11, 27, 59, 75, 91]
    for o in range(2):
        for i, k in enumerate(white):
            pitch, x = base + o * 12 + k, x0 + o * 112 + i * 16
            p.rect(x, y0 + 6, 15, 58, SKY if pitch in notes else (200, 206, 212))
            if pitch == root:
                p.rect(x + 4, y0 + 52, 7, 7, INK)
        for k, bx in zip(black_at, black_x):
            pitch, x = base + o * 12 + k, x0 + o * 112 + bx
            p.rect(x, y0 + 6, 10, 34, SKY if pitch in notes else (30, 36, 42))
            if pitch == root:
                p.rect(x + 2, y0 + 28, 6, 6, INK)
    if page == 2:   # SELECT turned right: K1 Strum, K2 Tone
        p.text(8, 129, "STRUM  Slow up", XS, SKY)
        p.knobs(("Strum 2/2", "Slow up", 2 * 127 // 3), ("Tone", "90", 90), SKY)
    else:
        p.text(8, 129, "STRUM  Off", XS, GRAY)
        p.knobs(("Quality 1/2", "Min7", 4 * 127 // 9), ("Voicing", "Close", 0), SKY)
    p.keycaps([("SEL", "Strum"), ("REC", "Phrase", REC), ("SEQ", "Back")])
    return p.im


def fm(page=1):
    """firmware/fm-panel.h panel_fm: MOD over CAR with the PM arrow, FB strip, the modulator envelope."""
    p = Panel()
    acc = AMBER
    p.header("ENGINE", "FM", acc, "SLOT 5")
    p.title("Two operators", "1 held")
    x0, y0, w, h = p.stage()
    feedback, decay, depth = (40 if page == 2 else 0), 48, 90
    for op in range(2):
        y = y0 + (58 if op else 6)
        c = mix(PANEL, acc, 0.55) if op else acc
        p.rect(x0 + 8, y, 64, 30, mix(PANEL, c, 0.2))
        p.frame(x0 + 8, y, 64, 30, c)
        p.text(x0 + 13, y + 4, "CAR" if op else "MOD", XS, c)
        p.text(x0 + 13, y + 17, "audio out" if op else "x1", T, GRAY)
        if not op:
            fh = 20 * feedback // 127
            p.rect(x0 + 62, y + 5, 3, 20, RULE)
            p.rect(x0 + 62, y + 25 - fh, 3, fh, acc)
    p.d.line((x0 + 40, y0 + 38, x0 + 40, y0 + 56), fill=acc)
    p.d.line((x0 + 36, y0 + 51, x0 + 40, y0 + 56), fill=acc)
    p.d.line((x0 + 44, y0 + 51, x0 + 40, y0 + 56), fill=acc)
    tau = 2 ** (7.2 * decay / 127 - 5.64)
    p.text(x0 + 84, y0 + 4, "MOD ENV", XS, mix(acc, WHITE, 0.35))
    p.text(x0 + 116, y0 + 5, f"{int(tau * 1000)} ms", T, GRAY, 96, 2)
    p.frame(x0 + 84, y0 + 16, 132, 70, RULE)
    for x in range(128):
        y = y0 + 83 - int(2 ** (-(1.5 * x / 127) / tau) * 64)
        p.rect(x0 + 86 + x, y, 1, y0 + 84 - y, mix(PANEL, acc, 0.18))
        p.rect(x0 + 86 + x, y, 1, 1, acc)
    p.text(x0 + 84, y0 + 89, f"FB {feedback}", T, GRAY)
    p.text(x0 + 132, y0 + 89, f"DEC {decay}", T, GRAY)
    if page == 2:   # SELECT turned right: the modulator's feedback and envelope
        p.knobs(("Feedback 2/2", str(feedback), feedback), ("Decay", str(decay), decay), acc)
    else:
        p.knobs(("Ratio 1/2", "1", 127 // 7), ("Depth", str(depth), depth), acc)
    p.keycaps([("SEL", "Feedback", acc), ("ENV", "Decay", acc), ("REC", "Phrase", REC)])
    return p.im


def organ(stops=1):
    """firmware/organ-panel.h panel_organ: five drawbars pulled down from a rail, 8' in mint."""
    names = ["Flute", "Warm", "Gospel", "Full"]
    table = [[0, 8, 0, 0, 0], [4, 8, 5, 0, 0], [6, 8, 6, 4, 1], [6, 8, 7, 6, 5]]
    lengths = ["16'", "8'", "4'", "2 2/3'", "2'"]
    p = Panel()
    p.header("ENGINE", "ORGAN", SKY, "SLOT 6")
    p.title("Organ", "POLY 8")
    x0, y0, w, h = p.stage()
    p.rect(x0 + 6, y0 + 4, 212, 3, RULE)                       # the rail
    for i, v in enumerate(table[stops]):
        c = MINT if i == 1 else SKY
        x, bw, ln = x0 + 14 + 42 * i, 28, 8 + 8 * v
        p.rect(x + bw // 2 - 1, y0 + 7, 2, 72, GRID)           # the track
        for t in range(1, 9):
            p.rect(x + bw // 2 - 4, y0 + 7 + 8 * t, 8, 1, RULE)
        if v:
            p.rect(x + 3, y0 + 7, bw - 6, ln - 6, mix(PANEL, c, 0.45))
        p.rect(x, y0 + 7 + ln - 8, bw, 12, c if v else DIM)    # the handle
        p.text(x, y0 + 7 + ln - 8, str(v), XS, INK if v else WHITE, bw, 1)
        p.text(x - 6, y0 + 90, lengths[i], T, c if v else GRAY, bw + 12, 1)
    p.knobs(("Stops", names[stops], stops * 127 // 3), None, SKY)
    p.knobs(None, ("Rotor", "0.7 Hz", 0), MINT)               # the rotor is mint, as in the firmware
    p.keycaps([("HOME", "WTS"), ("REC", "Arm", REC), ("PLAY", "Transport")])
    return p.im


def rhythm_keyboard(colour=KIT[3], held=(2, 3)):
    """Rhythm 8 x 4 pads on a synth slot (docs/SYNTH_PADS.md): two octaves, two rows per octave.

    Rows top to bottom: upper black, upper white, lower black, lower white. Column 8 of a
    white row is the next C. Every C bright, white keys dim (>>2), black keys dimmer (>>3),
    gaps unlit, a held key near-white. Shown at screen brightness, not LED brightness.
    """
    p = Panel()
    p.header("RHYTHM", "KEYBOARD", MINT, "SLOT 4  ·  CR C1–B2")
    p.title("Piano pads", "8 × 4")
    x0, y0, w, h = p.stage()
    black_row = [None, "C#", "D#", None, "F#", "G#", "A#", None]
    white_row = ["C", "D", "E", "F", "G", "A", "B", "C"]
    rows = [(black_row, 2), (white_row, 2), (black_row, 1), (white_row, 1)]
    bright, dim, dimmer = colour, mix(INK, colour, 0.45), mix(INK, colour, 0.24)
    for r, (names, octave) in enumerate(rows):
        for col in range(8):
            x, y = x0 + 4 + col * 27, y0 + 4 + r * 24
            name = names[col]
            if name is None:
                fill, label = INK, None                         # gap: no key, unlit
            elif (col, r) == held:
                fill, label = (232, 236, 240), INK              # held: near-white
            elif name == "C":
                fill, label = bright, INK                       # root highlight
            elif "#" in name:
                fill, label = dimmer, mix(colour, WHITE, 0.4)
            else:
                fill, label = dim, WHITE
            p.rect(x, y, 25, 22, fill)
            p.frame(x, y, 25, 22, RULE if name is None else mix(fill, WHITE, 0.15))
            if name:
                oc = octave + (1 if (name == "C" and col == 7) else 0)
                p.text(x, y + 5, f"{name}{oc}", T, label, 25, 1)
    # legend in the knob strip: one swatch per state
    legend = [(bright, "C: bright"), (dim, "White: dim"), (dimmer, "Black: dimmer"),
              ((232, 236, 240), "Held: near-white"), (INK, "Gap: unlit")]
    for i, (c, s) in enumerate(legend):
        x, y = 8 + (i % 2) * 116, 158 + (i // 2) * 15
        p.rect(x, y + 1, 11, 11, c); p.frame(x, y + 1, 11, 11, RULE if c == INK else mix(c, WHITE, 0.15))
        p.text(x + 16, y, s, XS, GRAY)
    p.keycaps([("UP", "Octave +"), ("DOWN", "Octave -"), ("3-8", "Slot")])
    return p.im


def visualizer(beat=1, division=6, bar=1):
    """firmware/visualizer-panel.h: beat, bar and sixteenth from the MIDI clock. Four beat arcs on one
    ring (the downbeat warm, the others mint), sixteen ticks outside it, the beat number in the middle.
    The body runs from the header to the keycaps; hold LFO to open, LFO or HOME to close."""
    p = Panel()
    p.header("VISUALIZER", "BEAT", SKY, "CLOCK")
    p.rect(0, 18, 240, 188, PANEL)
    cx, cy = 120, 104
    c = AMBER if beat == 0 else MINT

    def pt(r, deg):
        a = math.radians(deg)
        return cx + round(r * math.sin(a)), cy - round(r * math.cos(a))

    def dot(x, y, s, col):
        p.rect(x - s // 2, y - s // 2, s, s, col)
    for i in range(4):
        a = 90 * i - 39.4
        while a <= 90 * i + 39.5:
            dot(*pt(58, a), 7 if i == beat else 3, c if i == beat else RULE)
            a += 2.5
    for i in range(16):
        for r in range(66 if i % 4 else 63, 73):
            dot(*pt(r, 22.5 * i), 3 if i == division else 2, c if i == division else DIM)
    n = str(beat + 1)
    p.text(cx - p.tw(L, n) / 2, 82, n, L, c)
    p.text(cx - p.tw(XS, "BEAT") / 2, 120, "BEAT", XS, GRAY)
    p.text(10, 185, f"BAR {bar:02d}", B, WHITE)
    p.text(150, 187, f"STEP {division + 1:02d}/16", XS, GRAY, 80, 2)
    p.keycaps([("LFO", "Back"), ("HOME", "Back")])
    return p.im


# Formant's four knob pages (firmware/formant-panel.h) are FM-1 host-simulator captures, not
# redrawn here. `python3 design/system/render_system.py --capture-formant` (Linux/WSL, after
# `python3 platform/fm1-base/tools/build.py firmware --host`) replaces them: Robot, Vowel 50,
# Attack 40, and all six later macros observed, as in tests/store/test_formant_pages.py.
FORMANT_PAGES = ["21-formant-voice", "22-formant-envelope", "23-formant-tail-tone", "24-formant-texture"]


def capture_formant():
    import subprocess
    import tempfile
    host = ROOT / "firmware/build/host/circuitbuddy_host"

    def sysex(*body):
        return "sysex " + bytes([240, 125, 67, 66, *body, 247]).hex(" ")
    script = ["wait 100", sysex(104, 0, 9, 50, 40, 0), sysex(104, 4, 63, 48, 80, 70, 88, 44, 72), "wait 40"]
    for i, key in enumerate(FORMANT_PAGES):
        script += (["spin SELECT 1", "wait 30"] if i else []) + [f"shot {key}.png"]
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "formant.txt").write_text("\n".join(script) + "\n")
        subprocess.run([str(host), "formant.txt", tmp], cwd=tmp, check=True, capture_output=True)
        for key in FORMANT_PAGES:
            with Image.open(Path(tmp) / f"{key}.png") as im:
                im.convert("RGB").save(OUT / f"{key}.png")


def capture(key):
    """A committed simulator capture, used as is."""
    with Image.open(OUT / f"{key}.png") as im:
        return im.convert("RGB")


SCREENS = [
    ("01-kit", "Kit", kit),
    ("02-trim", "Sample · Trim", lambda: editor()),
    ("03-loop", "Sample · Loop", lambda: editor(loop=True)),
    ("04-save", "Save to pad", lambda: editor(loop=True, dest=2)),
    ("05-files", "Sample browser", files),
    ("06-wts", "WTS", wts),
    ("07-bass", "Bass", bass),
    ("08-roll", "Phrase grid", roll),
    ("09-engines", "Engine slot", engines),
    ("10-resample", "Resample", resample),
    ("11-chorus", "Juno chorus", chorus),
    ("12-chord", "Chord", chord),
    ("13-fm", "FM", fm),
    ("14-organ", "Organ", organ),
    ("15-rhythm-keyboard", "Rhythm pads · synth slot", rhythm_keyboard),
    ("16-visualizer", "Visualizer · hold LFO", visualizer),
    ("17-fm-page2", "FM · knob page 2/2", lambda: fm(page=2)),
    ("18-chord-page2", "Chord · knob page 2/2", lambda: chord(page=2)),
    ("19-cue-band", "Cue band · CUE, then LIVE", lambda: kit(band=("CUE", "Live: Verse / Next: Fill"))),
    ("20-kit-readout", "Kit readout · Start, lilac on a lock", lambda: kit(readout=("START", "10_LO-FI TOM MID", 40))),
    ("21-formant-voice", "Formant · Voice 1/4 (simulator)", lambda: capture("21-formant-voice")),
    ("22-formant-envelope", "Formant · Envelope 2/4 (simulator)", lambda: capture("22-formant-envelope")),
    ("23-formant-tail-tone", "Formant · Tail/Tone 3/4 (simulator)", lambda: capture("23-formant-tail-tone")),
    ("24-formant-texture", "Formant · Texture 4/4 (simulator)", lambda: capture("24-formant-texture")),
]

if __name__ == "__main__":
    import sys
    OUT.mkdir(parents=True, exist_ok=True)
    if "--capture-formant" in sys.argv:
        capture_formant()
    ims = []
    for key, name, fn in SCREENS:
        im = fn()
        im.save(OUT / f"{key}.png")
        im.resize((480, 480), Image.NEAREST).save(OUT / f"{key}@2x.png")
        ims.append((name, im))
    cols = 4
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 500 + 20, rows * 530 + 20), (18, 18, 22))
    d = ImageDraw.Draw(sheet)
    for i, (name, im) in enumerate(ims):
        x, y = 20 + (i % cols) * 500, 20 + (i // cols) * 530
        d.text((x, y), name, font=face("SemiBold", 18), fill=(200, 200, 205))
        sheet.paste(im.resize((480, 480), Image.NEAREST), (x, y + 28))
    sheet.save(OUT.parent / "system-sheet.png")
    print("wrote", len(ims), "screens")
