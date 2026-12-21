# Buddy Grid plays the Rhythm's 303 on track 8

**Owner request (2026-12-14):** Buddy Grid should play Arrhythmia's own 303 engine on Rhythm track 8, with accent and slide, and the Rhythm knobs should turn its macros.

Buddy Grid's piano pads normally play the FM-1 through the bridge ([SYNTH_PADS](SYNTH_PADS.md)). A second keyboard target sends the same pads to **track 8 of the Rhythm**. Track 8 plays the pack's engine. With `303.dse` selected for the pack, that engine is the 303. The keyboard and knobs work the same with any track-8 engine (FM, Formant or Rings), because every engine has macros 1–8. This page describes the 303. No laptop, bridge or FM-1 is involved: the module calls the Rhythm host directly.

## Playing

| Gesture | Result |
| --- | --- |
| In Sample view, press **Velocity** | The keyboard plays track 8. Velocity lights amber, and the keys take slot 8's colour. Press Velocity again to return to slot 8 on the FM-1. |
| Press a number button | Returns to that slot, as before. The Velocity light goes out. |
| Play the two-octave keyboard | The same layout as the FM-1 keyboard. The lower C starts at C2 (note 36). |
| Hit a pad hard | A pad velocity of 100 or more is the 303's accent: louder, brighter, with a short filter decay. |
| Press a second key while one sounds | It glides to the next note while the first is still held. When notes overlap, Arrhythmia sends the engine a tie with no release in between, and the 303 plays it as a slide ([note order](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines-dev.md#note-order), read from the firmware source and not yet run on a unit). Lift the first key before the next one for a new note without a slide. Lifting the earlier key does not stop the new note. The new note stops when you lift its key. |
| **Up / Down** | Move the keyboard by an octave. The lower C ranges from C1 to C6. This octave belongs to the Rhythm and does not move the FM-1. |
| Turn knobs **1–8** | Macros 1–8 of the engine on track 8: cutoff, resonance, env mod, decay, accent, waveform, drive and slide time for the 303. |
| Hold **Mixer** and turn a knob | Pans the slot, as before. |
| Press **Note** | Opens slot 8's FM-1 roll, as before. Return with Sample to the track-8 keyboard. |

The Velocity button was unused in Buddy Grid, so no existing gesture changes. The name also fits, because the 303 reads accent from velocity.

### The knobs

The module cannot read the engine's macro values. It keeps its own value for each macro and sends relative turns from it, clamped to 0–127. Each value starts at **64**. Arrhythmia's engine guide says that "at 64, every macro plays the preset as designed. The default of each macro is 64." So the first turn starts from the preset's sound, not from an end of the range. If a macro is changed elsewhere (for example a parameter lock, MIDI CC 21–28 or the native knobs after leaving Buddy Grid), the module still turns from its own last value. The values reset to 64 when Buddy Grid restarts.

### What the pads show while you turn

For about a second after a turn (94 frames), the keyboard becomes a display:

* **Top row = the eight knobs.** The knob being turned is solid white. The others are dimly lit in the slot colour.
* **The 24 pads below** fill in reading order with that macro's value: none at 0, half at 64 and all at 127.

This adapts the OXI ONE's convention ([PAD_STYLE](PAD_STYLE.md)). Solid white marks the selection, and a soft static colour shows the other choices. The OXI shows a parameter's value on its screen. The Rhythm has no screen for the module, so the value is shown as a bar on the pads. A held key stays white. The keyboard returns when the display times out.

### Following the native panel (`host_ui`)

Every frame, Buddy Grid reads the native panel's selected track and view. When **track 8 is in front in its Sample or Note view** (including the expanded Note view), Buddy Grid selects the track-8 keyboard. When the native panel leaves track 8, Buddy Grid returns to the FM-1 keyboard. To avoid conflicts with the firmware or with you:

* It acts only on a **change** of the native state. If you then pick another slot, Buddy Grid stays there.
* It changes nothing while Buddy Grid is in Note view, while a pad is held, or while recording is armed. The change waits until Buddy Grid is in Sample view with nothing held.
* Velocity, Gate and Pattern Settings views, and pages such as Mixer or Patterns, do not count as track 8 in front.

When Buddy Grid starts from track 8 on the native panel, it opens on the 303 keyboard.

## Recording

Pads use `host_note_port(7, note, velocity, 1)`, the same path as a front-panel pad press. That path plays the engine, sends MIDI on track 8's channel, and writes the native track-8 pattern **while the Rhythm's own Rec is armed and the transport runs**. Buddy Grid owns the Rec button while it runs, and its Rec still arms the bridge's FM-1 phrase recording. So native recording of the 303 depends on the native Rec state. The bench checks below test this. Slide in a recorded line is a native step value (a gate running into the next step). You can set it afterwards with the 303's Slide step tool. Arrhythmia 0.3.3 also lengthens a recorded note that is still held when the next one is pressed, so that it slides on playback.

The **Accent** and **Slide** step-tool pads, and the FM engine's sound page (**Shift** + **Track 8**), work only when no module is running. Leave Buddy Grid to use them. While Buddy Grid has the pads, the firmware ignores tool taps.

Arm **Rec** in only one place. Native Rec writes the notes Buddy Grid plays on track 8, and Buddy Grid's own drum recording writes through pattern write. If both are armed for the same track, a hit can be written twice. Arrhythmia's Euclid guide gives the same advice: turn native Record off first.

## Other track-8 engines

Arrhythmia 0.3.3 ships four engine files for track 8: FM (`fm.dse` 3.0.1), Formant, Rings (1.2.2) and the 303. The keyboard and knobs above drive whichever one the pack selects. Upstream facts that matter here ([engine guide](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines-dev.md), [user guide](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines.md)):

* **Knobs 1–8 are the eight macros** (MIDI CC 21–28). Each engine also has an engine page, reached on the native panel. Its knobs and pads are panel-only: they have no MIDI and no parameter locks, so Buddy Grid and the FM-1 can't reach them. Examples are Formant's vibrato, drift, buzz and morph, Rings' vibrato and drive, and the 303's tune, accent knobs, amp decay and transpose pads.
* **FM sounds.** `fm.dse` 3.0.1 has 64 factory sounds on four pages of the Sample view: keys (0–15), bass (16–31), winds and leads (32–47), bells and percussion (48–63). The first of each page is TINE PIANO, MUTED BASS, FLUTE and VIBES; the last is HI HAT. The sound slot is control source 8, which the engine reads at each note start and a step can lock. Choosing a sound with CC 8 values 0–63 follows from that but is not yet checked on the unit (bench row 1.24). The sound page edits a project's own copies: up to seven per project, stored with the project.
* **Engine parameters 32–255** over SysEx are "in development" upstream. CircuitBuddy can't edit FM sounds remotely yet.
* An `fm.dse` written by Arrhythmia's bank editor has new checksums. The bridge's engine status then reports an unknown engine instead of FM, which is correct: it isn't the stock file.
* **Levels.** Arrhythmia's only unit measurements (0.3.2 line; one note at velocity 100, track 8 mixer at 100) are listed in [RHYTHM_AUDIO_ROUTE.md](RHYTHM_AUDIO_ROUTE.md#arrhythmia-engine-levels).

## Host calls and what is verified

| Call | Use | Arrhythmia status |
| --- | --- | --- |
| `host_note_port(7, n, v, 1)` | the keyboard on track 8 | **HW-verified** on the unit (notes recorded and replayed, MIDI out) |
| `host_param(7, 6+k, v)` | knob k → macro k+1 | **Emulated only.** Not recorded as automation. The native display may show the old value until it refreshes. |
| `host_ui()` | follow the native track and view | **Emulated only.** It is a snapshot taken once per Main pass, so it lags a press by one pass. The word is `track \| view << 8 \| front << 16 \| 1 << 31`. Views 0 (Sample), 1 (Note) and 7 (expanded Note) count as track 8 in front (firmware `patches/src/devkit_abi3.c` `ui_snap`, `synthpage.c`). |
| `host_midi` | existing bridge messages | unchanged |

All four calls go through one checked caller in `grid.c`. It checks `'CRH1'`, ABI ≥ 3 and that the function word is a Thumb address in flash. On a host without them, the keyboard is silent and following stays off.

## Space

`02cbgrid.mod` is **13,228 bytes**, and its pattern-write block ends at **0x3CDC**. The limit is 0x3E00, so 292 bytes of code headroom remain. The image was 13,484 bytes before this change. Module RAM is **716 of 720 bytes**, and `_Static_assert` still guards it. Room came from three changes:

* the slot colours are read from the literal table in the image instead of a RAM copy (24 bytes of RAM);
* the RAM struct is reached through an opaque base pointer, so each field is a short offset load instead of a built absolute address, and the most-used bytes are first (about 750 bytes of code);
* `host_midi` and `host_note_port` share one checked caller.

Toolchain: **Ubuntu clang 21.1.8** with `llvm-readelf-21` and `llvm-objcopy-21`, through the pinned SDK's `tools/build_module.py` (Arrhythmia `9f4a5e2`). With this toolchain, the unchanged `grid.c` from `main` rebuilt byte-for-byte to the shipped 13,484-byte image (crc 0xa6a40e8f) before any edit. Clang 18 builds that same source 240 bytes larger, and the result does not fit.

## Tests

`tests/rhythm/test_rhythm_grid_native.py::test_track8_303_keyboard_macros_and_native_follow` runs the shipped Thumb image in unicorn. Mocks for host words 4, 5 and 6 record calls. It checks that:

* Velocity does nothing in Note view, and in Sample view it lights and selects the track-8 keyboard in slot 8's colour;
* pads reach `host_note_port(7, …, 1)` with the right pitch and velocity, a hard press arrives as 127 (an accent at ≥ 100), and a second key while one sounds is a new note with no early note off;
* the shared C pads send one attack and one release, and Up/Down move a local octave between C1 and C6 without FM-1 messages, with a key held across an octave change releasing its own note;
* knob turns produce `host_param(7, 6+k, v)` from 64, with signed steps and clamping at 0 and 127, and the pads show the turned knob white and the value bar, then return;
* Mixer + knob still pans, and a number key returns to the FM-1 keyboard;
* `host_ui` follows track 8 only in front in Sample, Note or expanded Note view, waits for a held key, does not override the owner's slot choice, and leaves when the native panel leaves track 8.

All earlier Buddy Grid tests (kit, piano to the FM-1, cue, locks and pattern write) pass on the new image, and `tools/check_all.py` is all PASS.

## Owner bench

Hardware is the owner's. Do not flash anything. Load the module from the card as usual.

1. Select a pack whose engine is `303.dse` (Arrhythmia loader, **Save choice**, reload the pack). On the native panel, play track 8 to hear the 303.
2. Open Buddy Grid. Press **Sample**, then **Velocity**. *Expect:* Velocity lit amber, the keyboard in slot 8's colour.
3. Play the lower C, then the upper C. *Expect:* the 303, one octave apart. Nothing plays on the FM-1.
4. Play softly, then hit hard. *Expect:* the hard hit is louder and brighter, with a snappier filter (accent).
5. Hold C, press D, release C, release D. *Expect:* D glides from C without a gap, with no new attack. D stops only when you lift it. Then play C and D with a gap. *Expect:* two separate notes with no glide.
6. Turn knob 1 (cutoff) slowly both ways. *Expect:* the filter opens and closes from the preset's sound. The top-row pad 1 is white, and the bar shows the value. After about a second, the keyboard returns. Repeat for knobs 2–8. Turn knob 8 (slide time) and repeat step 5.
7. Press **Up** twice and play. *Expect:* two octaves higher. The FM-1 octave does not change.
8. Press **2** then **8**. *Expect:* the keyboard plays the FM-1 again.
9. Recording: on the native panel, arm **Rec** on track 8 with the transport running, open Buddy Grid, press Velocity and play a line. Leave Buddy Grid and play the pattern. *Record:* whether the notes were written. Press **Rec** inside Buddy Grid as well, and record what that does with the 303 target.
10. Native follow: exit Buddy Grid on track 8 in Sample view and reopen it. *Expect:* the 303 keyboard. Repeat from track 1. *Expect:* the drum kit. With Buddy Grid open, put native track 8 in its expanded Note view. *Expect:* the 303 keyboard stays selected.
11. Recorded slide: with native Rec armed on track 8 and Buddy Grid's own Rec off, record C held into D. Leave Buddy Grid and play the pattern. *Expect:* C runs into D and slides. Hold the **Slide** tool pad. *Expect:* the C step is lit bright.
12. Check that the existing features are unchanged: kit pads, FM-1 piano on slots 3–8, Patterns + pad cue, kit Start lock and a drawn note.

Record for each macro whether the native display updates after a turn and whether a project save keeps the value. Arrhythmia lists both as unchecked.
