"""CircuitBuddy second screen: the iPhone app as a logical display, landscape.

The FM-1 sends state (page, markers, notes, playhead, peaks); the phone draws it at
its own resolution. Same palette, font and zones as the FM-1 panel system
(design/system/render_system.py), stretched to a wide screen:

    top 0-44 pt      header band: domain colour, SECTION · PAGE, transport, tempo, bar
    44-312 pt        stage: the big picture of the page
    312-390 pt       strip: K1 | K2 values as on the FM-1, plus the page's state

Drawn at 844 x 390 pt (iPhone 14/15 landscape) x 2, supersampled for smooth edges.

    python design/second-screen/render_second_screen.py
"""
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "screens"
FONTS = ROOT / "platform/fm1-base/assets/fonts"
W, H, SS = 844, 390, 2 * 2          # points, then 2x retina, then 2x supersampling


def face(name, pt):
    return ImageFont.truetype(str(FONTS / f"BarlowSemiCondensed-{name}.ttf"), int(pt * SS))


INK, PANEL, RULE, GRID = (0, 0, 0), (10, 17, 23), (39, 54, 61), (22, 33, 40)
WHITE, GRAY, DIM = (240, 244, 246), (128, 140, 148), (70, 88, 98)
SKY, MINT, LILAC = (135, 213, 251), (134, 227, 193), (212, 183, 250)
TRIM, LOOP, WAVE = (134, 200, 249), (196, 161, 244), (134, 220, 211)
REC, AMBER = (255, 92, 92), (240, 200, 120)
KIT = [(32, 200, 160), (224, 72, 104), (64, 112, 232), (164, 92, 224),
       (104, 216, 132), (224, 108, 182), (60, 182, 232), (180, 160, 220)]


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Screen:
    def __init__(self):
        self.im = Image.new("RGB", (W * SS, H * SS), INK)
        self.d = ImageDraw.Draw(self.im)

    def s(self, v):
        return int(round(v * SS))

    def rect(self, x, y, w, h, c, r=0):
        if w <= 0 or h <= 0:
            return
        box = (self.s(x), self.s(y), self.s(x + w) - 1, self.s(y + h) - 1)
        if r:
            self.d.rounded_rectangle(box, radius=self.s(r), fill=c)
        else:
            self.d.rectangle(box, fill=c)

    def frame(self, x, y, w, h, c, r=0, width=1):
        self.d.rounded_rectangle((self.s(x), self.s(y), self.s(x + w) - 1, self.s(y + h) - 1),
                                 radius=self.s(r), outline=c, width=self.s(width))

    def line(self, pts, c, width=1.5):
        self.d.line([(self.s(x), self.s(y)) for x, y in pts], fill=c, width=self.s(width), joint="curve")

    def poly(self, pts, c):
        self.d.polygon([(self.s(x), self.s(y)) for x, y in pts], fill=c)

    def text(self, x, y, s, f, c, anchor="la"):
        self.d.text((self.s(x), self.s(y)), s, font=f, fill=c, anchor=anchor)

    def tw(self, f, s):
        return self.d.textlength(s, font=f) / SS

    def header(self, section, page, domain, right):
        self.rect(0, 0, W, 40, mix(INK, domain, 0.2))
        self.rect(0, 39, W, 1, mix(INK, domain, 0.55))
        f = face("SemiBold", 15)
        self.text(56, 13, section, f, domain)
        self.text(56 + self.tw(f, section) + 10, 13, "·  " + page, f, WHITE)
        x = W - 56
        for label, c in reversed(right):
            x -= self.tw(f, label)
            self.text(x, 13, label, f, c)
            x -= 20

    def knob(self, x, y, value, c, r=11):
        self.d.ellipse((self.s(x - r), self.s(y - r), self.s(x + r), self.s(y + r)), outline=RULE, width=self.s(3))
        a1 = 135 + 270 * value / 127
        self.d.arc((self.s(x - r), self.s(y - r), self.s(x + r), self.s(y + r)), 135, a1, fill=c, width=self.s(3))
        ang = math.radians(a1)
        px, py = x + (r - 5.5) * math.cos(ang), y + (r - 5.5) * math.sin(ang)
        self.d.ellipse((self.s(px - 1.8), self.s(py - 1.8), self.s(px + 1.8), self.s(py + 1.8)), fill=WHITE)

    def strip(self, k1, k2, c, state=None):
        self.rect(0, 318, W, 1, RULE)
        for i, k in enumerate((k1, k2)):
            if not k:
                continue
            label, value, pos = k
            x = 56 + i * 220
            self.knob(x + 12, 352, pos, c)
            self.text(x + 34, 330, label, face("SemiBold", 13), c)
            self.text(x + 34, 344, value, face("SemiBold", 26), WHITE)
        if state:
            txt, col = state
            f = face("SemiBold", 15)
            self.text(W - 56, 352, txt, f, col, anchor="rm")

    def done(self, name):
        img = self.im.resize((W * 2, H * 2), Image.LANCZOS)
        img.save(OUT / f"{name}.png")
        return img


def tom(f):
    a = math.exp(-5.4 * f / 0.95) * (0.78 + 0.22 * math.cos(f * 170)) + 0.012
    return min(a, 1.0)


# ---------------------------------------------------------------- 1 sample editor

def editor():
    sc = Screen()
    sc.header("SAMPLE", "LOOP", MINT, [("PAD 3", WHITE), ("474 ms", GRAY), ("10_LO-FI TOM MID.WAV", WHITE)])
    x0, y0, w, h = 56, 72, W - 112, 196
    sc.rect(x0, y0, w, h, PANEL, 8)
    ti, to, li, lo = 0.0, 0.86, 0.15, 0.55
    X = lambda f: x0 + f * w
    sc.rect(X(li), y0 + 10, X(lo) - X(li), h - 20, (32, 27, 52))
    for g in range(1, 10):  # 50 ms grid
        gx = x0 + g * w / 9.48
        sc.rect(gx, y0 + 10, 1, h - 20, GRID)
        sc.text(gx + 4, y0 + h - 20, f"{g * 50}", face("SemiBold", 10), DIM)
    mid = y0 + h / 2
    top, bot = [], []
    for i in range(0, 900):
        f = i / 899
        a = tom(f) * (h / 2 - 16)
        top.append((X(f), mid - a)); bot.append((X(f), mid + a))
    # filled wave, dim outside trim
    for seg, col in (((0, to), WAVE), ((to, 1), DIM)):
        pts = [p for p in top if seg[0] <= (p[0] - x0) / w <= seg[1]]
        pts += [p for p in reversed(bot) if seg[0] <= (p[0] - x0) / w <= seg[1]]
        if len(pts) > 2:
            sc.poly(pts, col)
    sc.rect(x0, mid, w, 1, mix(PANEL, DIM, 0.6))
    # trim brackets (dim: Loop page active)
    tc = mix(PANEL, TRIM, 0.5)
    for f, sgn in ((ti, 1), (to, -1)):
        x = X(f)
        sc.rect(x - (1 if sgn < 0 else 0), y0 + 6, 2, h - 40, tc)
        sc.rect(x if sgn > 0 else x - 12, y0 + 6, 13, 4, tc)
    # loop flags, lit, with their own time labels
    for f, sgn, label in ((li, 1, "71 ms"), (lo, -1, "260 ms")):
        x = X(f)
        sc.rect(x - (2 if sgn < 0 else 0), y0 + 70, 3, h - 82, LOOP)
        sc.poly([(x, y0 + h - 30), (x + 12 * sgn, y0 + h - 18), (x, y0 + h - 18)], LOOP)
        f13 = face("SemiBold", 13)
        lx = x + 8 if sgn > 0 else x - 8 - sc.tw(f13, label)
        sc.rect(lx - 5, y0 + 74, sc.tw(f13, label) + 10, 20, (40, 32, 62), 4)
        sc.text(lx, y0 + 77, label, f13, WHITE)
    sc.rect(X(li), y0 + h - 18, X(lo) - X(li), 2, LOOP)
    sc.rect(X(0.31), y0 + 8, 2, h - 16, WHITE)  # playhead while a key is held
    # overview of the whole file with the view window (here: whole file)
    sc.rect(x0, y0 + h + 12, w, 6, RULE, 3)
    sc.rect(x0, y0 + h + 12, w * 0.86, 6, mix(INK, WAVE, 0.5), 3)
    sc.strip(("K1  Loop in", "71 ms", 38), ("K2  Loop out", "260 ms", 70), LOOP,
             ("Hold a key: plays In, then loops", GRAY))
    return sc.done("1-sample-editor")


# ---------------------------------------------------------------- 2 phrase

def phrase():
    sc = Screen()
    sc.header("TRACK 4", "BASS  ·  POLY", SKY, [("REC  OVERDUB", REC), ("BAR 3 / 8", WHITE), ("100 BPM", GRAY)])
    x0, y0, w, h = 96, 56, W - 152, 196
    keys_x = 56
    low, high = 36, 52
    rows = high - low + 1
    rh = h / rows
    names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    for r in range(rows):
        n = high - r
        y = y0 + r * rh
        black = n % 12 in (1, 3, 6, 8, 10)
        sc.rect(x0, y, w, rh, (14, 22, 29) if black else PANEL)
        sc.rect(keys_x, y + 0.5, 36, rh - 1, (30, 36, 42) if black else (200, 206, 212))
        if n % 12 == 0:
            sc.text(keys_x + 3, y + 1, f"C{n // 12 - 1}", face("SemiBold", 9), INK)
    bw = w / 8
    for b in range(9):
        sc.rect(x0 + b * bw, y0, 1.5 if b % 4 == 0 else 1, h, RULE)
        if b < 8:
            sc.text(x0 + b * bw + 5, y0 - 13, str(b + 1), face("SemiBold", 11), WHITE if b == 2 else GRAY)
        for q in range(1, 4):
            if b < 8:
                sc.rect(x0 + b * bw + q * bw / 4, y0, 1, h, GRID)
    # notes: (bar, beat start in 16ths, length 16ths, pitch, attack)
    notes = []
    for bar in range(3):
        for s, l, p in ((0, 3, 40), (4, 2, 43), (8, 3, 40), (12, 2, 47)):
            notes.append((bar, s, l, p))
        notes.append((bar, 0, 12, 52 - 4 * (bar % 2)))  # held chord tone
    for bar, s, l, p in notes:
        x = x0 + bar * bw + s * bw / 16
        y = y0 + (high - p) * rh
        recorded = bar < 2
        c = SKY if recorded else mix(PANEL, SKY, 0.85)
        sc.rect(x + 1, y + 1, l * bw / 16 - 2, rh - 2, c, 2)
        sc.rect(x + 1, y + 1, 3, rh - 2, WHITE, 1)  # attack edge
    # offscreen hint above
    sc.poly([(x0 + 4.5 * bw, y0 - 4), (x0 + 4.5 * bw + 6, y0 - 10), (x0 + 4.5 * bw + 12, y0 - 4)], AMBER)
    # playhead
    px = x0 + 2.4 * bw
    sc.rect(px, y0 - 4, 2, h + 8, WHITE)
    # drum loop lane: 2-bar loop repeating, ghosted after the first pass
    ly = y0 + h + 14
    sc.text(keys_x, ly + 1, "DRUMS", face("SemiBold", 10), MINT)
    for bar in range(8):
        ghost = bar >= 2
        for st in range(16):
            hit = st in (0, 8, 10) if bar % 2 == 0 else st in (4, 12, 0)
            col = KIT[0] if st in (0, 8, 10) else KIT[1]
            if hit:
                sc.rect(x0 + bar * bw + st * bw / 16 + 1, ly, bw / 16 - 2, 14,
                        mix(INK, col, 0.35 if ghost else 0.9), 2)
    sc.text(x0 + 2 * bw + 4, ly + 18, "2-bar loop repeats", face("SemiBold", 10), DIM)
    sc.strip(("K1  Cutoff", "62", 62), ("K2  Resonance", "38", 38), SKY, ("Hold a note for its gate and pitch", GRAY))
    return sc.done("2-phrase")


# ---------------------------------------------------------------- 3 song / rack overview

ICON = {
    "kit": lambda sc, x, y, c: [sc.rect(x + (i % 4) * 5, y + (i // 4) * 5, 4, 4, c) for i in range(8)],
    "wts": lambda sc, x, y, c: sc.line([(x + k, y + 5 - 4 * math.sin(k / 3)) for k in range(0, 20)], c, 1.5),
    "res": lambda sc, x, y, c: [sc.frame(x + 4, y - 1, 12, 12, c, 6, 1.5), sc.rect(x + 8.5, y + 3.5, 3, 3, c)],
    "bass": lambda sc, x, y, c: sc.line([(x, y + 2), (x + 9, y + 2), (x + 19, y + 10)], c, 1.5),
}


def song():
    sc = Screen()
    sc.header("SONG", "BUDDY GRID", WHITE, [("PLAYING", MINT), ("BAR 3 / 8", WHITE), ("100 BPM", GRAY)])
    tracks = [("1", "Drum kit", "kit", MINT, 2, "on"), ("2", "WTS · Jacquard", "wts", SKY, 4, "on"),
              ("3", "Resample · kick", "res", REC, 1, "on"), ("4", "Bass · Poly", "bass", SKY, 8, "sel"),
              ("5", "Resample · snare", "res", REC, 1, "mute"), ("6", "WTS · pad", "wts", SKY, 4, "on"),
              ("7", "Drum kit · perc", "kit", MINT, 2, "on"), ("8", "", None, DIM, 0, "empty")]
    x0, y0, w = 236, 54, W - 292
    rh = 31
    bw = w / 8
    for b in range(8):
        sc.text(x0 + b * bw + 5, y0 - 2, str(b + 1), face("SemiBold", 11), WHITE if b == 2 else GRAY)
    for i, (num, name, icon, col, bars, state) in enumerate(tracks):
        y = y0 + 14 + i * rh
        sel = state == "sel"
        if sel:
            sc.rect(48, y - 2, W - 96, rh - 2, mix(INK, col, 0.12), 6)
            sc.frame(48, y - 2, W - 96, rh - 2, mix(INK, col, 0.7), 6)
        # OXI-style status: selected solid white, active soft colour, muted unlit
        dot = WHITE if sel else (mix(INK, col, 0.6) if state == "on" else (28, 30, 34))
        sc.rect(58, y + 6, 16, 16, dot, 4)
        sc.text(66, y + 14, num, face("Bold", 11), INK if state in ("sel", "on") else GRAY, anchor="mm")
        if icon:
            ICON[icon](sc, 84, y + 9, col if state != "mute" else DIM)
        sc.text(112, y + 6, name or "Empty: hold 8 and turn Start", face("SemiBold", 13),
                (WHITE if state != "mute" else GRAY) if name else DIM)
        if not bars:
            continue
        for b in range(8):
            loop_pass = b // bars
            first = loop_pass == 0
            bx = x0 + b * bw
            base = col if state != "mute" else DIM
            fill = mix(INK, base, 0.55 if first else 0.22)
            sc.rect(bx + 1.5, y + 2, bw - 3, rh - 8, fill, 4)
            # mini pattern marks
            for k in range(4):
                sc.rect(bx + 6 + k * (bw - 12) / 4, y + 10 + (k * 5) % 9, (bw - 12) / 6, 3,
                        mix(fill, WHITE, 0.55 if first else 0.25), 1)
            if b % bars == 0 and bars > 1 and not first:
                sc.rect(bx + 1.5, y + 2, 2, rh - 8, mix(INK, base, 0.7))
    # playhead
    px = x0 + 2.35 * bw
    sc.rect(px, y0 + 10, 2, 8 * rh + 4, WHITE)
    sc.strip(None, None, WHITE, None)
    f = face("SemiBold", 13)
    sc.text(56, 340, "Loops repeat faded after their first pass", f, GRAY)
    sc.text(W - 56, 340, "Tap a track to open it on the FM-1", f, GRAY, anchor="ra")
    return sc.done("3-song")


# ---------------------------------------------------------------- 4 kit

def kit():
    sc = Screen()
    sc.header("RHYTHM", "KIT", MINT, [("TRACK 1", WHITE), ("BUDDY BACKBEAT", GRAY)])
    names = ["00_KICK", "01_SNARE", "10_LO-FI TOM MID", "HAT CL", "HAT OP", "CLAP", "RIM", "CRASH"]
    decays = [3.5, 7, 4.5, 18, 2.2, 9, 16, 1.0]
    pw, ph, gap = 176, 118, 12
    for i in range(8):
        x, y = 56 + (i % 4) * (pw + gap), 56 + (i // 4) * (ph + gap)
        c = KIT[i]
        hit = i == 0
        sel = i == 2
        sc.rect(x, y, pw, ph, mix(INK, c, 0.85 if hit else 0.16), 10)
        sc.frame(x, y, pw, ph, WHITE if sel else mix(INK, c, 0.75), 10, 3 if sel else 1.5)
        sc.text(x + 12, y + 10, str(i + 1), face("Bold", 22), INK if hit else c)
        sc.text(x + 12, y + ph - 24, names[i], face("SemiBold", 13), INK if hit else mix(c, WHITE, 0.4))
        mid = y + 56
        pts_t, pts_b = [], []
        for k in range(60):
            f = k / 59
            a = math.exp(-decays[i] * f) * (0.75 + 0.25 * math.cos(f * 90 + i)) * 26
            pts_t.append((x + 50 + f * (pw - 62), mid - a)); pts_b.append((x + 50 + f * (pw - 62), mid + a))
        sc.poly(pts_t + pts_b[::-1], INK if hit else mix(INK, c, 0.8))
    sc.strip(("K1  Start", "0 ms", 0), ("K2  Length", "474 ms", 127), MINT, ("Tap a pad to hear it  ·  SEL edits", GRAY))
    return sc.done("4-kit")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    ims = [editor(), phrase(), song(), kit()]
    sheet = Image.new("RGB", (W * 2 + 80, len(ims) * (H * 2 + 40) + 40), (18, 18, 22))
    for i, im in enumerate(ims):
        sheet.paste(im, (40, 40 + i * (H * 2 + 40)))
    sheet.resize((sheet.width // 2, sheet.height // 2), Image.LANCZOS).save(OUT.parent / "second-screen-sheet.png")
    print("wrote", len(ims), "screens")
