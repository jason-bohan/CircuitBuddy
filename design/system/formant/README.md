# Formant panel

Open `/formant-preview.html` on the local web rig. Select any of the 16 Formant sounds, sweep K1 from A through U and adjust K2 Attack. The browser displays pixel strips captured from the native FM-1 simulator. The controls are local to the preview.

The title carries the preset so it remains readable while the knob is moving. The header identifies the Rhythm as the sound source and shows its native track. Overlapping lilac cross-sections and a mint lip give the vowel shape depth without using a moving camera. Each intermediate knob position interpolates the opening, and a separate marker tracks its position on the five-vowel scale. The diagram illustrates the control position. Voice type, preset envelopes and the engine's internal movement also influence the sound.

`firmware/formant-panel.h` uses the shared panel helpers. The device page receives a zero-based preset (0–15, or 127 for unknown), two 7-bit macro values and a flag identifying a preset read from the saved project. Entry paints the full layout. Later updates paint the affected bands. The standalone preview uses simulated encoders. For the USB bridge and matched hardware builds, see [Buddy view on the instruments](../../../docs/BENCH_FORMANT.md#buddy-view-on-the-instruments).

To regenerate the browser assets, run `python3 design/system/formant/render.py` under Linux or WSL with the FM-1 host build dependencies and Pillow installed. The script builds a temporary copy of the app with a preview frame handler. It checks that all 128 vowel positions, 128 attack values and 16 titles render distinctly, that a vowel sweep preserves the surrounding bands, and that changing preset preserves the stage.

Sound names and the assignments of macros 1 and 2 follow the [Arrhythmia Formant guide](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines.md#formant).
