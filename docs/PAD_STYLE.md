# Pad lighting and animation: the OXI ONE is the reference

**Decision (owner, 2026-12-12):** pad styling and animation on the Rhythm take their direction from the OXI ONE MkII. It is a reference for decisions, not a spec to copy: the Rhythm has an 8 × 4 grid, different buttons and its own LEDs. When you add or change a pad state, check how the OXI expresses the same idea first, then adapt it. If you depart from it, say why in your change.

Manual: `OXI ONE MkII Manual v2.2.5b` on the owner's laptop. Printed page numbers are 8 lower than the PDF's (printed p. 18 = PDF p. 26).

## OXI conventions worth carrying over

| OXI (printed page) | Convention |
| --- | --- |
| Grid conventions (p. 18) | Tap a pad to toggle a step; hold a pad to edit that step's parameters on the screen; hold the first pad and tap the last to tie |
| Sequencer status (p. 35) | Selected: solid white. Active: soft static colour. Muted: unlit. The selected sequencer flashes in time with the tempo |
| Pending actions (p. 35, 42) | A queued mute flashes red; a queued unmute flashes green; the change lands on release or at the punch-in quantise |
| Grid colour (p. 35) | Step pads take the colour of the selected sequencer (eight defaults) |
| Muted steps (p. 36) | Dimly lit purple |
| Gate (p. 47) | Gate is shown and edited as a column per step; ties extend a note across steps |

## Where the companion grid stands today (`rhythm-companion/grid.c`, `frame()`)

| State | Today | Relation to the OXI |
| --- | --- | --- |
| Step pads | Row in its track colour; unset steps dimmed (`>>shift`) | Same idea: colour identifies the lane |
| Held pad | Near-white | Same as "hold to edit" |
| Playhead | Brightens the step it passes: white on an empty step, a brighter track colour on a hit | OXI convention |
| Synth grid gates | Attack bright, held gate dimmer | Adapts the OXI's gate column to 4 rows |
| Notes outside the visible rows | Slow breathing pulse on the top or bottom row | Our own addition; keeps the 4-row view honest |
| Number buttons | Current page bright, others dim; a running page that is off-screen at mid brightness | Close to the OXI's selected/active split |
| Record armed | Slow pulse on the record LED | — |
| Section cue (hold Patterns) | Pads 1–2: the live section solid white, a cued one flashing green on the beat until the bar line; Patterns flashes while a cue waits | OXI pending action and selected state. The section pads appear only while Patterns is held, so they do not cover step or kit pads; the button flash replaces the grid flash after release |

Track colours stay the CircuitBuddy kit colours, so a pad on the Rhythm and its tile on the FM-1 screen match. That is a deliberate difference from the OXI's default sequencer palette.

## Open choices to settle with this reference

- Should the selected track's button flash in tempo, as the OXI's selected sequencer does?
- If track mute arrives: unlit when muted, with red/green flashes for pending mute and unmute.
- If step mute arrives: dim purple.
- Ties by hold-first, tap-last on the same row (Product 4's "extend one, then both" gesture).
