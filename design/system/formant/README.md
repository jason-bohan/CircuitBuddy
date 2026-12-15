# Formant panel

Open `/formant-preview.html` on the local web rig. Select any of the 16 Formant sounds, sweep K1 from A through U and adjust K2 Attack. The browser displays pixel strips captured from the native FM-1 simulator. The controls are local to the preview.

The title carries the preset so it remains readable while the knob is moving. The header identifies the Rhythm as the sound source and shows its native track. Overlapping lilac cross-sections and a mint lip give the vowel shape depth without using a moving camera. Each intermediate knob position interpolates the opening, and a separate marker tracks its position on the five-vowel scale. Selecting a preset changes the main scene without moving either knob or the five-vowel ruler. Kids Choir has five singers, one over each vowel, and the selected singer steps forward. Every preset has its own scene: Choir Ah and Choir Oo get different trios; Monk Om has a shrine, Tenor Ee a microphone, Soprano Oh a spotlight, Yoi Sweep a spiral, and Vowel Pluck a string bed. Robot, Whisper, Ghost, and Giant keep their own starring characters. The preset artwork does not change the sound. In the browser, Ghost floats when motion is enabled; the toggle and system reduced-motion setting can keep it still. On the FM-1 Ghost moves when Vowel changes, with no idle redraw. Mouth openings respond to Vowel. The artwork interprets the preset and control setting; it is not tracking actual notes or metering the audio.

`firmware/formant-panel.h` uses the shared panel helpers. On the FM-1, turn **SELECT** to move between four pages. Press **SEL** to step to the next preset (wraps from the last to the first).

| Panel | K1 | K2 |
| --- | --- | --- |
| Voice | Vowel | Formant Shift |
| Envelope | Attack | Decay |
| Tail/Tone | Sustain | Release |
| Texture | Bandwidth | Breath |

An unread macro shows `--` and cannot jump from an assumed starting position. Move its native Rhythm Track 8 knob once to pick up the current value. Formant stays on the Rhythm; the FM-1 panel is a controller, and its **ARP** button still opens the existing arpeggiator. The display depicts settings, not a measured signal or envelope. Entry paints the full layout; later updates paint affected bands only. The standalone browser preview uses simulated encoders and keeps Vowel and Attack side by side. For the USB bridge and matched hardware builds, see [Buddy view on the instruments](../../../docs/BENCH_FORMANT.md#buddy-view-on-the-instruments).

To regenerate the browser assets, run `python3 design/system/formant/render.py` under Linux or WSL with the FM-1 host build dependencies and Pillow installed. The script builds a temporary copy of the app with a preview frame handler. It checks that all 128 vowel positions, 128 attack values and 16 titles render distinctly, and that a vowel sweep preserves the surrounding bands. The browser composes the same character stencils and preset poses, with the ruler and other controls taken from the native stage atlas.

Sound names and the assignments of macros 1 and 2 follow the [Arrhythmia Formant guide](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines.md#formant).
