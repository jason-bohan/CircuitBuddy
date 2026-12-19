# Owner bench: Packs → Kit → Mixer

Use the **already installed** FM-1 firmware, Buddy Grid and its matching laptop
bridge. This 10-minute check separates three problems that can look alike:
the pack list not reading, drums playing without waveforms, and stale Buddy
Mixer values. It does not call for a firmware update or any Save, Assign, Print,
or SD-card write. Use a saved test project; loading a pack or reloading a project
discards unsaved edits. Turn Record off before starting. Note the installed
package/build if known (otherwise write “unknown”), the bridge version and
the two test pack/project names. Do not treat a build on GitHub as the installed one.

Connect both devices by USB. Close other apps or tabs using their MIDI ports.
Open the [bridge](../web/rhythm-samples.html) from the matching served checkout,
click **Connect FM-1 bridge**, and leave that tab open.

**Packs and Modules are different pad grids.** On the four-pack bench layout,
the Rhythm's **Shift + Projects** grid has **2 Buddy Formant**, **3 Buddy303**,
**4 Buddy Rings**, and **5 Buddy FM**. Use the FM-1 map to check the card
you're actually using; the browse highlight does not tell you what's active.
The Arrhythmia **Shift + Sample Rec** picker instead has **6 Buddy Grid**
(`06cbgrid.mod`) and **2 Rain** in the [full module bundle](ARRHYTHMIA_MODULE_BUNDLE.md).
If you have the loader open before the test, use its **Card files → List**
to check what is installed; staged assignments are not the card contents.
There's nothing to copy or install for this checklist.

| Step | Do this | Pass / if not |
| --- | --- | --- |
| 1 · Packs | With Rhythm playback stopped, hold FM-1 **HOME**, tap **EDIT**, then press **SEL** for a fresh read. Compare a known pad and pack name with the Rhythm. Turn **SELECT** to browse away from the active pad. | **RHYTHM PACKS** is view-only. The browse highlight moves, but **ACTIVE** stays with the loaded pack; the screen should not flicker at idle. If **STOP RHYTHM FIRST** persists while idle, on the test project start and then stop playback on the Rhythm to send a fresh Stop; retry **SEL** once. Record the exact notice if it still refuses. |
| 2 · Kit | Change to another saved test pack on the **Rhythm** with **Shift + Projects → pad → Play**. FM-1 **SEL** refreshes; it does not load. After the pack loads, stop playback if needed, open Buddy Grid, then use **Sample → 1**. In the bridge, under **Rhythm kit · up to eight tracks**, select the project actually open on the Rhythm and click **Follow drum waveforms**, not **Assign kit to Rhythm tracks**. | After the confirmed pack changes, the old pack's labels and waveforms must not remain on FM-1 Track 1. Until that saved project is followed, a prompt is OK. After Follow, strike a familiar finger drum: both the sound and the newly followed sample picture should match. If the drums sound but the screen is blank, note the bridge's status and whether the new **ACTIVE** pad was confirmed in step 1. |
| 3 · Mixer | Tap FM-1 **GLO** or Buddy Grid **Mixer** and move one assigned slot trim below 100%. Note that trim and **FM-1 Out**. Close and reopen the Mixer, first without reloading. Then, with playback stopped, reload the *same saved project* on the Rhythm. Wait for the bridge to report **Rhythm project loaded**, then explicitly click **Follow drum waveforms** once for that same project. Reopen the Mixer. | Merely reopening must preserve the changed trim. The confirmed same-project reload followed explicitly should reset the eight Buddy trims to 100%, not change **FM-1 Out**. If the bridge says **queued** or never reports the load, this test is **blocked**, not a trim failure: record the message. A second plain Follow without a new reload must not reset a trim again. |
| 4 · Extended Mixer & `#line-in` | Open [Extended Mixer](../web/mixer.html) alongside the bridge with **GLO** (Buddy Mixer) open on the FM-1. Drag an assigned FM-1/native slot fader, then switch FM-1 pages (e.g. Kick Trim → WTS → Visualizer) and reopen **GLO**. With an external source routed to line-in, check `#line-in`: **Input trim**, **Monitor**, and **Dry / Wet**, then disconnect the bridge. | Assigned slot faders move live with FM-1 K1 / Rhythm knobs 1–8, **FM-1 Out** shows live L/R peak meters while **GLO** is open, and trims survive page switches and Mixer reopen; empty and Rhythm-only slots stay read-only. In `#line-in`, the L/R meter animates, **Input trim** (`0–100%`), **Monitor** (`Monitor ON` / `Monitor OFF`), and **Dry / Wet** (`0–100%`) update live; disconnecting hides `#line-in` and clears live readings. |

Stop at the first failure so a later reload does not obscure it. Record the
pack pad, project slot, instrument and bridge versions, first failing step,
exact screen text, and (for Mixer) the before/after trim and FM-1 Out. If the
screen flickers, a short clip while nothing is being pressed is more useful
than a still. Restore any temporary trim by hand on the test project; do not save.

**Software evidence, not a physical result:**
[Native Packs](../tests/store/test_rhythm_packs_app.py),
[active-pack kit guard](../tests/rhythm/kit-active-pack-guard.mjs), and
[bridge Mixer reload replay](../tests/rhythm/rhythm-mixer-native.mjs).
For longer sessions or Formant, return to the [bench index](BENCH_SESSION.md)
or [Formant walkthrough](BENCH_FORMANT.md#buddy-view-on-the-instruments).
