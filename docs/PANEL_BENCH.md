# FM-1 panel system

[Eleven frames from the native simulator](panel-system-native.png) · [Design targets](../design/system/screens/) · [Engine-track contract](ENGINE_TRACKS.md)

The colored band identifies the engine or editing mode. The item name sits underneath. The middle of the screen shows the sound, grid or destination. Ring controls carry the physical knob label. The bottom keycaps describe the actions available on that page.

The kit draws its actual pad layout and held-pad state. A pad with known, matching sample metadata can show its waveform. The file browser draws the selected audition from the PCM loaded for that preview. The WTS display interpolates the oscillator tables at the current Scan value. The Resample display reads the captured portion of its own track. Pages show project names, durations and sample details only when the instrument has that information.

Several mockup labels describe future controls. Shape and recording source are readouts. K2 adjusts Scan on WTS. SEL advances the Juno chorus mode. In Loop, Save writes the interval between the loop flags.

## Short-hit zoom

Below 15% trim width, the FM-1 expands the trim window by half its width on either side, clipped at the file ends. The white segment under the plot locates that view in the whole file. Trim brackets, loop flags and the playback cursor share the zoom scale. Holding PLAY still edits one 14-bit unit at a time. The audition PCM supplies immediate detail. A connected bridge refines the plot from the original WAV. [Before and after, in coarse and fine mode](editor-zoom.png)

The bridge advertises range support by appending a fifth flag of 1 to the existing `05` hello payload. The FM-1 uses the following independent SysEx exchange, with hexadecimal command bytes and low-7-bit-first u14 values.

| Packet inside `F0 7D 43 42 … F7` | Payload |
| --- | --- |
| `5A` range request | Editor-audio token (u14), pack, slot, visible start (u14), visible end (u14) |
| `5B` range reply | Same eight identity/range bytes, then 100 ordered min/max pairs in 0–127 |

The bridge bins frames from floor(start × frames / 16383) up to, excluding, ceil(end × frames / 16383). Ranges shorter than 100 frames repeat bins. The FM-1 waits for 60 ms of stable range before asking, retries after 750 ms, and ignores replies for an old sample or range. Older bridges use the audition-only view. The logical phone receives those same 100 bins and their coordinates. [Landscape preview decoded from the simulator](editor-zoom-phone.png) · [Logical display messages](SECOND_SCREEN.md)

Like-for-like device builds measured 185,520 bytes for the original font and 191,020 for full `FONT_M`. Lowercase costs 5,500 bytes (0.95% of the 581,564-byte slot) with identical RAM and pool usage. The complete zoom build uses 192,464 bytes, leaving 389,100. On the owner bench, hold a key and move a fine trim point across an attack. Check OLED legibility, uninterrupted audio, and agreement with the phone during fast turns.

## Software verification

The simulator capture test traverses the existing buttons, encoders and MIDI messages to reach all eleven target states. It checks the panel dimensions, band colors against the design PNGs, visible control areas and marker colors. Separate native tests check distinguishable attacks, held gates, chord rows, changing Scan, held pad lighting and audio under a held key. The build and bridge tests use local software endpoints.

Candidate SHA-256 is `DA5E9236D358DB5C6067BB16F2EE39EC48359082556C38B9B2C4626C511E2770`. The FM-1 SDK reports 186,312 bytes of program image, 80,284 bytes of data and BSS, and 320,588 bytes of pool allocation.

## Bench · owner

| Gesture | Expected on the physical FM-1 |
| --- | --- |
| Tap the kit pads in the default layout and in 3–3–2. Hold two, then release one. | Each tile follows its pad. The selected sound has a double border. Only held pads are filled. |
| Preview a file, change rows and preview another. | Selection and waveform follow the new file. The preview cursor clears at the end. |
| Open a drum waveform, hold a key, turn K1 and K2, and hold PLAY for fine adjustment. Press SEL. | Times follow their endpoints. Blue brackets identify trim and violet flags identify loop, including where endpoints coincide. Fine mode appears while PLAY is held. |
| Open Save, move to another pad, then press SEQ. | The pad number, destination map and replacement name follow the selector. SEQ cancels. |
| Play Bass over drums, toggle Mono/Poly and enable the arp. Switch to WTS, sweep Scan and open FX. | The Bass mode, arp indicator, WTS shape and chorus faceplate reflect the current settings. Check audio continuity during redraws. |
| Open a phrase with both sustained and repeated notes. Select one hit and release it. | Time runs left to right. Attacks stay distinct, the held note shows pitch and gate, and releasing it restores the bar overview. |
| Record a short Resample take in a spare slot. | The recording dot, waveform, cursor and used-capacity bar advance together. On stop, the screen shows the completed take. |

Physical OLED contrast, small-label legibility and refresh timing under audio load remain bench checks.
