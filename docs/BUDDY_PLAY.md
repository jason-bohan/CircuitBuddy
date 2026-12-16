# Buddy Play in the emulator

Open Buddy Backbeat and select Buddy Play as the FM-1 key sound. Pressure Bloom is the built-in instrument. With Novation Play installed on this Windows computer, **PRESETS** and the **Preset** list also browse 81 local programs. The panel shows the Buddy name and the original source name. The project stores a stable preset ID.

## Performance and Edit

Turn **PRESETS** by dragging vertically or focusing the encoder and pressing an arrow key. Use the list to jump directly to a sound.

Press **EDIT** to inspect the last triggered zone and round robin. Hold a key, or Shift-click it to latch. Drag the waveform markers or turn **K1** and **K2** to change the loop. Choose a zone and take directly from the list. Enable **Lock take** to keep editing it while other notes play. Press **EDIT** again to return to performance.

**Blunt** is the Buddy name for **Blunt Force**. From the default octave, tap **OCT−** once and play the first white key. MIDI 41 selects the zone spanning 41–44 with root 44. Its two takes alternate. The first take loops from frame 285074 to 730254 at 48 kHz. The eighth macro is Brightness.

The first use of a factory take renders it through the locally installed Play VST3. Subsequent plays use a cached stereo WAV. The capture includes the original preset processing. The emulator applies Buddy’s live controls and sample loops to the capture. The sound can differ from running Play’s modulation and effects live.

**Save** stores the active program, knob settings, per-take loop edits, notes and automation on the simulated card. Reopening a factory project on another computer requires the corresponding Play installation. Personal renders stay in the ignored build directory.

## Move a sweep point

Press **LFO** or **Sweep editor** to see all three lanes. Triangles mark note starts. The vertical line follows the phrase clock. With Record off, turn **SELECT** to choose a lane, **K1** to choose an existing point, and **K2** to preview its destination. Press **SEL** to commit. An occupied destination swaps values with the source. An empty destination moves the point. Press **Save** to keep the edit.

In the Buddy Backbeat rehearsal, the 75% Resonance point moved from step 6 to the second chord on step 9. Step 6 took the original 44% value from step 9.

## Local setup

The catalog reads the Play factory library under `%PROGRAMDATA%\Novation\Play`. Install the Play VST3 in the Windows common VST3 directory. The renderer needs a Python environment with `pedalboard` and `numpy`. The simulator looks for `build/play-vst-host/Scripts/python.exe` or the interpreter specified by `CB_PLAY_PYTHON`.

Run `python tools/song_simulator.py --port 64829 --card build/buddy-play-motion/card` for the existing rehearsal card. Other card directories work too. To pre-render the Blunt pair for MIDI 41, run `build/play-vst-host/Scripts/python.exe tools/play_presets.py blunt-force 4`.

## Rhythm module reference

Arrhythmia’s FM engine uses one engine with a sound selector. Its pack selects an engine on Track 8, and its FM sound interface addresses 64 factory records. A native Buddy Play design therefore needs a way to map its 81 source IDs across banks or through a different selector, along with a supported source of sample PCM. The working preset player described here runs in the laptop emulator. [Arrhythmia engine contract at the audited revision](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines-dev.md#fm-shaped-sounds) · [CircuitBuddy PCM interface proposal](ARRHYTHMIA_PCM_EXTENSION.md)
