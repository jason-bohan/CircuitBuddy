# CircuitBuddy: one instrument, two boxes

**Roadmap proposals, not shipped features.** The FM-1 screen is the instrument's primary screen. The Rhythm is the performance surface for pads and the final audio path, not a second project to manage. Present one song, one transport, and one save outcome. Keep the optional browser or phone display useful without giving it control of the song.

For the player-facing workflow and release checks, see [One-instrument control flow](ONE_INSTRUMENT_CONTROL_FLOW.md).

## 1. Give Extended and the FM-1 independent jobs

**Mirror** remains an exact copy of the FM-1. **Extended** is a separate workspace for information that benefits from more room, not a larger copy of whatever page is open on the FM-1. The first view should be a landscape piano roll with pitch labels, individual gates, and a clear playhead. Then add a waveform with a whole-file overview and a zoomed region, and a rack overview with track, mute, and transport state. Where possible, use the existing [logical display data](SECOND_SCREEN.md); verify that a pinned track can keep receiving current data independently before promising live pinning. Follow Selection is optional, not the definition of Extended.

| Use | FM-1 | Extended display |
| --- | --- | --- |
| Edit a sound while watching the song | Kick Trim or the focused engine controls | Bass piano roll stays pinned while the FM-1 focus changes |
| Play without the editor on the panel | Optional **Visualizer**, full-screen | Keep the piano roll, waveform, or overview visible and independent |
| Play without an external display | Normal instrument pages, or Visualizer until you exit | None required |

**Visualizer is a local screen choice, not a transport mode.** Make it opt-in while using Extended, with a single clear action back to the last instrument page. The first sketch should be a beat/bar-driven animation that can run from existing timing state. Add audio-reactive motion only after measuring redraw cost and confirming the source; the FM-1's own signal is not the Rhythm's wet master. Keep important warnings visible and keep the pads, transport, and audio running. Disconnecting the monitor must not change the local page or force a restart.

- A pin is viewer-local and read-only in the first version. Turning a knob on the FM-1 or selecting another Rhythm track must not move it; selecting a view on the monitor must not change the instrument. Identify the pinned track by name or slot, not color alone.
- If the connection is lost, visibly mark the monitor stale; don't animate an old transport. On reconnect, request a fresh snapshot. If a pinned track no longer exists in the current song, show that instead of silently pinning a different track.
- **First prototype:** an independent browser view driven by simulated MIDI; the local Visualizer now ships on the panel ([firmware/visualizer-panel.h](../firmware/visualizer-panel.h)). **Pass:** pin Bass while the FM-1 edits a kick, enter and exit Visualizer without moving the pinned roll, then disconnect and reopen the monitor while playing. The audio, edit target, and transport stay unchanged, and one action returns to Kick Trim. Measure FM-1 redraw budget on the owner bench before shipping. Keep the [native iPhone work](SECOND_SCREEN.md) separate until the behavior is settled.

## 2. Cue a section without juggling two sequencers

Borrow the distinction between browsing and launching from the [OXI ONE arranger](https://docs.oxiinstruments.com/oxi-one-mkii-manual/arranger/) and the pad-driven cueing of the [MPC One guide, Next Sequence mode](https://cdn.inmusicbrands.com/akai/M22DPDC17/MPC%20X%2C%20MPC%20Live%2C%20MPC%20Live%20II%2C%20MPC%20One%2C%20MPC%20Key%2061%2C%20MPC%20Studio%20mk2%2C%20MPC%20Touch%20-%20User%20Guide%20-%20v2.11.7.pdf#page=301). Start with **one queued section** at a time, an explicit cancel, and one launch boundary: the next song bar. The FM-1 can show **Live: Verse / Next: Fill**; Rhythm pads indicate available, queued, and live states. Use text on the FM-1 as well as lighting. A section references existing saved patterns; it does not make copies or change them while browsing.

- **Gated by:** a single agreed clock/launch owner and round-trip evidence that both halves can make the same transition. If either half cannot prepare the section, leave the current section playing and show why. Don't add instant launch, per-track launch rules, or a full arranger yet.
- **Pass:** cue a new section over a two-bar drum loop and an eight-bar synth take. The two devices change together exactly once at the agreed boundary; changing focus or disconnecting Extended does not affect it. A held voice must release correctly and a repeated cue must not double-trigger.

## 3. Capture, audition, then commit a bounce

The original [OP-1 tape guide](https://teenage.engineering/guides/op-1/original/tape-mode) treats a region as something you can move into a sampler. The [Octatrack recorder guide](https://www.elektron.se/media/2026/08/Octatrack-MKII-User-Manual_ENG_OS1.40C_260827.pdf#page=48) separates auditionable recorder buffers from saved samples. Adapt those ideas to our existing Resample, trim and spare-slot flows rather than building a tape machine.

- Try **one bar → audition → choose destination → use on track**. Show source, destination, and whether the take is only in RAM. Leave the source sequence and sound intact until the user confirms. If the write succeeds but assignment does not, say so; no automatic retry or overwrite. Restore the source assignment without rewriting it.
- **Gated by:** verified save/reopen of a take and destination. First use the capture path actually available and label it **FM-1 internal** when that's what it is. A **Rhythm master** or wet-mix option is separate and waits for [routing and timing proof](LAPTOP_FREE.md); never imply the internal tap captured Rhythm effects.
- **Pass:** bounce a synth and compare playback at the original tempo, then restore the live synth. A failed save leaves the source and destination assignments intact. On hardware, check audible continuity and whether load actually drops, not just whether a file was written.

## Later: a performance layer you can drop instantly

The [OXI ONE performance guide](https://docs.oxiinstruments.com/oxi-one-mkii-manual/performance-tools/) has momentary fills; the [Octatrack scene controls](https://www.elektron.se/media/2026/08/Octatrack-MKII-User-Manual_ENG_OS1.40C_260827.pdf#page=53) separate performance parameter sets from ordinary playing. Start with a single momentary fill or one A/B pair of supported synth parameters, back to baseline on release or disconnect. No persistent automation, global FX routing changes, or crossfader emulation in the first version. This comes after cueing and note release are proven.

**Recommended order:** prototype Extended Pin first without changing firmware or storage; keep existing bench and archive work ahead of new transport or save features. Sections now queue on the next bar once both devices agree on a launch ([cue display](SECTION_CUE_DISPLAY.md)). Add the reversible bounce once the take and project can reopen together.
