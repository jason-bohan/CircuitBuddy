# Buddy Mixer SysEx (command 107)

Every frame is `F0 7D 43 42 6B <sub> … F7` (107 = `0x6B`). Values are 7-bit; trims are
percent, 0–100. The FM-1 side is [`firmware/mixer-state.h`](../firmware/mixer-state.h);
the bridge side is [`web/fm1-bridge.js`](../web/fm1-bridge.js) and
[`web/mixer-feed.js`](../web/mixer-feed.js).

| Sub | Bridge → FM-1 | FM-1 → bridge |
| --- | --- | --- |
| 1 | Toggle Buddy Mixer | — |
| 2 | `slot ink`: strip colour | — |
| 3 | `slot 64+delta`: Rhythm knob turns a slot trim (mixer open) | — |
| 4 | Ask whether the mixer is open | `open` (0/1): sent on every open/close |
| 5 | `mask_lo mask_hi`: slots the bridge trims natively | — |
| 6 | — | `slot trim`: a kit or Formant slot trim changed (bridge applies it) |
| 7 | Ask for a snapshot | `open selected type trim out peakL peakR` |
| 8 | `slot 64+delta`: pan an addressed WTS slot | — |
| 9 | Ask for the trim report | `t0 … t7 out`: all eight slot trims, then FM-1 Out |

## 107/9 trim report

`F0 7D 43 42 6B 09 t0 t1 t2 t3 t4 t5 t6 t7 out F7`, 16 bytes. The FM-1 sends it:

- in answer to `F0 7D 43 42 6B 09 F7`;
- when Buddy Mixer opens;
- after any slot trim or FM-1 Out change, including the reset to 100 on a project load.

Frames are at least 40 ms apart. A knob turn sends a few frames, and the last
always carries the settled values; with no change nothing is sent. The bridge asks for
one at connect, when a mixer view first says hello, after a rack engine change and
after a project load. The Visual Mixer then shows every routed slot's trim without
waiting for SELECT. It stays read-only: kit slots without a native route remain
"Rhythm mixer".
