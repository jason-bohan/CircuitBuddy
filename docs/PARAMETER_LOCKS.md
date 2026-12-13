# Make the knobs playable, then make them lockable

This is the planned behavior, not a list of shipped mappings. Start with the [existing Note grid gestures](SEQUENCER_GESTURES.md): Length changes a held note's gate, and FM-1 K2 sets a WTS Scan lock for one pitch. The Organ bridge already gives Rhythm Start a different job, Rotor, in the [Organ sound view](ORGAN_ENGINE.md#sound-and-controls). Preserve those working gestures and verify the rest of the physical controls before remapping them.

## One gesture, two scopes

- **Sample view, nothing held:** turn a knob to change the selected sound or engine's base value. Show its name and value on the FM-1 and let the player hear it. Rhythm labels should stay literal where practical; where an engine gives a knob a different job, show the actual destination, such as **Start → Rotor**.
- **Note grid, one note or hit held:** turning a supported control writes a lock to that specific note or drum hit, not its sound default. Keep bar, step, pitch or drum lane pinned across the playhead and show the target, parameter and value. Clearing one lock should restore the inherited sound without deleting the note, other locks or automation.
- **Note grid, nothing held:** change the track or sound default, not the step under the playhead. Recording knob movement as lane automation is a separate, explicit action; preserve the existing recording gesture.
- **Unsupported control:** show why, such as **Chorus tone · shared insert**, rather than silently ignoring it or editing the whole track by surprise. Respect a native control that already works, including when returning from a synth to drums.

Borrow the OXI's distinction between a lane's default and values written on the grid, not its menu structure or grid size. See its [modulation guide](https://docs.oxiinstruments.com/oxi-one-mkii-manual/modulation/).

## First gap to reproduce

Buddy Grid's encoder handler emits relative Start movement when no pad is held. The bridge uses it for Organ Rotor, then drops that relative message for other engines; the assignable WTS Scan handler takes the stock panel's absolute Start instead. Test that contrast first: one tick on Rhythm Start should change Scan on the selected assignable WTS slot in Sample view. Holding a note must not change the base Scan, and Organ Rotor and the engine-selection gesture must still work. This is a source-level finding, not a device test. See [the module input](../rhythm-companion/grid.c) and [the bridge routing](../web/engine-slots.js); coordinate with the active WTS archive work before editing the bridge.

## Order of work

| Slice | Start here | Proof |
| --- | --- | --- |
| 1. Knob coverage | Inventory the eight Rhythm encoders in Sample and Note, and FM-1 controls on representative drum, resample, WTS and Organ pages. Trace input, displayed value and audio destination. Record each as working, missing, or intentionally reserved, including modifier and selected engine. | Pick one missing sound edit and wire it end to end in the simulator. Turning it changes the selected sound and its readout; selecting another sound and returning restores the right values. Switching back to drums preserves their native behavior. |
| 2. Multiple locks on one hit | Keep the proven WTS Scan lock as a reference. First prototype **sample start and low-pass cutoff** on one kit hit in the simulator. Use stable parameter IDs with a range and scope per destination; store only values that are actually locked. Expose the engine's useful controls in compact groups, not permanent extra knobs or a full-screen list. | A two-hit loop has both locks on the first hit. Clear just cutoff and prove Start still applies. The unlocked hit and another lane match their baseline, even across a bar boundary with a pad held. Old Scan-only material still loads unchanged. |
| 3. Effects with the right scope | Add per-hit or per-voice controls only where the engine has an independent audio path. For a shared insert or send with tails, start with clearly labeled **track/mix automation** only where its actual owner exposes a control. Examples to evaluate: track delay send and the shared Juno chorus tone. | Two overlapping notes retain their respective per-voice settings. A shared effect move does not masquerade as a single-note lock or reset tails. Stop and restart restore the intended baseline, with no stale events. |
| 4. Save and performance | Extend the existing project/phrase path. New lock data must survive reopening or be explicitly unsupported, never become unrelated parameters. Keep route names and ranges stable. Measure how many simultaneous locks the pair can dispatch without audio dropouts before setting hardware limits. | Reopen an eight-bar phrase with several locks from a spare project, verify legacy material, and compare rendered audio at the wrap. Keep simulator assertions separate from owner CPU, latency and physical pad tests. |

The goal is a wide catalog of useful controls, with the same gesture for setting or clearing them. Don't imply every physical knob has a destination on every engine or that a shared effect is a private insert.
