# Native FM-1 Rings: design and acceptance

**Engine candidate, not a selectable FM-1 instrument.** [First voice #493](https://github.com/jason-bohan/CircuitBuddy/issues/493) tracks the isolated native helper and its regression. This design does not promise a physical build or replace the Rhythm Track 8 engine.

## Keep the three paths distinct

| Path | Current behavior |
| --- | --- |
| Rhythm Track 8 | The Arrhythmia pack hosts its own Rings instrument. The isolated DSP replay and the physical-pair checks are in [RINGS_REHEARSAL.md](RINGS_REHEARSAL.md). |
| Browser | The audition resamples seven Str pluck recordings. Four tails can overlap, and a sequenced gate damps only its own note. The animated Mode and Damping previews are not a second native DSP implementation. |
| FM-1 native proposal | Generate each strike locally at 44.1 kHz. Do not move Track 8, overwrite an assigned engine, change a project or consume PCM-pool pages just to enable it. |

## A sounding first slice

Start with two complete **Modal** voices in an isolated `firmware/rings-voice.h` and host fixture `tests/rings_voice_test.c`. A finite bank of damped second-order resonators makes it possible to test Modal without copying the external DSP or allocating long delay lines. Compute coefficients outside the sample loop; render without allocation, I/O or per-sample trigonometry. Ignore or attenuate components that approach Nyquist. Bound every state and test silence and finite output after Panic, repeated strikes and maximum decay.

Give each voice its own note identity, decay state, excitation and gain. Velocity changes strike level. Live note-off leaves the natural tail; sequenced gate end damps only that note; Stop cancels pending sequencer strikes, while an explicit Panic clears voices and tails. Keep assignment out of `app.c` until this is demonstrated. Target four voices later, not as a first-slice promise. Start by reclaiming only an inaudible released tail; reject a third strike while both voices are still in use. Any future stealing of audible released tails needs its own click-free test. Never steal a held voice to accommodate this engine. The lane's work must not increase the existing pressure on unrelated instruments without measured headroom.

### Acceptance fixture

Render solo C4 (MIDI 60), solo F♯4 (66), and the pair with identical defaults and velocity 100. C starts at 0 ms, F♯ at 128 ms, and their keys lift 64 ms after each attack. Inspect 229–357 ms, when both keys are up. As a first gate, each pitch should be above −65 dBFS, within 6 dB of its own solo, and at least 12 dB above the same bin in the opposite solo. A standalone Linux C probe measured −20.61 dBFS at C4 and −18.97 dBFS at F♯4 after the releases. The pair was within 0.1 dB of each solo. Damping C4 alone reduced it to −105.07 dBFS while the F♯4 was unchanged. The high-Damping quiet-tail fixture reclaimed the freed voice at 969 ms without changing the neighboring tail sample-for-sample. These measurements are for a standalone prototype, not an integrated FM-1 signal path.

Add independent assertions for tuning on named roots, longer tails at lower Damping, higher overtone share at higher Brightness, strike position changing the partial levels, exact silence after Panic, and the same saved seed yielding reproducible PCM. Keep the isolated damping and reclamation regressions: only the addressed voice changes, including when both pitches belong to the same lane. Test a third strike at the two-voice limit as a separate exercise from overlap.

## Panel and control plan

| FM-1 input | Job when the working screen ships |
| --- | --- |
| K1 Mode | Select a sounding model. A Modal-only proof does not expose Sympathetic as selectable; while Modal is the only mode, K1 can select a tested Modal voicing instead. |
| K2 Damping | Shorten or lengthen the resonator tail without changing pitch. |
| K3 Strike | Move the excitation point and show where the string/ring was struck. |
| K4 Brightness | Change the high-partial balance independently of decay. |
| Presets / ARP / FX | Reuse the established native navigation only after their routes and effects on this engine are demonstrated. Presets are real parameter snapshots, not labels. |

Keep the 240 × 240 FM-1 LCD authoritative for selected slot, mode and values. Modal uses a flowing ring with the last strike clearly marked. Sympathetic, once it actually excites a second response, uses the angular weave from the Playground. Draw the tail from applied engine state and measured voice energy, not a timer that can show a note that never sounded. Inactive screen state is quiet; reduce redraw work rather than interrupt audio. On the paired instrument, keep Rhythm macros routed to the selected native engine only after the existing track/engine negotiation confirms it; never send native edits to the external Rings Track 8 host by similarity of names.

## Budget and integration gates

The standalone 2 × 4 partial configuration uses 176 bytes of host state, excluding the test capture and the rest of the instrument. [The voice budget](../firmware/voice-budget.h) has no Rings charge yet. Derive it from measured worst-case audio work, count release tails until they retire, and validate admission before adding Rings to an app build. If a new Rings strike cannot fit, decline it without stealing a note from a backing engine.

- Record bytes of static state and per-voice state, plus worst block time at 44.1 kHz and 256 frames. Compare native build linker totals and worst-block timings to the untouched baseline at identical settings. A fast Linux host is not evidence of safe device CPU or RAM.
- Use the existing [voice-budget bench](WORK_SPLIT.md#audio-budget-m3-software) to measure two resonator tails alongside WTS, Bass, Organ and a playing kit. Before integration, document any overlap tradeoff and show that selecting Rings or changing its tails does not cut another lane.
- Add a dedicated engine discriminator only after checking the current bridge, project archive and logical-display contracts. No numeric SysEx ID is reserved by this document. Preset recall must restore applied values and notes on a fresh session without touching an existing track's archived data.
- On hardware the owner can compare two isolated plucks and their mixed tail, then repeat over drums and another held synth. Check LCD/knob agreement, both release semantics, switching engine focus, CPU/xruns, and preserved Rhythm Track 8. Device build, install and physical tests remain separate gates.
