# Buddy Backbeat · WTS and kit effects

**Browser verified · December 18, 2026.** These four 240 × 240 frames come from the FM-1 display in the playable browser rehearsal. The Rhythm side ran the shipped Buddy Grid module. Playback continued through both track changes. [App source for all four frames](https://github.com/jason-bohan/CircuitBuddy/commit/b64c1d9fef0ea19623896035403ed692bacbffc5)

| Rhythm selection | FM-1 after selecting the track | FM-1 after pressing FX on either panel |
| --- | --- | --- |
| Tap **Sample**, release, then **2** for WTS. | ![WTS home showing Engine, Track 2 and Scan](wts-home.png) | ![Track 2 WTS with Juno chorus, mode II and Tone 71](wts-fx.png) |
| Tap **1** for the kit. The starting sound is Kick. | ![Kit Track 1 showing the kick waveform and trim markers](kit-home.png) | ![Kit FX on Track 1 showing Kick Drive at 1, High-pass at 0 and Low-pass at 127](kick-fx.png) |

**Listen while you edit.** Hold a WTS key, turn K3 clockwise to enable chorus, then change Mode with K1. Switch to the kit and turn K1 to change the kick's Drive. Return to WTS FX to see its previous Mode. The screen names the target before you turn the knob.

**Physical bench.** Repeat on the linked instruments, first using the Rhythm FX button and then the FM-1 FX button. Check the track name, the knob's audible target and the continuing kick and snare. In the browser the FM-1 panel is drawn by the web app; physical LCD and audio parity need that separate check.

[Player walkthrough](../../../docs/USER_MANUAL.md#switch-between-wts-and-kit-effects-in-the-browser) · [Gesture matrix and recovery](../../../docs/ONE_INSTRUMENT_CONTROL_FLOW.md#sample--wts--fx--kit-fx) · [Rehearsal test](../../../tests/browser/test_astra_fx_flow.py)
