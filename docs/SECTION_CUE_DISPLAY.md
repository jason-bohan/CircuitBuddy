# FM-1 cue band and kit readout

The FM-1 shows two things the bridge decides: what a section cue is doing ([ONE_INSTRUMENT_DESIGN.md §2](ONE_INSTRUMENT_DESIGN.md)) and what the Rhythm Start knob just changed on the 16-sound kit ([PARAMETER_LOCKS.md](PARAMETER_LOCKS.md)). Both are partial redraws; neither clears the whole screen.

## SysEx 108 (bridge → FM-1)

`F0 7D 43 42 6C <kind> [data] <ASCII text> F7`. 108 is not used in either direction elsewhere.

| Kind | Data | Text | FM-1 |
| --- | --- | --- | --- |
| 0 | — | `Live: Verse / Next: Fill (waiting: Engine 4)`, `Undo at next bar - Engine 4` (or `- WTS`) | Amber **CUE** band over the key-hint row (y 206–235) on the current page. It stays until another 108 replaces it. Empty text clears it; the bridge sends that clear when the rack stops (`rack.stop()`) with a cue still pending. |
| 1 | — | `Live: Fill`, `Skipped Verse - Live: Fill`, `Cancelled - Live: Fill`, `Undid last take - Engine 4`, `Nothing to undo - Engine 4`, `Undo skipped - Engine 4 changed` (or `- WTS`) | Mint **LIVE** band for 1.5 s, then the key hints come back. |
| 2 | param (0 Start, 1 cutoff, 2 drive), value 0–127 | Sound name, or `LOCK step N` | On the Kit page, a K-style readout (ring, parameter, target, value) replaces the selected-sound row (y 152–200) for 1.5 s. Mint for the base sound, lilac for a lock. |

The band repaints whenever the page repaints its key-hint row. While the Mixer, Visualizer or ARP overlay is open it waits underneath and returns with the page. The phone-display notice takes priority while it is shown.

## Bridge

`engineSlots().sections()` sends kind 0 after every launcher event while a cue is pending, and kind 1 once nothing is pending (launch, skip, cancel, Stop). The [FM-1 Undo gesture](FM1_PANEL_CONTROLS.md#undo-the-last-take) sends kind 0 while an undo waits for the bar line and kind 1 with the outcome; a dropped undo (project change, reassignment, Stop of the rack) clears the band, or puts back a still-pending cue. The band shows only the latest message: an undo and a cue landing on the same bar line show the undo. `editKitSound()` sends kind 2 after each Start or cutoff change. It uses the Rhythm sample name, or `Sound N` before a sample is assigned.

## Tests

- `tests/engines/fm1-cue-band.mjs`: which messages the bridge sends for cue, launch, skip, cancel, Stop, a base edit and a lock.
- `tests/firmware/test_cue_band.py`: the host simulator shows the band and readout, restores the row exactly, and makes no full clear.
- `tests/engines/take-undo-gesture.mjs`, `tests/engines/wts-undo.mjs` and `tests/firmware/test_undo_gesture.py`: the Undo messages on both sides.

Bench: cue Fill from the bridge with the Rhythm clock running. The FM-1 shows the amber band until the bar line, then **LIVE · Live: Fill** for about a second and a half. On the Kit page, turn Rhythm Start with and without a kit hit held.
