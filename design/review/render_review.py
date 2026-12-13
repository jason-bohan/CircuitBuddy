"""Before/after mockups for the drum-editor design review, at the FM-1's native 240 x 240.

"Before" re-draws cb_editor_screen()/cb_editor_plot() from firmware/app.c with the same
coordinates, colours and Barlow sizes (gen_font.py "barlow" set). "After" is the proposal.
Both use the same synthetic tom, filename and marker positions, so only the design changes.

    python design/review/render_review.py          # writes design/review/*.png
"""
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
FONTS = ROOT / "platform/fm1-base/assets/fonts"
MAX = 16383  # CB_MARK_MAX

def face(name, px):
    return ImageFont.truetype(str(FONTS / f"BarlowSemiCondensed-{name}.ttf"), px)

XS, B, M = face("SemiBold", 12), face("Bold", 15), face("SemiBold", 23)

BLUE, VIOLET, MINT = (134, 200, 249), (196, 161, 244), (134, 220, 211)
DIM, GRAY, WHITE = (57, 77, 88), (128, 128, 128), (255, 255, 255)
KIT = [(32, 200, 160), (224, 72, 104), (64, 112, 232), (164, 92, 224),
       (104, 216, 132), (224, 108, 182), (60, 182, 232), (180, 160, 220)]
PADS = ["KICK 01", "SNARE 02", "10_LO-FI TOM MID", "HAT CL", "HAT OP", "CLAP", "RIM", "CRASH"]


def tom(bins=100, attack_at=0, length=1.0):
    """Peak pairs (min, max) 0..127 like cb_drum_peaks: a tom with a decaying body."""
    peaks = []
    for i in range(bins):
        t = (i - attack_at) / bins / length
        if t < 0:
            a = 0.01
        else:
            a = math.exp(-5.5 * t) * (0.75 + 0.25 * math.cos(i * 1.7)) + 0.01
        a = min(a, 1.0)
        peaks.append((int(63 - a * 63), int(64 + a * 63)))
    return peaks


def click_at(f):
    """Amplitude of the click at file fraction f: 30 ms at 40% of a 2 s file."""
    t = (f - 0.40) * 2000  # ms after onset
    a = 0.01 if t < 0 else min(1.0, math.exp(-t / 6) * (0.8 + 0.2 * math.cos(t * 2.1))) + 0.01
    return (int(63 - a * 63), int(64 + a * 63))


def click(bins=100):
    """A 30 ms click in a 2 s file: the 'short transient' case."""
    return [(int(63 - a * 63), int(64 + a * 63)) for a in
            [0.01] * 40 + [1.0, 0.45, 0.08] + [0.01] * (bins - 43)]


class Screen:
    def __init__(self):
        self.im = Image.new("RGB", (240, 240), (0, 0, 0))
        self.d = ImageDraw.Draw(self.im)

    def rect(self, x, y, w, h, c):
        if w > 0 and h > 0:
            self.d.rectangle((x, y, x + w - 1, y + h - 1), fill=c)

    def text(self, x, y, w, font, s, c, align=0):
        while s and self.d.textlength(s, font=font) > w:  # draw_text_box clips at the box
            s = s[:-1]
        if align == 2:
            x = x + w - self.d.textlength(s, font=font)
        elif align == 1:
            x = x + (w - self.d.textlength(s, font=font)) / 2
        self.d.text((x, y), s, font=font, fill=c, anchor="lt")

    def tw(self, font, s):
        return self.d.textlength(s, font=font)


def px(mark, w=224):
    return mark * (w - 1) // MAX


# ---------------------------------------------------------------- before (firmware/app.c today)

def before(st):
    s = Screen()
    loop = st["loop"]
    active = VIOLET if loop else BLUE
    s.text(8, 4, 139, XS, "SAMPLE   /   LOOP" if loop else "SAMPLE   /   TRIM", active)
    a, b = (st["lin"], st["lout"]) if loop else (st["tin"], st["tout"])
    if st.get("frames"):
        s.text(148, 4, 84, XS, f"{st['dur_ms'] * (b - a) // MAX} ms", WHITE, 2)
    title = st["title"]
    s.text(8, 20, 224, M if s.tw(M, title) <= 224 else B, title, WHITE)
    before_plot(s, st)
    if st.get("dest"):
        s.text(8, 160, 224, B, "Save loop to" if loop else "Save trim to", active)
        s.text(8, 182, 224, B, f"Pad {st['dest']}", WHITE)
        s.text(8, 212, 224, B, "SEL Save    SEQ Cancel", GRAY)
    else:
        s.text(8, 158, 224, B, "K1 Loop in     K2 Loop out" if loop else "K1 In             K2 Out", active)
        s.text(8, 181, 224, B, "Loading key audition..." if st.get("loading") else "Hold key to hear selection", WHITE)
        s.text(8, 213, 224, XS, "SEL  Trim      SAVE  Loop to pad" if loop else "SEL  Loop      SAVE  Trim to pad", GRAY)
    return s.im


def before_plot(s, st):
    w, h, ox, oy = 224, 100, 8, 54
    left, right = px(st["tin"]), px(st["tout"])
    lin, lout = px(st["lin"]), px(st["lout"])
    s.rect(ox, oy, w, h, (10, 17, 23))
    s.rect(ox + left, oy + 7, right - left + 1, 87, (17, 33, 39))
    peaks = st["peaks"]
    for x in range(w):
        if x % 28 == 0:
            s.rect(ox + x, oy + 8, 1, 83, (39, 54, 61))
        i = x * 99 // (w - 1)
        top, bottom = 88 - peaks[i][1] * 74 // 127, 88 - peaks[i][0] * 74 // 127
        s.rect(ox + x, oy + 50, 1, 1, DIM)
        s.rect(ox + x, oy + top, 1, max(1, 1 + bottom - top), DIM if x < left or x > right else MINT)
    s.rect(ox + left, oy + 3, 1, h - 11, BLUE); s.rect(ox + right, oy + 3, 1, h - 11, BLUE)
    s.rect(ox + left, oy + 2, 6, 3, BLUE); s.rect(ox + right - 5, oy + 2, 6, 3, BLUE)
    if st["loop"]:
        s.rect(ox + lin, oy + 72, 1, 23, VIOLET); s.rect(ox + lout, oy + 72, 1, 23, VIOLET)
        s.rect(ox + lin, oy + 96, lout - lin + 1, 1, VIOLET)
        for i in range(5):
            s.rect(ox + lin + i, oy + 91 + i, 1, 5 - i, VIOLET)
            s.rect(ox + lout - i, oy + 91 + i, 1, 5 - i, VIOLET)


# ---------------------------------------------------------------- after (proposal)

def ms(st, mark):
    return st["dur_ms"] * mark // MAX


def short_name(name, font, width, s):
    """Drop the extension, then cut the middle so the distinguishing tail survives."""
    if name.upper().endswith(".WAV"):
        name = name[:-4]
    if s.tw(font, name) <= width:
        return name
    head, tail = name[: len(name) // 2], name[len(name) // 2:]
    while s.tw(font, head + "…" + tail) > width:
        if len(head) >= len(tail):
            head = head[:-1]
        else:
            tail = tail[1:]
    return head + "…" + tail


def after(st):
    s = Screen()
    loop = st["loop"]
    active = VIOLET if loop else BLUE
    mode = "LOOP" if loop else "TRIM"
    # Header: mode tabs so both pages are always named; the active one is lit.
    s.text(8, 4, 40, XS, "TRIM", BLUE if not loop else DIM)
    s.text(42, 4, 40, XS, "LOOP", VIOLET if loop else DIM)
    if loop:
        s.rect(42, 15, s.tw(XS, "LOOP"), 2, VIOLET)
    else:
        s.rect(8, 15, s.tw(XS, "TRIM"), 2, BLUE)
    if st.get("fine"):
        s.rect(92, 3, 34, 14, WHITE)
        s.text(92, 4, 34, XS, "FINE", (0, 0, 0), 1)
    a, b = (st["lin"], st["lout"]) if loop else (st["tin"], st["tout"])
    if st.get("frames") and not st.get("loading"):
        s.text(148, 4, 84, XS, f"{ms(st, b) - ms(st, a)} ms", WHITE, 2)
    title = short_name(st["title"], B if s.tw(M, st["title"][:-4]) > 224 else M, 224, s)
    s.text(8, 23, 224, B if s.tw(M, title) > 224 else M, title, WHITE)

    if st.get("loading") or not st.get("frames"):
        s.rect(8, 54, 224, 100, (10, 17, 23))
        if st.get("loading"):
            s.text(8, 88, 224, B, "Loading audition", WHITE, 1)
            s.rect(48, 112, 144, 4, (39, 54, 61)); s.rect(48, 112, 144 * st["loading"] // 100, 4, MINT)
        else:
            s.text(8, 88, 224, B, "No audio in RAM", WHITE, 1)
            s.text(8, 110, 224, XS, "PLAY loads it from the Rhythm", GRAY, 1)
        s.text(8, 213, 224, XS, "PLAY  Load      EDIT  Other file", GRAY)
        return s.im

    after_plot(s, st)

    if st.get("dest"):
        d = st["dest"] - 1
        s.text(8, 160, 120, B, f"Save {mode.lower()} to", active)
        # 8-pad map in the kit colours; the destination is filled.
        for i in range(8):
            x, y = 134 + (i % 4) * 25, 159 + (i // 4) * 13
            s.rect(x, y, 22, 11, KIT[i])
            if i != d:
                s.rect(x + 1, y + 1, 20, 9, (0, 0, 0))
        s.text(8, 186, 224, B, f"Pad {d + 1}  replaces {PADS[d]}", WHITE)
        warn = "Same pad as the source" if st["dest"] == st["src"] else "Original file stays on SD"
        s.text(8, 203, 224, XS, warn, (232, 200, 120) if st["dest"] == st["src"] else GRAY)
        s.text(8, 222, 224, XS, "SEL  Turn / press to write      SEQ  Cancel", GRAY)
        return s.im

    k1 = "Loop in" if loop else "In"
    k2 = "Loop out" if loop else "Out"
    # Each knob names the marker it moves and where that marker sits.
    s.text(8, 159, 110, XS, f"K1 {k1}", active)
    s.text(8, 172, 110, B, f"{ms(st, a)} ms", WHITE if st.get("last") != 2 else GRAY)
    s.text(124, 159, 108, XS, f"K2 {k2}", active, 2)
    s.text(124, 172, 108, B, f"{ms(st, b)} ms", WHITE if st.get("last") != 1 else GRAY, 2)
    hint = st.get("hint") or ("Hold key: plays in, then loops" if loop else "Hold key: plays in to out")
    s.text(8, 196, 224, XS, hint, GRAY)
    s.text(8, 213, 224, XS, "SEL  Loop      SAVE  To pad      PLAY  Fine" if not loop
           else "SEL  Trim      SAVE  To pad      PLAY  Fine", GRAY)
    return s.im


def after_plot(s, st):
    w, h, ox, oy = 224, 100, 8, 54
    loop = st["loop"]
    v0, v1 = 0, MAX
    if st.get("zoom_fn") and st["tout"] - st["tin"] < MAX * 0.15:
        span = st["tout"] - st["tin"]
        v0, v1 = max(0, st["tin"] - span // 2), min(MAX, st["tout"] + span // 2)
        # Zoomed columns need finer peaks than the 100-bin overview: a bridge request per view.
        st = dict(st, peaks=[st["zoom_fn"]((v0 + (v1 - v0) * i / 99) / MAX) for i in range(100)])
    def px(mark):
        return (mark - v0) * (w - 1) // (v1 - v0)
    left, right = px(st["tin"]), px(st["tout"])
    lin, lout = px(st["lin"]), px(st["lout"])
    trim_c = BLUE if not loop else (70, 104, 130)
    s.rect(ox, oy, w, h, (10, 17, 23))
    s.rect(ox + left, oy + 7, right - left + 1, 87, (17, 33, 39))
    if loop:
        s.rect(ox + lin, oy + 7, lout - lin + 1, 87, (36, 30, 56))  # loop body tinted violet
    peaks = st["peaks"]
    for x in range(w):
        i = x * 99 // (w - 1)
        top, bottom = 88 - peaks[i][1] * 74 // 127, 88 - peaks[i][0] * 74 // 127
        s.rect(ox + x, oy + 50, 1, 1, DIM)
        s.rect(ox + x, oy + top, 1, max(1, 1 + bottom - top), DIM if x < left or x > right else MINT)
    # Trim: square brackets at the top, 2 px when they are the pair the knobs move.
    tw = 2 if not loop else 1
    for x, sgn in ((left, 1), (right, -1)):
        s.rect(ox + x - (tw - 1 if sgn < 0 else 0), oy + 2, tw, h - 10, trim_c)
        s.rect(ox + (x if sgn > 0 else x - 6), oy + 2, 7, 3, trim_c)
    # Loop: triangular flags at the bottom, visible on both pages so their position is never a surprise.
    lc = VIOLET if loop else (92, 78, 120)
    lw = 2 if loop else 1
    for x, sgn in ((lin, 1), (lout, -1)):
        s.rect(ox + x - (lw - 1 if sgn < 0 else 0), oy + 60, lw, 36, lc)
        for i in range(6):
            s.rect(ox + x + sgn * i - (0 if sgn > 0 else 0), oy + 90 + i, 1, 6 - i, lc)
    s.rect(ox + lin, oy + 96, lout - lin + 1, 1, lc)
    if st.get("cursor") is not None:
        s.rect(ox + st["cursor"], oy + 8, 1, 81, WHITE)
    if (v0, v1) != (0, MAX):
        # Overview strip: where the zoomed view sits in the whole file.
        s.rect(ox, oy + h - 3, w, 2, (39, 54, 61))
        s.rect(ox + v0 * (w - 1) // MAX, oy + h - 3, max(2, (v1 - v0) * (w - 1) // MAX), 2, WHITE)
        s.text(ox + 4, oy + 9, 60, XS, "ZOOM", GRAY)


# ---------------------------------------------------------------- states

BASE = dict(title="10_LO-FI TOM MID.WAV", peaks=tom(), frames=1, dur_ms=474,
            tin=0, tout=int(MAX * 0.86), lin=int(MAX * 0.15), lout=int(MAX * 0.55), src=3)

STATES = {
    "1-trim": dict(BASE, loop=0, last=1),
    "2-loop": dict(BASE, loop=1, last=2, cursor=70),
    "3-save": dict(BASE, loop=1, dest=3),
    "3b-save-other-pad": dict(BASE, loop=1, dest=2),
    "4-long-name": dict(BASE, loop=0, title="BREAKBEAT_CHOPPED_AMEN_170BPM_VARIANT_04.WAV"),
    "5-coincident": dict(BASE, loop=1, lin=0, lout=int(MAX * 0.86)),
    "6-short-transient": dict(BASE, loop=0, peaks=click(), dur_ms=2000, zoom_fn=click_at,
                              tin=int(MAX * 0.39), tout=int(MAX * 0.44), lin=int(MAX * 0.39), lout=int(MAX * 0.44)),
    "6b-fine": dict(BASE, loop=0, peaks=click(), dur_ms=2000, fine=1, last=1, zoom_fn=click_at,
                    tin=int(MAX * 0.40) + 37, tout=int(MAX * 0.44), lin=int(MAX * 0.40), lout=int(MAX * 0.44)),
    "7-loading": dict(BASE, loop=0, loading=40, peaks=[(63, 64)] * 100),
    "8-empty": dict(BASE, loop=0, frames=0, peaks=[(63, 64)] * 100),
}


def sheet(pairs, scale=2):
    gap, label_h = 16, 22
    W = 2 * 240 * scale + 3 * gap
    H = len(pairs) * (240 * scale + label_h + gap) + gap
    im = Image.new("RGB", (W, H), (24, 24, 28))
    d = ImageDraw.Draw(im)
    f = face("SemiBold", 16)
    y = gap
    for name, b, a in pairs:
        d.text((gap, y), f"{name} - before", font=f, fill=(200, 200, 200))
        d.text((2 * gap + 240 * scale, y), f"{name} - after", font=f, fill=(200, 200, 200))
        y += label_h
        im.paste(b.resize((240 * scale, 240 * scale), Image.NEAREST), (gap, y))
        im.paste(a.resize((240 * scale, 240 * scale), Image.NEAREST), (2 * gap + 240 * scale, y))
        y += 240 * scale + gap
    return im


if __name__ == "__main__":
    pairs = []
    for name, st in STATES.items():
        b, a = before(st), after(st)
        b.save(OUT / f"{name}-before.png"); a.save(OUT / f"{name}-after.png")
        pairs.append((name, b, a))
    sheet(pairs).save(OUT / "contact-sheet.png")
    print("wrote", len(pairs) * 2 + 1, "images to", OUT)
