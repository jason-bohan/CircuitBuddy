"""Walk every FM-1 page and Buddy Grid view on the test hub, with a screenshot and a log for each
(docs/LINKED_ROUTE_TESTS.md, "Walk-through on the test hub").

The rig is the test hub (tests/linked/chain.py with hub=True): the FM-1 host simulator holds ENV and
hosts the Rhythm stand-in, which runs the shipped Buddy Grid module, and no bridge runs. Each step
presses what a player would press, then keeps:

- the FM-1 screen (the host's own PNG) and the Rhythm's 32 pads (drawn from the module's LEDs)
- every message that crossed the hub during the step, both ways, named as Chain.hub_log_text names them
- the FM-1 state that changed (cb_page, overlays, focus, ...), the notes the module played on the Rhythm,
  and Buddy Grid's status words
- what each unit played: the FM-1's own output (the host's WAV) and the Rhythm's, from a sample
  player that plays each track's pack sample for the notes and CCs that reached the Rhythm
  (tools/rhythm_voice.py, a stand-in for its sound chip)
- a verdict: "ok" for checked steps that passed; "known gap" for an asserted failure with a roadmap
  item; "finding" for a new failure; "not checked" when a step has no outcome assertion

    python tests/linked/hub_walkthrough.py --out build/hub-walkthrough        # index.html, walkthrough.log
    python tests/linked/hub_walkthrough.py --steps-json web/hub-walkthrough-steps.json
    python tests/linked/hub_walkthrough.py --compare real.log --out build/hub-walkthrough
    python tests/linked/hub_walkthrough.py --rhythm-recording build/rhythm-renode/n8-link.wav --only grid-kit-keys

--rhythm-recording plays a recording of the emulated sound chip (tools/rhythm-renode/dsp_live_wav.py --out) for the
Rhythm instead of the sample player; it sounds right only for the MIDI it was recorded from. It is a listening
reference, never a current-step Rhythm audio check.

--steps-json writes the step list the listen-only page (web/hub-listen.html) follows, so a log taken
from the real units has the same step names. --compare reads such a log and shows, per step, which
messages the real units sent that the simulation did not, and the other way round.

Needs unicorn (pip) and a C compiler; it builds its own FM-1 host with the hub patch.
"""
import argparse
import html
import itertools
import json
import re
import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from chain import BUTTONS, Chain, build_serve_host, hub_label  # noqa: E402
from rhythm_standin import RhythmStandin  # noqa: E402
from rhythm_voice import RATE, NativeSequencer, RecordedVoices, RhythmVoices, read_wav, wav_bytes  # noqa: E402
from rhythm_voice import peak_db as pcm_peak_db  # noqa: E402

# Rhythm buttons as Buddy Grid numbers them (rhythm-companion/grid.c; 0-7 are the numbers)
SAMPLE, NOTE, VELOCITY, PATTERN_SETTINGS, PATTERNS, MIXER = 8, 9, 10, 12, 13, 14
REC, PLAY, DOWN, UP = 16, 17, 19, 20
RHYTHM_BUTTONS = {SAMPLE: "Sample", NOTE: "Note", VELOCITY: "Velocity", PATTERN_SETTINGS: "Pattern Settings",
                  PATTERNS: "Patterns", MIXER: "Mixer", REC: "Record", PLAY: "Play", DOWN: "Down", UP: "Up",
                  **{n: str(n + 1) for n in range(8)}}
# FM-1 pages (firmware/app.c enum cb_page)
PAGES = {0: "Synth (HOME)", 1: "Chorus (FX)", 2: "Packs", 3: "Files", 4: "Wave", 5: "Slice", 6: "Resample",
         7: "Overview", 8: "Drum", 9: "Engines", 10: "Roll", 11: "Finger Drums", 12: "Choose engine",
         13: "Bass", 14: "Chord", 15: "FM", 16: "Organ", 17: "Formant", 18: "Buddy Play"}
CB_SYNTH, CB_FX, CB_PACKS, CB_FILES, CB_WAVE, CB_SLICE, CB_RESAMPLE = 0, 1, 2, 3, 4, 5, 6
CB_DRUM, CB_ROLL, CB_KIT, CB_SLOT, CB_BASS = 8, 10, 11, 12, 13
CB_ENGINES, CB_CHORD, CB_FM, CB_ORGAN, CB_FORMANT, CB_BUDDY_PLAY = 9, 14, 15, 16, 17, 18
# FM-1 state kept for every step: what changed is logged
STATE = ["cb_page", "slot_number", "slot_kind", "hub_focus", "direct_slot", "direct_view", "mixer_open",
         "mixer_selected", "mixer_ink2", "cb_arp_open", "cb_arp_mode", "vz_open", "packs_overlay", "module_overlay",
         "take_phase", "cb_track_fx", "cb_record_lamp", "cb_knob_page", "cb_roll_page", "cb_roll_base", "dock_kit_held",
         "kit_active", "track_two_picker", "cb_take_count", "card_writes", "formant_morph", "bp_ready"]
SILENT_DB = -70      # quieter than this, the FM-1 played nothing (its WAV is not kept)
# A tiny card: project 5 in pack 7 with a Kick and a Snare (tests/linked/test_kit_chain.py's fixture)
CARD = {"name": "Walk Kit", "slots": [0, 1, 0, 0, 0, 0, 0, 0],
        "samples": [{"id": 0, "name": "Kick.wav", "pcm": [int(20000 * (1 - i / 600)) * (1 if i % 18 < 9 else -1)
                                                          for i in range(600)]},
                    {"id": 1, "name": "Snare.wav", "pcm": [(i * 7919) % 4000 - 2000 for i in range(300)]}]}
# The project's native pattern, as the Rhythm loads it: Kick (Track 1) on the beats, Snare (Track 2)
# on 2 and 4. The Rhythm's own sequencer plays it on Play; Buddy Grid reads and lights it.
HIT = bytes([72, 1, 100, 7, 0])      # rhythm-companion/grid.c write_step: a drum hit
NATIVE = {0: b"".join(HIT if s % 4 == 0 else bytes(5) for s in range(32)),
          1: b"".join(HIT if s % 8 == 4 else bytes(5) for s in range(32))}


# --- the steps -------------------------------------------------------------------------------
# Each step: id, the group it belongs to, what a player does (words for the listen-only page), the
# actions, the FM-1 values it should leave, and, where the hub can't do it yet, the bridge-only job
# it waits on (the hub roadmap's item number). Steps run in order on one rig, as a player would.
# sound=True/False: the FM-1's output is heard or silent; rsound the same for the Rhythm's player.
# expect_sent: hex prefixes of MIDI words that must cross the hub during the step (either way).
def rhythm_tap(*buttons):
    return [("rtap", b) for b in buttons]


def rhythm_hold(button, *taps):
    return [("rdown", button), ("wait", 450), *[("rtap", t) for t in taps], ("rup", button)]


def pad(index, ms=80):
    return [("pad", index), ("wait", ms), ("padup", index)]


def fm1_tap(*names):
    return [("ftap", n) for n in names]


def fm1_hold(name, ms=900):
    return [("fdown", name), ("wait", ms), ("fup", name)]


STEPS = [
    # --- Buddy Grid views, driven from the Rhythm
    dict(id="grid-boot", group="Buddy Grid", do="Load the project with Buddy Grid running; touch nothing.",
         act=[("wait", 300)], expect={"direct_connected": 1}),
    dict(id="grid-sample-kit", group="Buddy Grid", do="Rhythm: tap Sample, then 1 (the drum kit).",
         act=rhythm_tap(SAMPLE, 0), expect={"cb_page": CB_DRUM}),
    dict(id="grid-kit-pad", group="Buddy Grid", do="Rhythm: tap the Snare row's first pad (pad 9).",
         act=pad(8) + [("wait", 1200)], expect={"cb_page": CB_DRUM, "direct_slot": 1}, rsound=True),
    dict(id="grid-finger-drums", group="Buddy Grid",
         do="Rhythm: hold kit pad 21 (Track 1's finger drum), then pad 22 with it; let go.",
         act=[("pad", 20), ("wait", 120), ("pad", 21), ("wait", 120), ("padup", 20), ("padup", 21), ("wait", 200)],
         expect={"cb_page": CB_KIT}, rsound=True),
    dict(id="grid-sample-wts", group="Buddy Grid", do="Rhythm: tap Sample, then 2 (Track 2, WTS).",
         act=rhythm_tap(SAMPLE, 1), expect={"cb_page": CB_SYNTH}),
    dict(id="grid-wts-keys", group="Buddy Grid", do="Rhythm: play pads 25 and 29 (C and E) on the Track 2 keyboard.",
         act=pad(24, 150) + pad(28, 150), sound=True),
    dict(id="grid-wts-note", group="Buddy Grid", do="Rhythm: tap Note (the Note grid).",
         act=rhythm_tap(NOTE), expect={"cb_page": CB_ROLL}),
    dict(id="grid-wts-draw", group="Buddy Grid", do="Rhythm: tap pad 1 (step 1, top pitch).",
         act=pad(0), expect={"hub_part_notes": 1}),
    dict(id="grid-wts-page2", group="Buddy Grid", do="Rhythm: tap 2 (steps 9-16).",
         act=rhythm_tap(1), expect={"cb_roll_page": 1}),
    dict(id="grid-wts-up", group="Buddy Grid", do="Rhythm: tap Up (the pitch window up four).",
         act=rhythm_tap(UP), expect={"cb_roll_base": 64}),
    dict(id="grid-wts-down", group="Buddy Grid", do="Rhythm: tap Down, then 1 (back to steps 1-8).",
         act=rhythm_tap(DOWN, 0), expect={"cb_roll_page": 0}),
    dict(id="grid-view-lock", group="Buddy Grid", do="Rhythm: tap Patterns (View Lock on), then again (off).",
         act=rhythm_tap(PATTERNS) + [("wait", 100)] + rhythm_tap(PATTERNS),
         expect={"cb_page": CB_ROLL}, expect_sent=["ad 6b 01", "ad 6b 00"]),
    dict(id="grid-velocity", group="Buddy Grid", do="Rhythm: tap Velocity, then tap Note to go back.",
         act=rhythm_tap(VELOCITY) + [("wait", 100)] + rhythm_tap(NOTE),
         expect={"cb_page": CB_ROLL, "cb_roll_base": 62}),   # Buddy Grid re-centres the window on Note
    dict(id="grid-engine-3", group="Buddy Grid", do="Rhythm: tap Sample, then 3 (an empty engine slot).",
         act=rhythm_tap(SAMPLE, 2), expect={"cb_page": CB_SLOT, "slot_number": 2}),
    dict(id="grid-engine-pick", group="Buddy Grid", do="FM-1: turn SELECT two steps right, press SEL (Bass).",
         act=[("turn", "SELECT", 2), ("wait", 100)] + fm1_tap("SEL"), expect={"cb_page": CB_BASS}),
    dict(id="grid-engine-3-keys", group="Buddy Grid", do="Rhythm: play pads 25 and 32 on Track 3's keyboard.",
         act=pad(24, 150) + pad(31, 150), sound=True),
    dict(id="grid-engine-3-note", group="Buddy Grid", do="Rhythm: tap Note (Track 3's Note grid).",
         act=rhythm_tap(NOTE), expect={"cb_page": CB_ROLL}),
    dict(id="grid-engine-3-draw", group="Buddy Grid", do="Rhythm: tap pads 1 and 5 (steps 1 and 5, top pitch).",
         act=pad(0, 80) + pad(4, 80), expect={"cb_page": CB_ROLL, "hub_part_notes": 3}),
    dict(id="grid-engine-3-save", group="Buddy Grid", do="FM-1: press SAVE (Track 3's part goes to a file on the card).",
         act=fm1_tap("SAVE") + [("wait", 2500)], expect={"card_writes": 1}),
    dict(id="grid-engine-3-rec", group="Buddy Grid", do="FM-1: tap REC (Track 3's part arms).",
         act=fm1_tap("REC"), expect={"hub_part_rec": 1, "cb_record_lamp": 1}),
    dict(id="grid-engine-3-rec-off", group="Buddy Grid", do="FM-1: tap REC again (the part stops waiting to record).",
         act=fm1_tap("REC"), expect={"hub_part_rec": 4, "cb_record_lamp": 0}),
    dict(id="grid-engine-5-chord", group="Buddy Grid",
         do="Rhythm: tap Sample, 5; FM-1: turn SELECT three steps right, press SEL (Chord).",
         act=rhythm_tap(SAMPLE, 4) + [("turn", "SELECT", 3), ("wait", 100)] + fm1_tap("SEL"),
         expect={"cb_page": CB_CHORD, "slot_number": 4}),
    dict(id="grid-chord-keys", group="Buddy Grid", do="Rhythm: play pad 25 (one key, one chord).",
         act=pad(24, 200), sound=True),
    dict(id="grid-chord-page2", group="Buddy Grid", do="FM-1: turn SELECT one step right (knob page 2).",
         act=[("turn", "SELECT", 1), ("wait", 100)], expect={"cb_page": CB_CHORD}),
    dict(id="grid-engine-6-fm", group="Buddy Grid",
         do="Rhythm: tap Sample, 6; FM-1: turn SELECT four steps right, press SEL (FM).",
         act=rhythm_tap(SAMPLE, 5) + [("turn", "SELECT", 4), ("wait", 100)] + fm1_tap("SEL"),
         expect={"cb_page": CB_FM, "slot_number": 5}),
    dict(id="grid-fm-keys", group="Buddy Grid", do="Rhythm: play pads 25 and 29.", act=pad(24, 150) + pad(28, 150),
         sound=True),
    dict(id="grid-engine-7-organ", group="Buddy Grid",
         do="Rhythm: tap Sample, 7; FM-1: turn SELECT five steps right, press SEL (Organ).",
         act=rhythm_tap(SAMPLE, 6) + [("turn", "SELECT", 5), ("wait", 100)] + fm1_tap("SEL"),
         expect={"cb_page": CB_ORGAN, "slot_number": 6}),
    dict(id="grid-organ-keys", group="Buddy Grid", do="Rhythm: hold pads 25 and 29 together.",
         act=[("pad", 24), ("pad", 28), ("wait", 300), ("padup", 24), ("padup", 28)], sound=True),
    dict(id="grid-engine-8", group="Buddy Grid", do="Rhythm: tap Sample, 8 (Track 8, no engine yet).",
         act=rhythm_tap(SAMPLE, 7), expect={"cb_page": CB_SLOT, "slot_number": 7}),
    dict(id="grid-engine-8-back", group="Buddy Grid", do="FM-1: tap SEQ (leave Choose engine).",
         act=fm1_tap("SEQ"), expect={"cb_page": CB_SYNTH}),
    dict(id="grid-engine-hold-4", group="Buddy Grid",
         do="Rhythm: tap Sample, hold 4, tap Up once, let go (Resample on Track 4).",
         act=rhythm_tap(SAMPLE) + [("rdown", 3), ("wait", 450), ("rtap", UP), ("wait", 80), ("rup", 3),
                                   ("wait", 200)],
         expect={"slot_number": 3, "slot_kind": 3}),
    dict(id="grid-kit-pick", group="Buddy Grid",
         do="Rhythm: tap Sample, hold 8, tap Down once, let go (Drum Kit on Track 8).",
         act=rhythm_tap(SAMPLE) + [("rdown", 7), ("wait", 450), ("rtap", DOWN), ("wait", 80), ("rup", 7),
                                   ("wait", 600)],
         expect={"slot_number": 7, "slot_kind": 1, "track_kind8": 1, "cb_page": CB_KIT}),
    dict(id="grid-kit-keys", group="Buddy Grid", do="Rhythm: play pads 25 and 26 (Track 8's Drum Kit plays the Rhythm's Tracks 1 and 3).",
         act=pad(24, 150) + pad(25, 150), rsound=True),
    dict(id="grid-track2-hold", group="Buddy Grid", do="Rhythm: tap Sample, hold 2 (the Track 2 engine switch).",
         act=rhythm_tap(SAMPLE) + rhythm_hold(1), expect={"track_two_picker": 1}),
    dict(id="grid-track2-bass", group="Buddy Grid", do="FM-1: turn SELECT to Bass, tap SEL (Track 2 is the Bass).",
         act=[("turn", "SELECT", 1), ("wait", 100)] + fm1_tap("SEL"), expect={"track_two_bass": 1, "track_two_picker": 0}),
    dict(id="grid-track2-wts", group="Buddy Grid", do="Rhythm: hold 2; FM-1: turn SELECT back, tap SEL (Track 2 is WTS again).",
         act=rhythm_hold(1) + [("turn", "SELECT", -1), ("wait", 100)] + fm1_tap("SEL"), expect={"track_two_bass": 0}),
    dict(id="grid-mixer", group="Buddy Grid", do="Rhythm: tap Mixer (Buddy Grid's Mixer).",
         act=rhythm_tap(MIXER), expect={"mixer_open": 1}),
    dict(id="grid-mixer-number", group="Buddy Grid", do="Rhythm: hold Mixer, tap 3, let go (Track 3's colour).",
         act=rhythm_hold(MIXER, 2), expect={"mixer_ink2": 3}),
    dict(id="grid-mixer-close", group="Buddy Grid", do="Rhythm: tap Mixer again (close it).",
         act=rhythm_tap(MIXER), expect={"mixer_open": 0}),
    dict(id="grid-mixer-arp", group="Buddy Grid", do="Rhythm: tap Sample, 3; hold Mixer and tap Note (ARP).",
         act=rhythm_tap(SAMPLE, 2) + rhythm_hold(MIXER, NOTE), expect={"cb_arp_open": 1}),
    dict(id="grid-arp-close", group="Buddy Grid", do="FM-1: tap ARP (close the arpeggiator).",
         act=fm1_tap("ARP"), expect={"cb_arp_open": 0}),
    dict(id="grid-layout", group="Buddy Grid", do="Rhythm: tap Sample, 1, then Pattern Settings (kit layout).",
         act=rhythm_tap(SAMPLE, 0, PATTERN_SETTINGS), expect={"cb_page": CB_KIT}),
    dict(id="grid-layout-leave", group="Buddy Grid", do="Rhythm: tap Pattern Settings again (leave the layout).",
         act=rhythm_tap(PATTERN_SETTINGS), expect={"cb_page": CB_KIT}, expect_sent=["af 38"]),
    dict(id="grid-rec-replace", group="Buddy Grid", do="Rhythm: hold Record, tap 8 (Replace), let go.",
         act=rhythm_hold(REC, 7), expect={"kit_flags": ["mask", 4, 4]}),
    dict(id="grid-rec-overdub", group="Buddy Grid", do="Rhythm: hold Record, tap 7 (Overdub), let go.",
         act=rhythm_hold(REC, 6), expect={"kit_flags": ["mask", 4, 0]}),
    dict(id="grid-play", group="Buddy Grid",
         do="Rhythm: press Play; let one bar run (Track 2's note and Track 3's part play).",
         act=[("start",), ("wait", 2100)], sound=True, expect={"hub_part_plays": ["gt", 2]}),
    dict(id="grid-cue-fill", group="Buddy Grid", do="Rhythm: hold Patterns, tap pad 2 (cue Fill), let go.",
         act=[("rdown", PATTERNS), ("wait", 100)] + pad(1) + [("rup", PATTERNS), ("wait", 2100)],
         expect={"hub_part_section": 2}),
    dict(id="grid-stop", group="Buddy Grid", do="Rhythm: press Stop.", act=[("stop",), ("wait", 200)],
         expect={"kit_flags": 0, "vz_status": 0}),
    # Buddy Grid hears the Rhythm's Play/Stop button, not the clock's Stop, so the double tap goes
    # through the panel (as test_hub_controls_chain does); the FM-1 then sends CC 123 on all 16.
    dict(id="grid-panic", group="Buddy Grid", do="Rhythm: press Stop twice quickly (panic).",
         act=[("rtap", PLAY), ("wait", 100), ("rtap", PLAY), ("wait", 300)], expect_cc123=True),
    # --- FM-1 pages, driven from the FM-1 panel
    dict(id="fm1-home", group="FM-1", do="FM-1: tap HOME.", act=fm1_tap("HOME"), expect={"cb_page": CB_SYNTH}),
    dict(id="fm1-engines", group="FM-1", do="FM-1: turn SELECT one step right (Choose an engine).",
         act=[("turn", "SELECT", 1), ("wait", 100)], expect={"cb_page": CB_ENGINES}),
    dict(id="fm1-engines-back", group="FM-1", do="FM-1: tap SEQ (back).", act=fm1_tap("SEQ"),
         expect={"cb_page": CB_SYNTH}),
    dict(id="fm1-fx", group="FM-1", do="FM-1: tap FX (Track FX).", act=fm1_tap("FX"),
         expect={"cb_track_fx": ["ne", 0]}),
    dict(id="fm1-fx-close", group="FM-1", do="FM-1: tap FX again (close it).", act=fm1_tap("FX"),
         expect={"cb_track_fx": 0, "cb_page": CB_SYNTH}),
    dict(id="fm1-env", group="FM-1", do="FM-1: tap ENV.", act=fm1_tap("ENV"),
         expect={"cb_page": CB_SYNTH}),   # a short tap; holding 1.2 s switches USB host mode
    dict(id="fm1-visualizer", group="FM-1", do="FM-1: hold LFO (the Visualizer).", act=fm1_hold("LFO"),
         expect={"vz_open": 1}),
    dict(id="fm1-visualizer-close", group="FM-1", do="FM-1: tap LFO (close it).", act=fm1_tap("LFO"),
         expect={"vz_open": 0}),
    dict(id="fm1-mixer", group="FM-1", do="FM-1: tap GLO (the Mixer).", act=fm1_tap("GLO"),
         expect={"mixer_open": 1}),
    dict(id="fm1-mixer-turn", group="FM-1", do="FM-1: turn SELECT two steps right (next track).",
         act=[("turn", "SELECT", 2), ("wait", 100)], expect={"mixer_selected": 3}),
    dict(id="fm1-mixer-close", group="FM-1", do="FM-1: tap GLO (close it).", act=fm1_tap("GLO"),
         expect={"mixer_open": 0}),
    dict(id="fm1-settings", group="FM-1", do="FM-1: hold GLO (Settings).", act=fm1_hold("GLO"),
         expect={"mixer_open": 2}),
    dict(id="fm1-settings-home", group="FM-1", do="FM-1: tap HOME.", act=fm1_tap("HOME"),
         expect={"cb_page": CB_SYNTH}),
    dict(id="fm1-arp", group="FM-1", do="Rhythm: tap Sample, 2 (Track 2 in focus); FM-1: tap ARP.",
         act=rhythm_tap(SAMPLE, 1) + fm1_tap("ARP"), expect={"cb_arp_open": 1}),
    dict(id="fm1-arp-up", group="FM-1", do="FM-1: turn SELECT one step right (Up).",
         act=[("turn", "SELECT", 1), ("wait", 100)], expect={"cb_arp_mode": 1}),
    dict(id="fm1-arp-off", group="FM-1", do="FM-1: turn SELECT one step left (Off), tap ARP.",
         act=[("turn", "SELECT", -1), ("wait", 100)] + fm1_tap("ARP"), expect={"cb_arp_open": 0}),
    dict(id="fm1-edit", group="FM-1", do="FM-1: tap EDIT (Packs).", act=fm1_tap("EDIT") + [("wait", 600)],
         expect={"cb_page": CB_PACKS, "cb_rows": 1}),
    dict(id="fm1-pack-open", group="FM-1", do="FM-1: press SEL (open the pack: its samples).",
         act=fm1_tap("SEL") + [("wait", 800)], expect={"cb_page": CB_FILES, "cb_rows": ["gt", 0]}),
    dict(id="fm1-sample-load", group="FM-1", do="FM-1: press SEL (load the sample into the sampler).",
         act=fm1_tap("SEL") + [("wait", 1500)], expect={"cb_page": CB_WAVE, "cb_count": 327}),   # 600 frames at 44.1 kHz, at 24 kHz
    dict(id="fm1-edit-back", group="FM-1", do="FM-1: tap SEQ (back), then HOME.", act=fm1_tap("SEQ", "HOME"),
         expect={"cb_page": CB_SYNTH}),
    dict(id="fm1-seq", group="FM-1", do="FM-1: tap SEQ.", act=fm1_tap("SEQ"),
         expect={"cb_page": CB_SYNTH}),   # AF 110 nearby is Buddy Grid's own kit-bar report, not SEQ
    dict(id="fm1-keys", group="FM-1", do="FM-1: play keys C and G (WTS on Track 2).",
         act=[("key", 7, 100), ("wait", 200), ("key", 7, 0), ("key", 14, 100), ("wait", 200), ("key", 14, 0)],
         sound=True),
    dict(id="fm1-octave", group="FM-1", do="FM-1: tap OCT+, then OCT-.", act=fm1_tap("OCT+", "OCT-"),
         expect={"cb_octave": 2}),
    dict(id="fm1-rec", group="FM-1", do="FM-1: tap REC, then REC again.", act=fm1_tap("REC") + fm1_tap("REC"),
         expect={"hub_part_rec": 4}),
    dict(id="fm1-save", group="FM-1", do="FM-1: tap SAVE (Track 2's WTS: every part to the card), then HOME.",
         act=fm1_tap("SAVE") + [("wait", 2500)] + fm1_tap("HOME"), expect={"card_writes": 2}),
    dict(id="fm1-play", group="FM-1", do="FM-1: tap PLAY, wait a bar, tap PLAY.",
         act=fm1_tap("PLAY") + [("wait", 2000)] + fm1_tap("PLAY"),
         expect={"cb_page": CB_SYNTH}, expect_sent=["fa", "fc"]),
    dict(id="fm1-resample", group="FM-1", do="FM-1: tap HOME, turn SELECT two steps right, press SEL (Resample).",
         act=fm1_tap("HOME") + [("turn", "SELECT", 2), ("wait", 100)] + fm1_tap("SEL"),
         expect={"cb_page": CB_RESAMPLE}),
    dict(id="fm1-resample-rec", group="FM-1", do="FM-1: tap REC, play C then E, tap REC (a take of the mix).",
         act=fm1_tap("REC") + [("key", 7, 100), ("wait", 300), ("key", 7, 0), ("key", 11, 100), ("wait", 300),
                               ("key", 11, 0)] + fm1_tap("REC"),
         expect={"cb_take_count": ["gt", 0]}, sound=True),
    dict(id="fm1-resample-hear", group="FM-1", do="FM-1: tap PLAY (hear the take).",
         act=fm1_tap("PLAY") + [("wait", 600)], sound=True),
    dict(id="fm1-resample-save", group="FM-1", do="FM-1: tap SAVE (choose where on the Rhythm card).",
         act=fm1_tap("SAVE") + [("wait", 600)], expect={"take_phase": 2}),
    dict(id="fm1-resample-write", group="FM-1", do="FM-1: tap SAVE again (write the take to the card).",
         act=fm1_tap("SAVE") + [("wait", 6000)], expect={"take_phase": 0, "card_writes": 3}),
    dict(id="fm1-wave", group="FM-1", do="FM-1: press SEL (use the take: the Sample page).",
         act=fm1_tap("SEL"), expect={"cb_page": CB_WAVE}),
    dict(id="fm1-wave-keys", group="FM-1", do="FM-1: play key C (the whole take).",
         act=[("key", 7, 100), ("wait", 250), ("key", 7, 0)], sound=True),
    dict(id="fm1-slice", group="FM-1", do="FM-1: press SEL (16 slices).", act=fm1_tap("SEL"),
         expect={"cb_page": CB_SLICE}),
    dict(id="fm1-slice-keys", group="FM-1", do="FM-1: play keys C and D (two slices).",
         act=[("key", 7, 100), ("wait", 200), ("key", 7, 0), ("key", 9, 100), ("wait", 200), ("key", 9, 0)],
         sound=True),
    dict(id="fm1-slice-back", group="FM-1", do="FM-1: tap SEQ (back to the whole take).", act=fm1_tap("SEQ"),
         expect={"cb_page": CB_WAVE}),
    dict(id="fm1-bass", group="FM-1", do="Rhythm: tap Sample, 3 (Bass); FM-1: turn SELECT right twice.",
         act=rhythm_tap(SAMPLE, 2) + [("turn", "SELECT", 2), ("wait", 100)], expect={"cb_page": CB_BASS, "bass_accent": 96, "bass_drive": 24}),
    dict(id="fm1-bass-knobs", group="FM-1", do="FM-1: turn K1 and K2 three steps each.",
         act=[("turn", "K1", 3), ("turn", "K2", 3), ("wait", 150)],
         expect={"bass_accent": 99, "bass_drive": 27}),
    dict(id="fm1-bass-keys", group="FM-1", do="FM-1: play key C on Bass (Track 3).",
         act=[("key", 7, 100), ("wait", 250), ("key", 7, 0)], sound=True),
    # --- Formant, on a pack whose Track 8 runs the Arrhythmia Formant engine (a fresh rig)
    dict(id="parts-saved-load", group="Buddy Grid", scene="hub-parts-saved",
         do="Power both units off and on, then Rhythm: tap Sample, then 3 (the FM-1 reads the project's saved parts).",
         act=rhythm_tap(SAMPLE, 2) + [("wait", 2500)], expect={"hub_part_notes": 3}),
    dict(id="formant-open", group="Formant", scene="formant",
         do="With a Formant pack loaded: Rhythm: tap Sample, then 8 (Track 8 runs Formant).",
         act=rhythm_tap(SAMPLE, 7) + [("wait", 300)], expect={"cb_page": CB_FORMANT}),
    dict(id="formant-keys", group="Formant", scene="formant", do="Rhythm: play pads 25 and 29 on Track 8.",
         act=pad(24, 150) + pad(28, 150), rsound=True),
    dict(id="formant-k1", group="Formant", scene="formant", do="FM-1: turn K1 four steps (Vowel).",
         act=[("turn", "K1", 4), ("wait", 200)], expect={"formant_morph": ["ne", 0]}),
    # --- Buddy Play: 08blunt.mod in place of Buddy Grid, a Buddy-named take on the card (a fresh rig)
    dict(id="bp-pick", group="Buddy Play", scene="buddy-play",
         do="With 08blunt.mod running: Rhythm: tap 4, 5 and 6 (Blunt's tracks).",
         act=rhythm_tap(3, 4, 5) + [("wait", 3000)], expect={"cb_page": CB_BUDDY_PLAY, "bp_ready": 2}),
    dict(id="bp-keys", group="Buddy Play", scene="buddy-play", do="FM-1: hold C, E and G, then let go.",
         act=[("key", 7, 100), ("key", 11, 100), ("key", 14, 100), ("wait", 400), ("key", 7, 0), ("key", 11, 0),
              ("key", 14, 0), ("wait", 200)], rsound=True),
    dict(id="bp-preset", group="Buddy Play", scene="buddy-play", do="FM-1: turn PRESET one step.",
         act=[("turn", "PRESET", 1), ("wait", 1500)],
         expect={"cb_band": 2, "bp_focus_value": 127}),
    dict(id="bp-knob", group="Buddy Play", scene="buddy-play", do="FM-1: turn K1 three steps left.",
         act=[("turn", "K1", -3), ("wait", 300)],
         expect={"bp_focus_value": 124}),
    dict(id="bp-knob-save", group="Buddy Play", scene="buddy-play",
         do="FM-1: press SAVE (the preset's knobs go to a file on the card).",
         act=fm1_tap("SAVE") + [("wait", 7000)], expect={"card_writes": 1, "knob_slot0": 2, "knob_gen0": 1}),
    dict(id="bp-rhythm-keys", group="Buddy Play", scene="buddy-play",
         do="Rhythm: tap Note (the pads become a keyboard), play pad 25.",
         act=rhythm_tap(NOTE) + pad(24, 300), rsound=True),
    dict(id="bp-release", group="Buddy Play", scene="buddy-play", do="Rhythm: tap Note, then 4, 5 and 6 (no tracks).",
         act=rhythm_tap(NOTE, 3, 4, 5) + [("wait", 300)],
         expect={"bp_ready": 0}),
    dict(id="bp-saved-pick", group="Buddy Play", scene="buddy-play-saved",
         do="Power both units off and on, then Rhythm: tap 4, 5 and 6 (Buddy Play reads the saved knobs).",
         act=rhythm_tap(3, 4, 5) + [("wait", 3000)], expect={"bp_ready": 2, "knob_slot0": 2, "knob_gen0": 1}),
]

# Rigs a run of steps can start from: the hub with Buddy Grid, or with Formant on the Rhythm's Track 8
# Buddy Play: 08blunt.mod on the Rhythm, and a Buddy-named take (80_Blunt.wav) in the loaded pack
BLUNT = ROOT / "rhythm-companion/blunt/08blunt.mod"
BP_CARD = {**CARD, "samples": CARD["samples"] + [
    {"id": 80, "name": "80_Blunt.wav", "rate": 48000,
     "pcm": [int(9000 * ((i * 3) % 200 - 100) / 100) for i in range(4800)]}]}
SCENES = {"hub": {"native": NATIVE, "track8_module": "samples"}, "formant": {"track8_module": "formant"}, "buddy-play": {"image": BLUNT, "card": BP_CARD},
          # a fresh rig whose card holds what the last rig saved to its card (the knob file)
          "buddy-play-saved": {"image": BLUNT, "card": BP_CARD, "carry": True},
          # a fresh hub rig whose card holds the parts file the first rig saved
          "hub-parts-saved": {"carry": True, "track8_module": "samples"}}

GAPS = {2: "Track 2 engine switch (rides on the engine picker)",
        4: "Buddy Grid Mixer on the hub", 5: "Mixer + Note ARP, panic, record modes (small fixes)",
        8: "recorded synth parts (Note grid, record, section cue)", 11: "FM-1 Packs browser",
        687: "Track 2's Buddy Grid keyboard on the hub"}


def gap_text(gap):
    """A gap is a hub roadmap item, or an issue number (over 100)."""
    return f"{'issue #' if gap > 100 else 'roadmap item '}{gap}: {GAPS.get(gap, '')}"


def holds(want, got):
    """An expected value: a number, ["ne", n], ["gt", n], or ["mask", bits, n]."""
    if isinstance(want, (list, tuple)):
        if want[0] == "mask":
            return got & want[1] == want[2]
        if want[0] == "ne":
            return got != want[1]
        if want[0] == "gt":
            return got > want[1]
        raise ValueError(f"unknown assertion {want}")
    return got == want


RHYTHM_SAMPLE_MODEL = "event-driven sample model"
RHYTHM_REFERENCE = "reference recording"


def evaluate(step, state, peak, rpeak, crossed, rhythm_audio_source=RHYTHM_SAMPLE_MODEL):
    """Return the verdict and actual mismatches, even for audio- or MIDI-only steps."""
    missed = {k: (want, state[k]) for k, want in step.get("expect", {}).items()
              if not holds(want, state[k])}
    reference = rhythm_audio_source == RHYTHM_REFERENCE
    audio_checks = (("sound", peak),) if reference else (("sound", peak), ("rsound", rpeak))
    for key, level in audio_checks:
        if key in step and (level >= SILENT_DB) != step[key]:
            missed[key] = ("sound" if step[key] else "silence", f"{level:.0f} dBFS")
    if "expect_cc123" in step:
        channels = sorted({m[0] & 15 for _, way, m in crossed
                           if way == "F->R" and len(m) == 3 and m[0] & 0xf0 == 0xb0 and m[1:] == [123, 0]})
        want = list(range(16)) if step["expect_cc123"] else []
        if channels != want:
            missed["CC123 channels"] = (want, channels)
    sent = [bytes(m).hex(" ") for _, _, m in crossed]
    absent = [w for w in step.get("expect_sent", []) if not any(x.startswith(w) for x in sent)]
    if absent:
        missed["sent"] = (absent, "not on the wire")
    checked = (bool(step.get("expect")) or any(k in step for k in ("sound", "expect_cc123", "expect_sent"))
               or ("rsound" in step and not reference))
    if not checked:
        return "not checked", missed
    if step.get("gap"):
        # Passing the other assertions cannot close a gap whose sound check was skipped.
        return ("known gap" if missed else "ok" if reference and "rsound" in step else "ok (gap closed?)"), missed
    return ("finding" if missed else "ok"), missed


# --- running -------------------------------------------------------------------------------------
class Stamped(list):
    """A list that keeps the time of each append (the stand-in's note_port calls)."""

    def __init__(self, clock):
        super().__init__()
        self.clock, self.times = clock, []

    def append(self, item):
        self.times.append(self.clock())
        super().append(item)


class Walk:
    def __init__(self, out, host, image=None, card=CARD, native=None, saved=None, recording=None, **chain):
        self.out = Path(out).resolve()
        (self.out / "shots").mkdir(parents=True, exist_ok=True)
        self.c = Chain(host, {}, card=card, hub=True, **chain)
        if image:                           # another Rhythm module in place of Buddy Grid
            self.c.rhythm = RhythmStandin(image=image.read_bytes(), pack=7)
        self.c.card.accept_writes = True     # a Resample SAVE writes to this synthetic card, never a real one
        self.c.card.samples.update(saved or {})   # files an earlier rig wrote, still on "the same card"
        # The Rhythm's sound: notes the module plays (note_port) and channel messages from the FM-1,
        # each at the FM-1 time it happened, into a sample player of the card's pack
        self.c.rhythm.notes = Stamped(lambda: self.c.fm1_ms)
        # --rhythm-recording: the emulated sound chip's output (RecordedVoices) in place of the sample player
        self.voices = RecordedVoices.from_wav(recording) if recording else RhythmVoices.from_card(self.c.card)
        self.rhythm_ms = None
        # The Rhythm's own sequencer plays the native pattern rows Buddy Grid wrote, on the clock
        self.sequencer, self.sequenced = NativeSequencer(), Stamped(lambda: self.c.fm1_ms)
        self.c.rhythm.rows.update(native or {})
        self.c.rhythm.clock = self.clocked(self.c.rhythm.clock)
        self.held = set()
        self.state = {}

    def close(self):
        self.c.close()

    def fm1_mask(self):
        self.c.fm1_buttons(*sorted(self.held, key=BUTTONS.index))

    def do(self, action):
        c, kind, args = self.c, action[0], action[1:]
        if kind == "wait":
            c.pump(args[0])
        elif kind == "rtap":
            c.rhythm_tap(args[0])
        elif kind == "rdown":
            c.rhythm_press(args[0])
            c.pump(30)
        elif kind == "rup":
            c.rhythm_press(args[0], False)
            c.pump(30)
        elif kind == "pad":
            c.rhythm_pad(args[0])
            c.pump(30)
        elif kind == "padup":
            c.rhythm_pad(args[0], 0)
            c.pump(30)
        elif kind == "ftap":
            self.held.add(args[0])
            self.fm1_mask()
            c.pump(40)
            self.held.discard(args[0])
            self.fm1_mask()
            c.pump(60)
        elif kind == "fdown":
            self.held.add(args[0])
            self.fm1_mask()
        elif kind == "fup":
            self.held.discard(args[0])
            self.fm1_mask()
            c.pump(60)
        elif kind == "turn":
            c.fm1_turn(args[0], args[1])
        elif kind == "key":
            c.fm1_key(args[0], args[1])
        elif kind == "start":
            c.rhythm_start()
            c.pump(30)
        elif kind == "stop":
            c.rhythm_stop()
            c.pump(30)
        else:
            raise ValueError(kind)

    def peak_db(self):
        """The FM-1 output's loudest sample since the last peakreset, dBFS (the host's expect peak_db_max)."""
        lines = self.c.fm1_cmd("expect peak_db_max 100", lambda t: "peak" in t or t.startswith("FAIL"))
        match = re.search(r"peak (-?[\d.]+) dBFS", lines[-1])
        return float(match.group(1)) if match else -180.0

    def clocked(self, clock):
        """The stand-in's clock, also stepping the native sequencer."""
        def tick(event, pos=0, bpm=120):
            if event == 1:
                self.sequencer.start()
            elif event == 2:
                for note in self.sequencer.pulse(self.c.rhythm.rows, self.c.rhythm.ends):
                    self.sequenced.append(note)
            return clock(event, pos, bpm)
        return tick

    def rhythm_sound(self, log_at, notes_at, start, end, seq_at=0):
        """Render the Rhythm from start to end ms: the notes and messages that reached it in order."""
        c, voices = self.c, self.voices
        for slot, (_, data) in c.card.samples.items():   # a take written this run joins the pack
            if slot not in voices.samples:
                voices.samples[slot] = read_wav(data)
        notes = c.rhythm.notes
        events = [(ms, 0, i, ("midi", m)) for i, (ms, way, m) in enumerate(c.hub_log[log_at:])
                  if way == "F->R" and 0x80 <= m[0] < 0xF0]
        events += [(notes.times[i], 1, i, ("note", notes[i])) for i in range(notes_at, len(notes))]
        seq = self.sequenced
        events += [(seq.times[i], 2, i, ("note", seq[i])) for i in range(seq_at, len(seq))]
        at, pcm = (start if self.rhythm_ms is None else self.rhythm_ms), []
        for ms, _, _, (kind, what) in sorted(events, key=lambda e: e[:3]):
            pcm.append(voices.render(max(0, int((ms - at) * RATE / 1000))))
            at = max(at, ms)
            if kind == "midi":
                voices.midi(what, c.rhythm.channels)
            else:
                track, note, velocity = what
                voices.note_on(track & 7, note & 0x7F, velocity & 0x7F)
        pcm.append(voices.render(max(0, int((end - at) * RATE / 1000))))
        self.rhythm_ms = end
        return b"".join(pcm)

    def read_state(self, keys):
        """FM-1 values, and card_writes: the files the synthetic card took whole (size and CRC right)."""
        state = {k: self.c.fm1_value(k) for k in keys if k != "card_writes"}
        state["card_writes"] = sum(1 for _, _, ok in self.c.card.written if ok)
        return state

    def step(self, n, s):
        c = self.c
        log_at, notes_at, recv_at = len(c.hub_log), len(c.rhythm.notes), len(c.rhythm.received)
        seq_at = len(self.sequenced)
        written_at = len(c.card.written)
        started = c.fm1_ms
        sound = f"shots/{n:02d}-{s['id']}.wav"
        c.fm1_cmd("peakreset", lambda t: t.startswith("ok"))
        c.fm1_cmd(f"wav {self.out / sound}", lambda t: t.startswith("ok"))
        for action in s["act"]:
            self.do(action)
        c.pump(120)                      # let the screen settle
        c.fm1_cmd("wavstop", lambda t: t.startswith("ok"))
        peak = self.peak_db()
        if peak < SILENT_DB:
            (self.out / sound).unlink()
            sound = None
        played_at = len(self.voices.played)
        rpcm = self.rhythm_sound(log_at, notes_at, started, c.fm1_ms, seq_at)
        rpeak = pcm_peak_db(rpcm)
        rsound = f"shots/{n:02d}-{s['id']}-rhythm.wav" if rpeak >= SILENT_DB else None
        if rsound:
            (self.out / rsound).write_bytes(wav_bytes(rpcm))
        state = self.read_state(sorted(set(STATE) | set(s.get("expect", {}))))
        state["peak_db"] = round(peak)
        changed = {k: (self.state.get(k), v) for k, v in state.items() if self.state.get(k) != v and k != "peak_db"}
        self.state = state
        crossed = [(ms, way, m) for ms, way, m in c.hub_log[log_at:] if m != [0xF8]]
        source = RHYTHM_REFERENCE if isinstance(self.voices, RecordedVoices) else RHYTHM_SAMPLE_MODEL
        unchecked = {"rsound": RHYTHM_REFERENCE} if source == RHYTHM_REFERENCE and "rsound" in s else {}
        verdict, missed = evaluate(s, state, peak, rpeak, crossed, rhythm_audio_source=source)
        shot = f"shots/{n:02d}-{s['id']}-fm1.png"
        c.fm1_cmd(f"shot {self.out / shot}", lambda t: t.startswith(("ok", "fail")))
        grid = f"shots/{n:02d}-{s['id']}-rhythm.png"
        (self.out / grid).write_bytes(grid_png([c.rhythm.led(p) for p in range(32)]))
        return dict(n=n, id=s["id"], group=s["group"], do=s["do"], gap=s.get("gap"), verdict=verdict,
                    missed={k: list(v) for k, v in missed.items()}, unchecked=unchecked, fm1_ms=[started, c.fm1_ms],
                    page=PAGES.get(state["cb_page"], state["cb_page"]), state=state,
                    changed={k: list(v) for k, v in changed.items()},
                    crossed=[[ms, way, bytes(m[:24]).hex(" ") + (" ..." if len(m) > 24 else ""), hub_label(m)]
                             for ms, way, m in crossed],
                    clocks=sum(1 for _, _, m in c.hub_log[log_at:] if m == [0xF8]),
                    rhythm_notes=[list(x) for x in c.rhythm.notes[notes_at:]],
                    rhythm_heard=[bytes(m).hex(" ") for m in c.rhythm.received[recv_at:]],
                    grid_status={k: v for k, v in c.rhythm.status().items() if k in ("base", "page", "running",
                                                                                     "capture", "safe")},
                    fm1_shot=shot, rhythm_shot=grid, sound=sound, peak_db=round(peak, 1),
                    rhythm_sound=rsound, rhythm_peak_db=round(rpeak, 1), rhythm_audio_source=source,
                    rhythm_voices=[list(v) for v in self.voices.played[played_at:]],
                    sequenced=len(self.sequenced) - seq_at,
                    card_files=[[slot, name, ok] for slot, name, ok in c.card.written[written_at:]])

    def run(self, steps=STEPS, first=1):
        c = self.c
        c.pump(1500)
        c._hub_in([0xCF, 5])        # the Rhythm announces its project, as it does on load
        c.pump(100)
        self.state = self.read_state(STATE)
        return [self.step(n, s) for n, s in enumerate(steps, first)]


# --- the Rhythm's pads as a picture (stdlib PNG) -------------------------------------------------
def grid_png(leds, cell=34, gap=6):
    width, height = 8 * cell + 9 * gap, 4 * cell + 5 * gap
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            col, cx = divmod(x - gap, cell + gap) if x >= gap else (-1, 0)
            line, cy = divmod(y - gap, cell + gap) if y >= gap else (-1, 0)
            if 0 <= col < 8 and 0 <= line < 4 and cx < cell and cy < cell:
                r, g, b = leds[line * 8 + col]
                lit = (r, g, b) != (0, 0, 0)
                rgb = tuple(min(255, 40 + v * 2) for v in (r, g, b)) if lit else (38, 38, 42)
            else:
                rgb = (14, 14, 16)
            row += bytes(rgb)
        rows.append(bytes(row))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 6)) + chunk(b"IEND", b""))


# --- the log, the page ---------------------------------------------------------------------------
def log_text(steps):
    """The same shape the listen-only page writes: a header line a step, then one line a message."""
    out = []
    for s in steps:
        out.append(f"## step {s['n']} {s['id']}: {s['do']}")
        out.append(f"#  verdict {s['verdict']}; FM-1 page {s['page']}; FM-1 output "
                   + (f"peak {s['peak_db']:.0f} dBFS" if s["sound"] else "silent")
                   + f"; Rhythm ({s['rhythm_audio_source']}) "
                   + (f"peak {s['rhythm_peak_db']:.0f} dBFS" if s["rhythm_sound"] else "silent")
                   + (f"; unchecked {json.dumps(s['unchecked'])}" if s["unchecked"] else "")
                   + (f"; missed {json.dumps(s['missed'])}" if s["missed"] else "")
                   + (f"; {gap_text(s['gap'])}" if s["gap"] else ""))
        for slot, name, ok in s.get("card_files", ()):
            out.append(f"#  card took slot {slot} \"{name}\"" + ("" if ok else " (size or CRC wrong)"))
        if s["changed"]:
            out.append("#  FM-1 state " + ", ".join(f"{k} {a}->{b}" for k, (a, b) in s["changed"].items()))
        if s["rhythm_notes"]:
            out.append(f"#  Rhythm played {len(s['rhythm_notes'])} notes/params through Buddy Grid")
        if s["clocks"]:
            out.append(f"#  {s['clocks']} clocks (not listed)")
        for ms, way, hexed, label in s["crossed"]:
            out.append(f"{ms:7d} ms {way} {hexed}  {label}")
    return "\n".join(out) + "\n"


def write_page(out, steps, compare=None):
    counts = {}
    for s in steps:
        counts[s["verdict"]] = counts.get(s["verdict"], 0) + 1
    unchecked_audio = sum("rsound" in s["unchecked"] for s in steps)
    audio_summary = (f" Rhythm audio not verified in {unchecked_audio} step(s) (reference recording)."
                     if unchecked_audio else "")
    css = ("body{font:14px system-ui,sans-serif;background:#111;color:#ddd;margin:24px}"
           "h1{font-size:20px}section{border-top:1px solid #333;padding:12px 0}"
           ".row{display:flex;gap:16px;align-items:flex-start;flex-wrap:wrap}img{border:1px solid #333}"
           "pre{font:12px ui-monospace,monospace;background:#1a1a1d;padding:8px;max-height:260px;overflow:auto;"
           "white-space:pre-wrap;flex:1;min-width:min(380px,100%);margin:0}"
           ".ok{color:#7ddc9a}.finding{color:#ff8a7a}.gap{color:#f0c060}.unchecked{color:#aeb8c5}.tag{font-weight:600}")
    parts = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Test hub walk-through</title>"
             "<meta name='claude:search' content='A step-by-step walk-through of a simulated FM-1 and Circuit "
             "Rhythm on a test hub. Each step shows the FM-1 screen, the Rhythm pad grid, a MIDI log and a "
             "pass or gap verdict.'><meta name='viewport' content='width=device-width,initial-scale=1'>"
             f"<style>{css}</style></head><body><h1>Test hub walk-through</h1>"
             f"<p>{len(steps)} steps on the test hub (FM-1 hosting the Rhythm, no bridge). "
             + ", ".join(f"{v}: {n}" for v, n in sorted(counts.items())) + "." + audio_summary + " The log is "
             "<a href='walkthrough.log'>walkthrough.log</a>; the data is <a href='walkthrough.json'>"
             "walkthrough.json</a>.</p>"]
    for s in steps:
        cls = {"ok": "ok", "ok (gap closed?)": "gap", "known gap": "gap",
               "finding": "finding", "not checked": "unchecked"}[s["verdict"]]
        lines = log_text([s]).splitlines()
        extra = ""
        if compare and s["id"] in compare:
            extra = "<pre>" + html.escape(compare[s["id"]]) + "</pre>"
        parts.append(
            f"<section id='{s['id']}'><div><span class='tag {cls}'>{html.escape(s['verdict'])}</span> "
            f"<b>{s['n']}. {html.escape(s['id'])}</b> · {html.escape(s['do'])} · FM-1 page "
            f"<b>{html.escape(str(s['page']))}</b></div><div class='row'>"
            f"<img src='{s['fm1_shot']}' width='240' height='240' alt='FM-1 screen'>"
            f"<div><img src='{s['rhythm_shot']}' alt='Rhythm pads'>"
            + (f"<br>FM-1 <audio controls preload='none' src='{s['sound']}'></audio>" if s["sound"] else "")
            + (f"<br>Rhythm ({html.escape(s['rhythm_audio_source'])}) "
               f"<audio controls preload='none' src='{s['rhythm_sound']}'></audio>"
               if s["rhythm_sound"] else "") + "</div>"
            f"<pre>{html.escape(chr(10).join(lines))}</pre>{extra}</div></section>")
    parts.append("</body></html>")
    (Path(out) / "index.html").write_text("".join(parts))


# --- a real log against the simulation ----------------------------------------------------------
def parse_log(text):
    """{step id: [(direction, label)]} from a walk-through or listen-only log (clocks left out)."""
    steps, current = {}, None
    for line in text.splitlines():
        head = re.match(r"## step \d+ ([\w-]+)", line)
        if head:
            current = steps.setdefault(head.group(1), [])
            continue
        msg = re.match(r"\s*\d+ ms (R->F|F->R|F->PC) ([0-9a-f .]+?)  (.*)$", line)
        if msg and current is not None and msg.group(3) != "clock":
            current.append((msg.group(1), msg.group(3)))
    return steps


def compare_logs(simulated, real):
    """Per step, the kinds of message Buddy Grid sent (R->F) on one side and not the other. What the FM-1
    sent is listed, not compared: on the listen-only page it goes to the computer (F->PC), not the Rhythm."""
    sim, got = parse_log(simulated), parse_log(real)
    notes = {}
    for sid in sim:
        a = {label for way, label in sim[sid] if way == "R->F"}
        b = {label for way, label in got.get(sid, []) if way == "R->F"}
        fm1 = sorted({label for way, label in got.get(sid, []) if way == "F->PC"})
        if sid not in got:
            notes[sid] = "not in the real log"
            continue
        lines = [f"real only: {n}" for n in sorted(b - a)] + [f"simulated only: {n}" for n in sorted(a - b)]
        notes[sid] = "\n".join((lines or ["Buddy Grid sent the same kinds of message on both"])
                               + ([f"FM-1 to the computer: {', '.join(fm1)}"] if fm1 else []))
    return notes


def steps_json():
    return {"note": "Written by tests/linked/hub_walkthrough.py --steps-json; the listen-only page follows it.",
            "steps": [{"id": s["id"], "group": s["group"], "do": s["do"]} for s in STEPS]}


def walk(out, host=None, steps=STEPS, recording=None):
    """Run the steps; each scene (a run of steps with the same scene) starts a fresh rig."""
    results = []
    with tempfile.TemporaryDirectory() as folder:
        host = host or build_serve_host(folder, hub=True)
        saved = {}
        for scene, group in itertools.groupby(steps, key=lambda s: s.get("scene", "hub")):
            options = dict(SCENES[scene])
            if options.pop("carry", False):
                options["saved"] = dict(saved)
            w = Walk(out, host, recording=recording, **options)
            try:
                results += w.run(list(group), first=len(results) + 1)
            finally:
                card = w.c.card
                saved.update({slot: card.samples[slot] for slot, _, ok in card.written if ok and slot in card.samples})
                w.close()
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(ROOT / "build/hub-walkthrough"))
    ap.add_argument("--steps-json", help="write the step list for web/hub-listen.html and stop")
    ap.add_argument("--compare", help="a log from web/hub-listen.html to set beside the simulation")
    ap.add_argument("--only", help="comma-separated step ids (the rest are skipped)")
    ap.add_argument("--rhythm-recording", help="a WAV of the emulated Rhythm (tools/rhythm-renode/dsp_live_wav.py --out) "
                    "as a listening reference, not a Rhythm audio check; each scene starts it again from 0")
    args = ap.parse_args(argv)
    if args.steps_json:
        Path(args.steps_json).write_text(json.dumps(steps_json(), indent=1) + "\n")
        return 0
    out = Path(args.out).resolve()
    steps = [s for s in STEPS if not args.only or s["id"] in args.only.split(",")]
    began = time.time()
    recording = Path(args.rhythm_recording).read_bytes() if args.rhythm_recording else None
    result = walk(out, steps=steps, recording=recording)
    text = log_text(result)
    (out / "walkthrough.log").write_text(text)
    (out / "walkthrough.json").write_text(json.dumps(result, indent=1))
    compare = compare_logs(text, Path(args.compare).read_text()) if args.compare else None
    write_page(out, result, compare)
    for s in result:
        print(f"{s['n']:2d} {s['verdict']:16s} {s['id']:22s} {s['page']}"
              + (f"  missed {s['missed']}" if s["missed"] else "")
              + (f"  unchecked {s['unchecked']}" if s["unchecked"] else ""))
    print(f"{len(result)} steps in {time.time() - began:.0f} s: {out / 'index.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
