# FM engine · engine type 6

A two-operator FM voice, written as a module (`firmware/fm.h`) so it slots into the firmware the way Bass and Chord do: seven lanes, a patch per lane, note on/off with owner bits, a block function that assigns voices, and a per-sample render that returns a float to add to the mono mix.

The design is ours, not a copy of a DX7. One carrier, one modulator, and one envelope that lives on the modulator.

![FM page on the native simulator: modulator into carrier, modulator envelope, K1 ratio, K2 depth](fm-native.png) ![Engine picker with FM selected as its last row](engines-native.png)

Both captured from the native simulator (`firmware/build/host/circuitbuddy_host`), 2026-12-13.

## Where it sits in the engine list

FM is engine type 6. On the panel, HOME → SEL opens the local engine list as WTS, Sampler, Resample, Bass, Chord, Organ, FM: FM is its last row, directly after Organ, six `SELECT` steps from the top — the distance `tests/firmware/test_fm_engine.py` turns to reach it. In a rack slot FM's kind is 6, the sixth row of the rack list (between Chord and Organ); the bridge assigns tracks 3–8 to it, patch down on SysEx 92 and a knob or patch change up on 84.

## Controls

| Control | Range | What it does |
| --- | --- | --- |
| **K1 Ratio** (page 1) | 0–7 | How far above the note the modulator runs: ×1/2, ×1, ×3/2, ×2, ×3, ×4, ×5, ×7. Whole-number ratios sound harmonic and reedy; 3/2 is hollow; 1/2 adds a low buzz. |
| **K2 Depth** (page 1) | 0–127 | How hard the modulator bends the carrier's phase. 0 is a pure sine at the note's pitch. 64 is a bright electric piano. 127 is metallic and clangorous. The depth you hear follows the modulator envelope, so it is always full-bright at the attack. |
| **K1 Feedback** (page 2) · **SEL** press | 0–127; SEL press steps 0, 32, 64, 95, 127 | Feeds the modulator's own output back into its phase. At 0 it is a clean sine. By 95 it is close to a sawtooth — a buzzy, brassier modulator. At 127 it is raw and a little unstable, which is the point. |
| **K2 Decay** (page 2) · **ENV** tap | 0–127; an ENV tap steps 0, 32, 64, 95, 127 | The modulator envelope's time constant: about 20 ms at 0, 2.95 s at 127, exponential in between. Short values give a percussive "tine" attack into a soft body; long values stay bright for the whole note. |
| Velocity | 1–127 | Sets the voice's level (and so, with no velocity-to-depth path, the loudness only). |
| Keys | 29–103 | The same range as Bass and Chord. Six voices: within one lane the six newest held notes sound, and a new note from another lane steals the quietest voice. A key that stays down does not retrigger. |

The panel page (`firmware/fm-panel.h`) follows the panel system: the header band reads **ENGINE · FM** with the slot on the right, the title is *Two operators* with the number of sounding voices beside it, and the stage draws the voice itself — **MOD** above **CAR**, an arrow for the phase modulation between them, a strip on the modulator's right edge for feedback, and a graph of the modulator envelope over 1.5 s with the envelope's time constant beside it. Under it: K1 Ratio and K2 Depth with their rings (K1 Feedback and K2 Decay after **SELECT is turned right**; turn it left for Ratio and Depth again, and the K1 label reads 1/2 or 2/2, see [FM1_PANEL_CONTROLS.md](FM1_PANEL_CONTROLS.md#second-knob-page-fm-and-chord)), and the keycaps **SEL Feedback**, **ENV Decay**, **REC Phrase**. The accent is amber (`P_WARN`): Bass and Chord both use sky, and amber is the one accent left that reads warm.

## The sound

The carrier is `sin(carrier phase)`. The modulator is `sin(modulator phase + feedback × its own last output)`, and its output is added to the carrier's phase, scaled by **depth × the modulator envelope**:

```
mod  = sin(turn(modulator + feedback · bend))
out  = 0.15 · level · sin(turn(carrier + depth · env · mod))
env *= env_coef            once per sample
```

- **Attacks are bright and tails are mellow** because `env` starts at 1 on every new note and decays exponentially with the **Decay** time constant. The carrier itself never changes; only the modulator's authority fades.
- **Depth 0 is a pure sine** — the modulator still runs but contributes nothing.
- **Feedback is bounded** (top value ≈ 0.35 of a turn) and the modulator is a sine, so no patch can run away, self-oscillate or produce a NaN, at any pitch or ratio.
- Six voices at 0.15 each stay under 0.9 with everything at maximum, so nothing after the voice needs a limiter.
- Everything is `+ × -` on floats, `fm_exp2f` (once per voice per block, for the envelope coefficient) and `fm_sin_turns` (twice per voice per sample). No libm call is on the per-sample path.

What the voice deliberately does not have yet: a separate carrier envelope, operator level control, a second modulator, or fine ratio tuning. Those are additions, not omissions to fix.

## Files

| File | Holds |
| --- | --- |
| `firmware/fm.h` | `struct fm_patch {ratio, depth, feedback, decay}`, `fm_lane[FM_SLOTS]` (slots 0–5 = tracks 3–8, slot 6 = the standalone engine), `fm_slot`, `fm_note()`, `fm_release()`, `fm_block()`, `fm_sample()`, the ratio table `fm_ratio[] / fm_ratio_name[]` and the envelope mapping `fm_decay_tau()` that both the audio and the panel use. |
| `firmware/fm-panel.h` | `panel_fm()`, the 240 × 240 page. |
| `tests/firmware/fm_test.c` | Standalone test; see below. |
| `docs/FM_ENGINE.md` | This page. |

## Test

```
cc -std=c11 -Wall -Wextra -Werror -lm tests/firmware/fm_test.c -o /tmp/cb_fm && /tmp/cb_fm
```

The test stubs the three things the firmware normally supplies — `cb_inc[75]`, `fm_exp2f()` and `fm_sin_turns()` — so it builds without the SDK, and it includes no `<math.h>`: the device links no libm, so the test carries the double-precision sine and 2^x it needs as a reference, after checking both against known values. (`-lm` is then harmless either side of the file name.) It asserts:

1. a held note is not silent, has real RMS, and never leaves ±1;
2. depth 0 leaves less than 0.01 % of the energy outside a pure sine at the note's pitch;
3. depth 100 leaves most of the energy outside it, i.e. the modulator is really bending the carrier;
4. after note-off the tail reaches exact zero inside a second and the voice is freed;
5. all eight ratios with six notes at once, depth and feedback at 127, across the keyboard's extremes, stay bounded, audible and NaN-free.

The test currently passes, with a peak of 0.15 for one voice and about 0.7 for six.

## Hooks for the firmware (Claude Code)

Engine type 6, alongside Chord's type 5. The files below are the ones the Chord engine already touched, so the same diff shape applies.

### `firmware/audio.h`

1. Include the module after `cb_inc[75]` and the other lanes exist — next to `#include "chord.h"`:
   ```c
   #include "fm.h"
   ```
2. Add the voice mode to the enum, at the end (after `CB_VOICE_ORGAN` today):
   ```c
   enum { …, CB_VOICE_CHORD, CB_VOICE_ORGAN, CB_VOICE_FM };
   ```
3. Run it once per block, next to the other `_block(n)` calls in `app_render`:
   ```c
   bass_block(n);chord_block(n);organ_block(n);
   fm_block(n);
   ```
4. Sum it into the mono mix, where bass and chord are summed today (Organ has its own stereo `organ_mix()`, so it is not in this line):
   ```c
   float mono=bass_sample()+chord_sample()+fm_sample()+track_sample(),extra_l=0,extra_r=0;
   ```

### `firmware/app.c`

1. Page: add `CB_FM` to `enum cb_page`, after `CB_CHORD` — the enum already skips 15 between `CB_CHORD` and `CB_ORGAN=16`, so `CB_FM` lands there without moving Organ.
2. Panel: `#include "fm-panel.h"` **after** `#define PN`, i.e. after `panel_header`…`panel_keys` are defined (it uses them as they are). Add its case to `cb_draw()`:
   ```c
   case CB_FM: panel_fm();break;
   ```
   Include it and use it in the same commit, or the build warns about `panel_fm` being unused.
3. View helper beside `cb_bass_view`/`cb_chord_view`:
   ```c
   static int cb_fm_view(enum cb_page page){return page==CB_FM || (page==CB_ROLL && cb_slot_number>=2 && cb_slot_kind==6);}
   ```
   and extend `cb_enter`'s `cb_sample_mode` chain with `cb_fm_view(page)?CB_VOICE_FM:` (so the local keyboard can play it without the sampler page taking the keys).
4. Keyboard, in `cb_input` beside the chord and bass loops, with its own bookkeeping:
   ```c
   static uint8_t fm_key_slot[27],fm_key_pitch[27];
   for(unsigned k=0;k<27;k++){
       unsigned now=cb_fm_view(cb_page) && (keys&(1u<<k))?fm_slot+1:0;
       if(fm_key_slot[k]!=now){
           if(fm_key_slot[k])fm_note(fm_key_slot[k]-1,fm_key_pitch[k],0,1);
           if(now){fm_key_pitch[k]=29+cb_octave*12+k;fm_note(now-1,fm_key_pitch[k],cb_velocity[k]?cb_velocity[k]:96,1);}
           fm_key_slot[k]=now;
       }
   }
   ```
5. Knobs on `CB_FM` (in the encoder branch that already handles `CB_BASS` and `CB_CHORD`):
   - K1 turns `ratio` through `0..FM_RATIOS-1`, wrapping (like Chord's `quality`).
   - K2 moves `depth` by the encoder delta, clamped to `0..127` (like Chord's `voicing`/`tone`).
   - Page 2 (SELECT turned right, `cb_knob_page`): K1 moves `feedback`, K2 `decay`, each clamped to `0..127`.
6. Keys on `CB_FM`:
   - `B_SEL` steps `feedback` through `{0,32,64,95,127}` (wrap), matching the page's keycap.
   - `B_ENV` steps `decay` through the same five steps.
   - Every change goes through `cb_fm_patch()` and sets `cb_dirty=1`.
7. SysEx, mirroring `cb_chord_patch()` (Chord uses 66 both ways; the FM pair is 84 out and 92 in):
   ```c
   static void cb_fm_patch(void){
       struct fm_patch p=fm_lane[fm_slot].patch;
       if(fm_slot<6){uint8_t m[]={240,125,67,84,95,fm_slot+2,p.ratio,p.depth,p.feedback,p.decay,247};
           plat_sysex_send(m,sizeof m);}
       cb_dirty=1;
   }
   ```
   and in `app_sysex`'s patch block, beside the Chord `p[3]==96` case:
   ```c
   if(p[3]==92 && n==9 && p[4]>=2 && p[4]<=7 && p[5]<FM_RATIOS && p[6]<128 && p[7]<128 && p[8]<128){
       fm_lane[p[4]-2].patch=(struct fm_patch){p[5],p[6],p[7],p[8]};cb_dirty=1;return 1;
   }
   ```
8. Engine list (`panel_engines` and the pick branch): add FM as an entry in `names[]`, `desc[]` and `local[]` — **"FM"**, *"Two-operator sine FM"* — keeping the rule that the engine type is the index into `names[]`/`desc[]` (FM 6, Chord 5, Organ 7). Raise `cb_engine_pick`'s bound by one for the new pick, and make that pick open the page: `fm_slot=6;cb_enter(CB_FM);`. In the rack, `cb_slot_kind==6` opens `CB_FM` with `fm_slot=cb_slot_number-2`, like Chord's kind 5. Give it its page's accent in the list too: the colour expression becomes `…:type==6?P_WARN:…` and the icon falls through to the default line, which suits a two-operator voice.
9. Note routing from the rack/bridge: in the MIDI input loop, beside `if(…cb_rack[(slot+2)*3]==5)chord_note(…)`, add the same line with `==6` and `fm_note`. Add `fm_release(2)` next to each existing `chord_release(2)` (the note-123 and All Notes Off paths) and `fm_release(3)` next to `bass_release(3)` in `app_panic`.
10. Defaults in `app_init`, beside the Bass patch loop:
    ```c
    for(unsigned s=0;s<FM_SLOTS;s++)fm_lane[s].patch=(struct fm_patch){1,64,0,48};
    ```
    Ratio 1, a middling depth, no feedback, a short-ish decay: the page sounds like something before anything is turned.

### Elsewhere (shared with the Chord and Organ work)

- `web/engine-slots.js`, `firmware/phone-display.h`'s ENGINE message and the iOS engine names need type 6 = **"FM"**, with the four patch bytes in the same order as the SysEx.
- `tools/project_store.py`: if the eight engine slots record a patch, FM's four fields go in the same place Chord's do.
- `tools/check_all.py`: a line beside the waveform test —
  `cc_test "C FM engine" sh -c 'cc -std=c11 -Wall -Wextra -Werror -lm tests/firmware/fm_test.c -o /tmp/cb_fm && /tmp/cb_fm'`.

## Bench · owner

Nothing here has been heard on the FM-1 yet.

1. Build and install **from Claude Code's wired firmware** (not this module alone), open Engine and choose **FM**. The page should read ENGINE · FM, *Two operators*.
2. Hold one note. The attack should be bright and the tail should thin to a sine over the Decay time. Sweep K2 Depth from 0 to 127: at 0 the tail must be a clean sine, at 127 metallic.
3. Step K1 through all eight ratios. 1, 2, 3 and 4 should sound harmonic; 3/2 hollow; 1/2 low and buzzy.
4. Step SEL Feedback up, then turn SELECT right and sweep K1 Feedback. It should go from clean to saw-like. At 127 check it does not run away or blow up.
5. Step ENV Decay, and sweep K2 Decay on page 2, down to 0 and up to 127. At 0 the note should be plucked; at 127 it should hold its brightness for seconds.
6. Hold six notes, then a seventh. The oldest note should give way, with no click louder than the others. Release everything and listen for anything stuck.
7. Compare level with Bass and Chord on the same note: FM at full velocity should sit close to them, not under or over. Note the setting if it does not.
8. Assign FM to a rack slot, play it from the Rhythm's pads, and check that its patch survives a project save and reload.
