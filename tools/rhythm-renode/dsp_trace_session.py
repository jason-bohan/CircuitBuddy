"""Renode 1.17.1 IronPython: record the Rhythm's SPI2 sound-chip traffic over a fixed scenario.

Loaded by dsp_trace.py run; not meant to be started by hand. The machine must use
RhythmDspRecorder as sysbus.spi2.spi2Idle. Every scenario step writes an M marker into
the trace first, so the decoder can say which exchange belongs to which action.
"""
import json

from renode_usb_server import LiveRhythmUsbServer

def default_scenario():
    """(marker, kind, argument) steps. Track t uses MIDI channel t (factory default)."""
    steps = [("idle", "tick", 500)]
    for t in range(8):
        steps.append(("note on track %d note 60 vel 100" % (t + 1), "midi", ["%02x%02x%02x%02x" % (0x09, 0x90 + t, 60, 100)]))
        steps.append(("hold", "tick", 200))
        steps.append(("note off track %d" % (t + 1), "midi", ["%02x%02x%02x%02x" % (0x08, 0x80 + t, 60, 0)]))
        steps.append(("gap", "tick", 200))
    for vel in (1, 64, 127):
        steps.append(("note on track 1 vel %d" % vel, "midi", ["%02x%02x%02x%02x" % (0x09, 0x90, 60, vel)]))
        steps.append(("hold", "tick", 150))
        steps.append(("note off track 1", "midi", ["%02x%02x%02x%02x" % (0x08, 0x80, 60, 0)]))
        steps.append(("gap", "tick", 150))
    for cc, name in ((29, "level"), (30, "pan"), (21, "pitch"), (27, "filter"), (28, "resonance"),
                     (25, "distortion"), (31, "reverb send"), (32, "delay send"), (8, "sample slot")):
        for value in (0, 64, 127):
            steps.append(("cc %d %s track 1 = %d" % (cc, name, value), "midi",
                          ["%02x%02x%02x%02x" % (0x0B, 0xB0, cc, value)]))
            steps.append(("settle", "tick", 150))
    steps.append(("start", "midi", ["0ffa0000"]))
    steps.append(("running", "tick", 1000))
    steps.append(("stop", "midi", ["0ffc0000"]))
    steps.append(("after stop", "tick", 300))
    return steps


def catalogue_scenario():
    """Roadmap step 4: every CC on track 1, a level on every track, three note numbers, CC 123."""
    def cc(ch, num, value):
        return ["%02x%02x%02x%02x" % (0x0B, 0xB0 + ch, num, value)]
    steps = [("idle", "tick", 300)]
    for num in [n for n in range(120) if n not in (0, 32)] + [123]:   # 0 and 32 are bank select
        steps.append(("cc %d track 1 = 100" % num, "midi", cc(0, num, 100)))
        steps.append(("settle", "tick", 60))
        steps.append(("cc %d track 1 = 0" % num, "midi", cc(0, num, 0)))
        steps.append(("settle", "tick", 60))
    for t in range(8):                       # 50, not 100: the default level writes nothing
        steps.append(("cc 29 level track %d = 50" % (t + 1), "midi", cc(t, 29, 50)))
        steps.append(("settle", "tick", 60))
    for note in (48, 60, 72):
        steps.append(("note on track 1 note %d vel 100" % note, "midi", ["%02x%02x%02x%02x" % (0x09, 0x90, note, 100)]))
        steps.append(("hold", "tick", 100))
        steps.append(("note off track 1 note %d" % note, "midi", ["%02x%02x%02x%02x" % (0x08, 0x80, note, 0)]))
        steps.append(("gap", "tick", 100))
    for program in (1, 0):
        steps.append(("program change track 1 = %d" % program, "midi", ["%02x%02x%02x00" % (0x0C, 0xC0, program)]))
        steps.append(("settle", "tick", 300))
    return steps


def ccnotes_scenario():
    """notes8 after the stock track controls: on tracks 1 to 8, Level 100 (CC 29), Decay 64 (CC 23), LP Filter open
    (CC 27 = 127), Pan centre (CC 30 = 64) and Pitch centre (CC 21 = 64), then the notes."""
    steps = [("idle", "tick", 300)]
    for t in range(8):
        words = ["%02x%02x%02x%02x" % (0x0b, 0xb0 + t, cc, v) for cc, v in ((29, 100), (23, 64), (27, 127), (30, 64), (21, 64))]
        steps.append(("track %d controls" % (t + 1), "midi", words))
        steps.append(("after", "tick", 50))
    return steps + notes8_scenario()[1:]


def ccbisect_scenario():
    """Which stock track control sets off a runaway: each control in turn on tracks 1 to 8, then note 60 on track 2
    (held 300 ms); a voice that runs away keeps sounding through the later gaps."""
    steps = [("idle", "tick", 300), ("note on track 2 note 60 vel 100", "midi", ["09913c64"]), ("hold", "tick", 300),
             ("note off track 2", "midi", ["08813c00"]), ("gap", "tick", 300)]
    for cc, v in ((30, 64), (21, 64), (29, 100), (27, 127), (23, 64)):
        steps.append(("cc %d=%d tracks 1-8" % (cc, v), "midi", ["%02x%02x%02x%02x" % (0x0b, 0xb0 + t, cc, v) for t in range(8)]))
        steps.append(("after", "tick", 100))
        steps.append(("note on track 2 note 60 vel 100", "midi", ["09913c64"]))
        steps.append(("hold", "tick", 300))
        steps.append(("note off track 2", "midi", ["08813c00"]))
        steps.append(("gap", "tick", 300))
    return steps


def cc7bisect_scenario():
    """Which stock track control silences Track 7 (ccnotes left it at -63 dB, plain notes8 at -26): note 60 on track 7
    (held 300 ms), then each control of ccnotes in turn on track 7 alone, each followed by the note again. Then Reverb send
    (CC 31) = 11 and Delay send (CC 32) = 22 on track 5 only, so the track block (0x0307C8 + 32*t) shows which words they set."""
    def note():
        return [("note on track 7 note 60 vel 100", "midi", ["09963c64"]), ("hold", "tick", 300),
                ("note off track 7", "midi", ["08863c00"]), ("gap", "tick", 300)]
    steps = [("idle", "tick", 300)] + note()
    for cc, v in ((21, 64), (23, 64), (27, 127), (29, 100), (30, 64)):
        steps.append(("cc %d=%d track 7" % (cc, v), "midi", ["0bb6%02x%02x" % (cc, v)]))
        steps.append(("after", "tick", 100))
        steps += note()
    steps += [("cc 31=11 cc 32=22 track 5", "midi", ["0bb41f0b", "0bb42016"]), ("after", "tick", 100)]
    return steps


def cc7tracks_scenario():
    """Which track's controls silence Track 7 in ccnotes (its own do not, cc7bisect): note 60 on track 7, then the five
    ccnotes controls (Level 100, Decay 64, LP 127, Pan 64, Pitch 64) on one other track at a time, tracks 8, 1, 2, 3, 4,
    5 and 6, each followed by the note on track 7 again."""
    def note():
        return [("note on track 7 note 60 vel 100", "midi", ["09963c64"]), ("hold", "tick", 300),
                ("note off track 7", "midi", ["08863c00"]), ("gap", "tick", 300)]
    steps = [("idle", "tick", 300)] + note()
    for t in (7, 0, 1, 2, 3, 4, 5):
        words = ["%02x%02x%02x%02x" % (0x0b, 0xb0 + t, cc, v) for cc, v in ((29, 100), (23, 64), (27, 127), (30, 64), (21, 64))]
        steps += [("track %d controls" % (t + 1), "midi", words), ("after", "tick", 100)] + note()
    return steps


def cc7t4_scenario():
    """Track 4's controls silenced the next Track 7 note in cc7tracks (and Track 5's then brought it back): note 60 on track 7,
    then each of Track 4's five ccnotes controls alone, each followed by the note on track 7; then all five on track 4 again,
    the note, the same five on track 5, and the note, to see whether it repeats."""
    def note():
        return [("note on track 7 note 60 vel 100", "midi", ["09963c64"]), ("hold", "tick", 300),
                ("note off track 7", "midi", ["08863c00"]), ("gap", "tick", 300)]
    ccs = ((29, 100), (23, 64), (27, 127), (30, 64), (21, 64))
    steps = [("idle", "tick", 300)] + note()
    for cc, v in ccs:
        steps += [("cc %d=%d track 4" % (cc, v), "midi", ["0bb3%02x%02x" % (cc, v)]), ("after", "tick", 100)] + note()
    for t in (3, 4):
        steps += [("track %d controls" % (t + 1), "midi", ["0b%02x%02x%02x" % (0xb0 + t, cc, v) for cc, v in ccs]),
                  ("after", "tick", 100)] + note()
    return steps


def t4hold_scenario():
    """Is Track 4's flat hold its reverb return? Note 60 on track 4 as in notes8, then CC 31 = 0 (reverb send off) on
    track 4 and the note again, then CC 31 = 124 (the project's send) and the note once more."""
    def note():
        return [("note on track 4 note 60 vel 100", "midi", ["09933c64"]), ("hold", "tick", 300),
                ("note off track 4", "midi", ["08833c00"]), ("gap", "tick", 700)]
    return ([("idle", "tick", 300)] + note() + [("cc 31=0 track 4", "midi", ["0bb31f00"]), ("after", "tick", 100)] + note()
            + [("cc 31=124 track 4", "midi", ["0bb31f7c"]), ("after", "tick", 100)] + note())


def fullnotes_scenario():
    """The onset-offset check: every track's Level to 127 (CC 29 on channels 1-8), then notes8. Run it with Master Volume
    at full (--knob 1:3=4095) to see how much of the offset is the project's gain settings."""
    levels = [("track %d level 127" % (t + 1), "midi", ["0b%02x1d7f" % (0xb0 + t)]) for t in range(8)]
    return [("idle", "tick", 300)] + levels + [("after", "tick", 200)] + notes8_scenario()


def pan7_scenario():
    """The pan law: note 60 on track 7 at its project pan (64), then with Pan (CC 30) at 0, 127 and 64 again, same Level."""
    def note():
        return [("note on track 7 note 60 vel 100", "midi", ["09963c64"]), ("hold", "tick", 300),
                ("note off track 7", "midi", ["08863c00"]), ("gap", "tick", 500)]
    steps = [("idle", "tick", 300)] + note()
    for v in (0, 127, 64):
        steps += [("cc 30=%d track 7" % v, "midi", ["0bb61e%02x" % v]), ("after", "tick", 100)] + note()
    return steps


def lvl7_scenario():
    """The master stage's gain at two input levels: note 60 on track 7 at Level 100, at Level 30 (CC 29), then at 100 again."""
    def note():
        return [("note on track 7 note 60 vel 100", "midi", ["09963c64"]), ("hold", "tick", 300),
                ("note off track 7", "midi", ["08863c00"]), ("gap", "tick", 500)]
    steps = [("idle", "tick", 300)] + note()
    for v in (30, 100):
        steps += [("cc 29=%d track 7" % v, "midi", ["0bb61d%02x" % v]), ("after", "tick", 100)] + note()
    return steps


def pitch2_scenario():
    """Per-voice gain at two pitches: track 7 at its project Pitch (64), then Pitch (CC 21) 100; track 3 at its project Pitch (124),
    then 64. Each track's Pitch is put back afterwards."""
    def note(ch):
        return [("note on track %d note 60 vel 100" % (ch + 1), "midi", ["099%x3c64" % ch]), ("hold", "tick", 400),
                ("note off track %d" % (ch + 1), "midi", ["088%x3c00" % ch]), ("gap", "tick", 1200)]
    def pitch(ch, v):
        return [("cc 21=%d track %d" % (v, ch + 1), "midi", ["0bb%x15%02x" % (ch, v)]), ("after", "tick", 100)]
    return ([("idle", "tick", 300)] + note(6) + pitch(6, 100) + note(6) + pitch(6, 64)
            + note(2) + pitch(2, 64) + note(2) + pitch(2, 124))


def pads_scenario():
    """The velocity pads, struck through the pad hit event: pads 0 and 8 (top half, the step pads in the boot view), then
    16, 20, 24 and 28 (bottom half) at full velocity, then pad 16 at velocity 64 and 128, each held 300 ms."""
    steps = [("idle", "tick", 300)]
    for pad, value in ((0, 255), (8, 255), (16, 255), (20, 255), (24, 255), (28, 255), (16, 64), (16, 128)):
        steps += [("pad %d=%d" % (pad, value), "pad", ([[pad, value]], 300)), ("after", "tick", 400)]
    return steps


def padlive_scenario():
    """A struck pad against the same track's MIDI note: pad 16 at velocity 255, then track 1 note 60 at MIDI velocity
    127, then pad 16 at 128 and the note at 64 (the pad's MIDI velocity is half its own), each held 300 ms."""
    steps = [("idle", "tick", 300)]
    for value in (255, 128):
        steps += [("pad 16=%d" % value, "pad", ([[16, value]], 300)), ("after", "tick", 900),
                  ("note on track 1 note 60 vel %d" % (value // 2), "midi", ["09903c%02x" % (value // 2)]), ("hold", "tick", 300),
                  ("note off track 1", "midi", ["08803c00"]), ("after", "tick", 900)]
    return steps


def padadc_scenario():
    """The velocity pads pressed at the panel ADC, one at a time: pads 16, 20, 24 and 28 (the bottom half, which plays the
    selected track in the boot view) and 0 at full scale, then pad 16 at half scale, each held 300 ms."""
    steps = [("idle", "tick", 300)]
    for pad, level in ((16, 4095), (20, 4095), (24, 4095), (28, 4095), (0, 4095), (16, 2047)):
        steps += [("padadc %d=%d" % (pad, level), "padadc", ([[pad, level]], 300)), ("after", "tick", 400)]
    return steps


def padviews_scenario():
    """Which view plays the pads: each view button found by panelsweep pressed, then pads 0, 16 and 24 at full velocity."""
    steps = [("idle", "tick", 300)]
    for position, bit in ((0, 0), (0, 2), (0, 3), (0, 4), (7, 2), (7, 3), (7, 4), (14, 4)):
        steps += [("panel %d:%d" % (position, bit), "panel", ([[position, bit]], 150)), ("after", "tick", 250)]
        for pad in (0, 16, 24):
            steps += [("pad %d=255" % pad, "pad", ([[pad, 255]], 200)), ("after", "tick", 200)]
    return steps


def notes_scenario():
    """A short note check for after a long boot (the sample upload): note 60 on tracks 1 to 4, then track 1 at notes 48 and
    72, each held 300 ms with 300 ms between."""
    steps = [("idle", "tick", 300)]
    for t, note in ((0, 60), (1, 60), (2, 60), (3, 60), (0, 48), (0, 72)):
        steps.append(("note on track %d note %d vel 100" % (t + 1, note), "midi", ["%02x%02x%02x%02x" % (0x09, 0x90 + t, note, 100)]))
        steps.append(("hold", "tick", 300))
        steps.append(("note off track %d" % (t + 1), "midi", ["%02x%02x%02x%02x" % (0x08, 0x80 + t, note, 0)]))
        steps.append(("gap", "tick", 300))
    return steps


def notes8_scenario():
    """Note 60 on each of tracks 1 to 8 in turn, held 300 ms with 300 ms between: which tracks sound."""
    steps = [("idle", "tick", 300)]
    for t in range(8):
        steps.append(("note on track %d note 60 vel 100" % (t + 1), "midi", ["%02x%02x%02x%02x" % (0x09, 0x90 + t, 60, 100)]))
        steps.append(("hold", "tick", 300))
        steps.append(("note off track %d" % (t + 1), "midi", ["%02x%02x%02x%02x" % (0x08, 0x80 + t, 60, 0)]))
        steps.append(("gap", "tick", 300))
    return steps


def notes2to8_scenario():
    """notes8 without track 1: whether the sample-RAM stream that follows track 1's note-on, and the tone after it,
    move with the first note or stay with track 1."""
    return [notes8_scenario()[0]] + notes8_scenario()[5:]


def projnotes8_scenario():
    """A project load (Program Change 0 on channel 16), time to settle, then notes8: whether the per-track voice setup
    reaches the sound chip only with a loaded project."""
    return [("idle", "tick", 300), ("project load 0", "midi", ["0ccf0000"]), ("settle", "tick", 3000)] + notes8_scenario()[1:]


def tracks_scenario():
    """Where each track's parameter block sits: level, pitch and filter on tracks 1 to 8, all away from defaults."""
    steps = [("idle", "tick", 300)]
    for t in range(8):
        for num, value, name in ((29, 50, "level"), (21, 70, "pitch"), (27, 50, "filter")):
            steps.append(("cc %d %s track %d = %d" % (num, name, t + 1, value), "midi",
                          ["%02x%02x%02x%02x" % (0x0B, 0xB0 + t, num, value)]))
            steps.append(("settle", "tick", 60))
    return steps


def sysex_packets(data):
    """A SysEx message as USB-MIDI cable-0 packets in hex (CIN 4 for each full 3-byte chunk, 5/6/7 at the end)."""
    out, i = [], 0
    while len(data) - i > 3:
        out.append("04" + "".join("%02x" % b for b in data[i:i + 3]))
        i += 3
    tail = data[i:]
    out.append("%02x" % (4 + len(tail)) + "".join("%02x" % b for b in tail) + "00" * (3 - len(tail)))
    return out


FILE_PREFIX = [0xF0, 0x00, 0x20, 0x29, 0x01, 0x63, 0x03]


def files_scenario():
    """The stock file session the Packs view uses (web/rhythm-sample.js): version query, open, list packs, close.

    On the Packs test the open was refused with code 03; this shows whether the sound-chip stand-in changes that."""
    return [
        ("idle", "tick", 300),
        ("version query", "midi", sysex_packets([0xF0, 0x00, 0x20, 0x29, 0x00, 0x70, 0xF7])),
        ("settle", "tick", 200),
        ("file session open", "midi", sysex_packets(FILE_PREFIX + [0x40, 0xF7])),
        ("settle", "tick", 1000),
        ("list packs", "midi", sysex_packets(FILE_PREFIX + [0x0B, 0x02, 0xF7])),
        ("settle", "tick", 2000),
        ("list samples pack 0", "midi", sysex_packets(FILE_PREFIX + [0x0B, 0x05, 0x00, 0x02, 0xF7])),
        ("settle", "tick", 2000),
        ("file session close", "midi", sysex_packets(FILE_PREFIX + [0x41, 0xF7])),
        ("settle", "tick", 300),
    ]


def fileprobe_scenario():
    """Emulator only, card copy read-only: every command byte of the stock file service inside an open session (but
    01 download and 07 write, which leave the service waiting for data), each with two zero argument bytes, to list which ones the dispatcher answers (issue #525). Never for a real Rhythm."""
    steps = [("idle", "tick", 300),
             ("file session open", "midi", sysex_packets(FILE_PREFIX + [0x40, 0xF7])),
             ("settle", "tick", 1000)]
    for cmd in range(0x80):
        if cmd in (0x40, 0x41, 0x01, 0x07):
            continue                    # open/close, and the download and write commands, which wait for more data
        steps.append(("file cmd %02x" % cmd, "midi", sysex_packets(FILE_PREFIX + [cmd, 0x00, 0x00, 0xF7])))
        steps.append(("settle", "tick", 400))
    steps.append(("file session close", "midi", sysex_packets(FILE_PREFIX + [0x41, 0xF7])))
    steps.append(("settle", "tick", 300))
    return steps


def projects_scenario():
    """Project loads by Program Change on channel 16 (docs/MIDI_MAP.md: 0..63 load at once), with time to settle after
    each, then a note on track 1: whether a load sends sample data or bulk transfers to the sound chip."""
    steps = [("idle", "tick", 300)]
    for program in (1, 2, 0):
        steps.append(("project load %d" % program, "midi", ["%02x%02x%02x00" % (0x0C, 0xCF, program)]))
        steps.append(("settle", "tick", 3000))
        steps.append(("note on track 1 note 60 vel 100", "midi", ["09903c64"]))
        steps.append(("hold", "tick", 200))
        steps.append(("note off track 1", "midi", ["08903c00"]))
        steps.append(("gap", "tick", 300))
    return steps


# Front-panel switches as RhythmPanelKeys scan positions [position, bit] (docs/RHYTHM_DSP_LINK.md, panel switches).
PANEL_SHIFT, PANEL_PLAY = [0, 1], [0, 6]


def panelsweep_scenario():
    """Each of the 224 panel switch bits pressed once (150 ms) with 250 ms after: which ones reach the sound chip."""
    steps = [("idle", "tick", 300)]
    for position in range(28):
        for bit in range(8):
            steps.append(("panel %d:%d" % (position, bit), "panel", ([[position, bit]], 150)))
            steps.append(("after", "tick", 250))
    return steps


def adcsweep_scenario():
    """Each panel ADC input (3 units x 16 ranks) held high, then low, for 150 ms: which ones are pads or knobs."""
    steps = [("idle", "tick", 300)]
    for level in (4095, 0):
        for unit in range(3):
            for rank in range(16):
                steps.append(("adc %d:%d=%d" % (unit, rank, level), "adc", ([[unit, rank, level]], 150)))
                steps.append(("after", "tick", 250))
    return steps


SCENARIOS = {"default": default_scenario, "catalogue": catalogue_scenario, "tracks": tracks_scenario,
             "files": files_scenario, "projects": projects_scenario, "panelsweep": panelsweep_scenario, "fileprobe": fileprobe_scenario, "notes": notes_scenario, "notes8": notes8_scenario, "projnotes8": projnotes8_scenario, "ccnotes": ccnotes_scenario, "ccbisect": ccbisect_scenario, "cc7bisect": cc7bisect_scenario, "cc7tracks": cc7tracks_scenario, "cc7t4": cc7t4_scenario, "t4hold": t4hold_scenario, "lvl7": lvl7_scenario, "pitch2": pitch2_scenario, "pads": pads_scenario, "padlive": padlive_scenario, "padadc": padadc_scenario, "padviews": padviews_scenario, "pan7": pan7_scenario, "fullnotes": fullnotes_scenario, "notes2to8": notes2to8_scenario,
             "adcsweep": adcsweep_scenario}
PANEL_SCENARIOS = ("panelsweep", "adcsweep", "padviews")


POT_THUNK = 0x080295DD    # stock 7474: the pot entry of the panel event thunks (button +0, pot +12, pressure +24, encoder +36)
POT_CTX = 0x2004EA40      # the context the panel events pass (seen at the pressure thunk)


# The 32 velocity pads. On the panel they are ADC3 (unit 2) ranks 0-3, eight pads to a rank, one per scan of the
# eight-scan DMA block; `RhythmPanelADC.SetPad` and the `padadc` step press one there. This step strikes a pad one
# layer up instead. The pad scanner
# (0x0802B81E) sends two events through listener lists: a hit, with velocity, on its list at +44 (state 1 of its
# classifier), and pressure (aftertouch, state 2) on its list at +48. Their listeners (0x0803FFAD, 0x0803FFD1) call
# the panel's pad entries: the hit thunk 0x080295B5 with (pad, velocity, pressed, context) and the pressure thunk
# 0x080295E9 with (pad, pressure, context). In the boot view the sub-views' pressure method is empty, and a hit on
# the bottom 16 pads plays the selected track (note 60, MIDI velocity = velocity / 2; `pads`); the top 16 are the
# step pads there. inject_pad calls the hit thunk (velocity 0 releases), as the hit listener does.
PAD_HIT_THUNK = 0x080295B5
PAD_PRESSURE_THUNK = 0x080295E9


def inject_pad(machine, server, pad, value, budget_ms=200):
    if not 0 <= int(pad) <= 31 or not 0 <= int(value) <= 255:
        raise ValueError("pad 0-31 and velocity 0-255 expected")
    r = _inject_panel_event(machine, server, PAD_HIT_THUNK, int(pad), int(value), budget_ms,
                            args=(int(pad), int(value), 1 if int(value) else 0, POT_CTX))
    return {"pad": int(pad), "value": int(value), "returned_ms": r["returned_ms"]}


def _inject_panel_event(machine, server, thunk, which, value, budget_ms=200, args=None):
    from Antmicro.Renode.Peripherals.CPU import RegisterValue
    rv = lambda v: RegisterValue.Create(v & 0xFFFFFFFF, 32)
    cpu = machine["sysbus.cpu"]
    regs = {r: int(cpu.GetRegisterUnsafe(r).RawValue) for r in (0, 1, 2, 3, 12, 14, 25)}   # r0-r3, r12, lr, xPSR
    back = int(cpu.PC.RawValue)
    done = []
    def on_return(c, pc):
        if done:
            return
        for r, v in regs.items():
            c.SetRegisterUnsafe(r, rv(v))
        done.append(server.ms)
    cpu.AddHook(back, on_return)
    cpu.SetRegisterUnsafe(0, rv(which))
    cpu.SetRegisterUnsafe(1, rv(value))
    cpu.SetRegisterUnsafe(2, rv(POT_CTX))
    for r, v in enumerate(args or ()):   # r0-r3 in place of (which, value, context)
        cpu.SetRegisterUnsafe(r, rv(v))
    cpu.SetRegisterUnsafe(14, rv(back | 1))
    cpu.PC = rv(thunk & ~1)
    for _ in range(budget_ms // 5):
        server.tick(5)
        if done:
            break
    cpu.RemoveHooksAt(back)
    return {"which": which, "value": value, "from_pc": "%08x" % back, "returned_ms": done[0] if done else None}


def inject_pot(machine, server, which, value, budget_ms=200):
    return _inject_panel_event(machine, server, POT_THUNK, which, value, budget_ms)


def run_dsp_capture(machine, trace_path, summary_path, boot_ms=6000, scenario=None, raw_path=None):
    if isinstance(scenario, str):
        scenario = SCENARIOS[scenario]()
    recorder = machine["sysbus.spi2.spi2Idle"]
    recorder.StartTrace(trace_path)
    if raw_path:
        recorder.StartRawTrace(raw_path)   # the stand-in's byte trace, in the recorder's format
    summary = {"boot_ms": boot_ms, "steps": [], "error": None}
    server = LiveRhythmUsbServer(machine)
    try:
        recorder.Mark("boot")
        # --knob UNIT:RANK=START[,AFTER]: hold a panel ADC input at START from power-on and move it to AFTER once the
        # boot is done, as a hand on the knob would: the firmware only sends a knob event on a change after its start-up
        adc_levels = globals().get("ADC_LEVELS", [])
        for unit, rank, start, after in adc_levels:
            machine["sysbus.panelAdc"].SetLevel(unit, rank, start)
        # --hit: count the main chip's executions of these addresses, with the first time (ms)
        hits = {}
        win, hit_r0, hit_code = (globals().get(k) for k in ("HIT_WINDOW", "HIT_R0", "HIT_CODE"))
        def _hit_hook(addr):
            def hook(cpu, pc):
                if hit_r0 is not None and int(cpu.GetRegisterUnsafe(0).RawValue) != hit_r0:   # --hit-r0
                    return
                if hit_code is not None:   # --hit-code: r1 names a {size, ptr} buffer whose first byte is the code
                    d = int(cpu.GetRegisterUnsafe(1).RawValue)
                    if machine.SystemBus.ReadByte(machine.SystemBus.ReadDoubleWord(d + 4)) != hit_code:
                        return
                h = hits.setdefault("%08x" % addr, [0, server.ms, [], {}])
                h[0] += 1
                lr = "%08x" % int(cpu.GetRegisterUnsafe(14).RawValue)
                c = h[3].setdefault(lr, [0, server.ms]); c[0] += 1   # hits per return address (the caller), first ms
                # r0..r3 and lr at the first hits, with the time (ms), and the stack's code addresses
                first = not win and len(h[2]) < 8
                if first or (win and win[0] <= server.ms <= win[1] and len(h[2]) < 24):   # --hit-window: those in the window
                    sp = int(cpu.GetRegisterUnsafe(13).RawValue)
                    bus = machine.SystemBus
                    stack = [bus.ReadDoubleWord(sp + 4 * i) for i in range(48)]
                    h[2].append([server.ms] + ["%08x" % int(cpu.GetRegisterUnsafe(r).RawValue) for r in (0, 1, 2, 3, 14)] +
                                ["s%08x" % w for w in stack if 0x08010000 <= w < 0x08080000 and w & 1])
                    r0 = int(cpu.GetRegisterUnsafe(0).RawValue)
                    r1 = int(cpu.GetRegisterUnsafe(1).RawValue)
                    if win and 0x20000000 <= r1 < 0x20080000:   # --hit-window: the {size, ptr} buffer r1 names, 8 words
                        ptr = bus.ReadDoubleWord(r1 + 4)
                        buf = [bus.ReadDoubleWord(ptr + 4 * i) for i in range(8)] if 0x20000000 <= ptr < 0x20080000 else []
                        h[2][-1].append(["d%08x" % bus.ReadDoubleWord(r1)] + ["b%08x" % w for w in buf])
                    if 0x20000000 <= r0 < 0x20080000 and len(h[2]) <= 2:   # the object r0 points at: 24 words
                        h[2][-1].append(["m%08x" % bus.ReadDoubleWord(r0 + 4 * i) for i in range(24)])
            return hook
        # --watch-write ADDR: each write to these words, with the time, value, PC, LR and the stack's code addresses
        watches = globals().get("WATCH_ADDR", [])
        if watches:
            from Antmicro.Renode.Peripherals.Bus import SysbusAccessWidth, Access
            wlog = summary.setdefault("watch", [])

            def _whook(c, address, width, value):
                if len(wlog) < 80:
                    cc = machine["sysbus.cpu"]
                    sp = int(cc.GetRegisterUnsafe(13).RawValue)
                    st = [machine.SystemBus.ReadDoubleWord(sp + 4 * i) for i in range(64)]
                    wlog.append([server.ms, "%08x" % int(address), str(width), "%x" % int(value), "%08x" % int(cc.PC.RawValue),
                                 "%08x" % int(cc.GetRegisterUnsafe(14).RawValue)] +
                                ["s%08x" % w for w in st if 0x08010000 <= w < 0x08080000 and w & 1])
            for wa in watches:
                for wd in (SysbusAccessWidth.DoubleWord, SysbusAccessWidth.Byte, SysbusAccessWidth.Word):
                    machine.SystemBus.AddWatchpointHook(wa, wd, Access.Write, _whook)
        # --skip ADDR: return from the function at once (Thumb: back to LR), to test whether it causes something
        skips = {}

        def _skip_hook(addr):
            def hook(cpu, pc):
                from Antmicro.Renode.Peripherals.CPU import RegisterValue
                skips["%08x" % addr] = skips.get("%08x" % addr, 0) + 1
                cpu.PC = RegisterValue.Create(int(cpu.GetRegisterUnsafe(14).RawValue) & ~1, 32)
            return hook
        for addr in globals().get("SKIP_ADDRS", []):
            machine["sysbus.cpu"].AddHook(addr, _skip_hook(addr))
        summary["skips"] = skips
        for addr in globals().get("HIT_ADDRS", []):
            machine["sysbus.cpu"].AddHook(addr, _hit_hook(addr))
        summary["hits"] = hits
        # The main chip's PC every 10 ms of the boot (with SPI2's byte count): where it waits when SPI2 goes quiet
        cpu, pcs = machine["sysbus.cpu"], []
        for _ in range(max(1, boot_ms // 10)):
            server.tick(10)
            pcs.append([server.ms, "%08x" % int(cpu.PC.RawValue), int(recorder.BytesTransferred)] +
                       ["%04x" % machine.SystemBus.ReadWord(a) for a, n in globals().get("PEEK_ADDRS", []) if n == 2] +
                       ["%08x" % machine.SystemBus.ReadDoubleWord(a) for a, n in globals().get("PEEK_ADDRS", []) if n == 4])
        summary["boot_pcs"] = pcs
        # --peek ADDR:N: N bytes of main-chip memory at the end of the boot, as hex
        for addr, n in globals().get("PEEK_ADDRS", []):
            summary.setdefault("peek", {})["%08x" % addr] = "".join(
                "%02x" % machine.SystemBus.ReadByte(addr + i) for i in range(n))
        for unit, rank, start, after in adc_levels:
            if after is not None:
                recorder.Mark("knob %d:%d=%d" % (unit, rank, after))
                machine["sysbus.panelAdc"].SetLevel(unit, rank, after)
        if any(after is not None for _, _, _, after in adc_levels):
            server.tick(300)
        # --pot WHICH=VALUE (diagnosis): call the stock pot event thunk once each, from where the CPU stands after the boot
        # (normally the idle loop), as the panel would after a pot moved; the caller-saved registers come back on return
        for which, value in globals().get("POT_EVENTS", []):
            recorder.Mark("pot %d=%d" % (which, value))
            summary.setdefault("pots", []).append(inject_pot(machine, server, which, value))
        recorder.Mark("usb enumerate")
        summary["enum"] = server.enumerate_midi()
        server.pump(50, 5)
        for marker, kind, arg in (scenario or default_scenario()):
            recorder.Mark(marker)
            before = recorder.BytesTransferred
            if kind == "tick":
                packets = server.pump(int(arg), 5)
            elif kind == "panel":
                # arg = (switches, hold_ms): [[scan position, bit], ...] held for hold_ms, then released.
                keys = machine["sysbus.spi4.panelKeys"]
                switches, hold_ms = arg
                for position, bit in switches:
                    keys.Press(position, bit)
                try:
                    packets = server.pump(int(hold_ms), 5)
                finally:
                    for position, bit in switches:
                        keys.Release(position, bit)
                packets.extend(server.pump(50, 5))
            elif kind == "pad":
                # arg = (pads, hold_ms): [[pad 0-31, velocity 1-255], ...] struck, held for hold_ms, then released.
                pads, hold_ms = arg
                for pad, value in pads:
                    summary.setdefault("pads", []).append(inject_pad(machine, server, pad, value))
                try:
                    packets = server.pump(int(hold_ms), 5)
                finally:
                    for pad, _ in pads:
                        summary.setdefault("pads", []).append(inject_pad(machine, server, pad, 0))
                packets.extend(server.pump(50, 5))
            elif kind == "padadc":
                # arg = (pads, hold_ms): [[pad 0-31, 12-bit level], ...] held at the panel ADC (RhythmPanelADC.SetPad), then released.
                adc = machine["sysbus.panelAdc"]
                pads, hold_ms = arg
                for pad, level in pads:
                    adc.SetPad(pad, level)
                try:
                    packets = server.pump(int(hold_ms), 5)
                finally:
                    for pad, _ in pads:
                        adc.SetPad(pad, -1)
                packets.extend(server.pump(50, 5))
            elif kind == "adc":
                # arg = (inputs, hold_ms): [[unit, rank, 12-bit level], ...] held for hold_ms, then midscale again.
                adc = machine["sysbus.panelAdc"]
                inputs, hold_ms = arg
                for unit, rank, level in inputs:
                    adc.SetLevel(unit, rank, level)
                try:
                    packets = server.pump(int(hold_ms), 5)
                finally:
                    adc.ClearLevels()
                packets.extend(server.pump(50, 5))
                summary.setdefault("adc_ranks", int(adc.Ranks))
            else:
                packets = server.send_midi_packets(arg, 20, 5)
            summary["steps"].append({"marker": marker, "spi2_bytes": int(recorder.BytesTransferred - before),
                                     "usb_in": packets})
    except Exception as exc:
        summary["error"] = str(exc)
    finally:
        recorder.Mark("end")
        summary.update({"ms": server.ms, "spi2_bytes": int(recorder.BytesTransferred),
                        "spi2_recorded": int(recorder.Recorded), "status_query_matches": int(recorder.StatusQueryMatches),
                        "transmissions": int(recorder.Transmissions)})
        recorder.StopTrace()
        with open(summary_path, "w") as handle:
            handle.write(json.dumps(summary, indent=1, sort_keys=True))
        print("DSP_TRACE_DONE " + json.dumps({k: summary[k] for k in ("ms", "spi2_bytes", "error")}))
    return summary
