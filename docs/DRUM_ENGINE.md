# Product 3 · Polyphonic drum kit

Slot 1 holds 16 pack-local sample assignments and one pattern. A hit stores a sound number and velocity. Changing the sample for that sound changes its timbre on the next hit. Moving a finger pad changes what that pad plays on the next tap. Neither action moves a programmed step. All kit voices feed one mono mix. Slots 2–8 keep their own phrases, patches and clocks.

## Try the software kit

Open **Polyphonic drum kit → Open simulator** on the [Rhythm samples page](http://127.0.0.1:8716/rhythm-samples.html#polyKit). The simulator includes 16 demonstration samples.

1. Select **Sound 16** and **Long cymbal**. Select **Pad 1** and click **Map selected sound to pad**. Map **Pad 2** to **Sound 1 / Kick**.
2. Choose **3–3–2** and move the group with **Grid position**. **Custom** moves a single pad. Tap the cymbal, release it, then tap the kick. The cymbal continues underneath.
3. Select the cymbal, choose step 1 and click **Add hit**. Add the kick on step 2. Click **Play simulator loop**. You can add a sound to a step even if it has no finger pad.
4. Click **Save simulator project**, reload the browser, reopen the simulator and click **Reload simulator project**. The loop, all 16 assignments, the eight pad mappings and the layout return.

**Edit followed project** uses the actual pack directory and the normal bridge draft. Use the bridge's **Save full phrase to empty SD sample slot** and **Load latest SD phrase** for the rack archive. The simulator's Save button uses a separate browser save. Converting an older eight-sound draft is explicit. The bridge retains its original sound references and note-to-row mapping and picks up its saved finger layout. Existing card files are only read during restore.

## Renderer and routing

The Rhythm-side C mixer accepts read-only mono PCM at the output sample rate. Every hit gets a read pointer, remaining length and velocity. Finished voices are reused first. The ninth overlapping hit takes the oldest voice. Releasing a pad leaves its one-shot ringing. The browser AudioWorklet runs WebAssembly built from the same [C source](../rhythm-companion/drum-engine.c) used by the native tests. The FM-1 receives only the eight visible pad labels, their positions and held state for its existing Kit panel. The 44,028 bytes of free FM-1 pool from the previous build remain available.

The bridge sends a hit only after the connected Rhythm port announces a supported renderer version. The software protocol uses these hexadecimal packets. Pack IDs and sample IDs are zero-based.

| Message | Bytes |
| --- | --- |
| Renderer available | `F0 7D 43 42 59 version F7`, version 1 for shaped hits or 2 for Drive |
| One-shot hit | `F0 7D 43 42 58 pack sample velocity F7` |
| Shaped one-shot hit | `F0 7D 43 42 58 pack sample velocity start cutoff F7` (start 0–127 of the length, cutoff 127 = unfiltered; [parameter locks](PARAMETER_LOCKS.md#first-slice-kit-start-and-cutoff-2026-12-13)) |
| One-shot with Drive (v2) | `F0 7D 43 42 58 pack sample velocity start cutoff drive F7`, Drive 1–127. At zero the sender uses the plain or shaped hit. |

On a v1 endpoint the bridge bypasses Drive, preserves velocity, Start and Cutoff, and reports that fallback. The browser simulator renders all three parameters.

A new connection needs a fresh announcement. The C receiver checks the active pack and obtains the PCM from the matching entry in a 128-entry bank supplied by the host. Each live voice must retain valid PCM until it finishes or the host clears the mixer. The kit panel uses CircuitBuddy's eight pad colours, with white for a pressed pad, following [PAD_STYLE.md](PAD_STYLE.md).

**Device integration still pending.** The installed companion has the stock sample playback path. The browser endpoint implements the new hit protocol. A Rhythm host adapter must expose pack PCM, deliver these hits, send finger-pad velocity for slot 1 and call the mixer on its audio thread. The Arrhythmia DSP interface provides a custom engine on physical track 8. Access to the current pack's samples from that renderer remains to be established. The simulator does not establish an on-device voice count or DSP budget.

## Audio block ownership

One producer calls `kit_hit` or `kit_receive`. It publishes an immutable PCM pointer, length and velocity to a 32-entry ring with a release store. A full ring returns 0 immediately and preserves all accepted hits. At the start of each nonempty block, the render thread acquires the published write position once and admits that FIFO batch to the eight voices. Later arrivals wait for the next block. `kit_active` reports sounding tails at the end of the last block. Call `kit_clear` on the render thread between blocks, or after it has stopped. For pack retirement, stop new producers, wait for any producer in progress, then clear on the render side before releasing PCM. The host needs coherent memory and lock-free unsigned atomics.

## Software evidence

- The native C test checks the exact sum during a kick, the cymbal's next samples after the kick ends, natural release and oldest-voice replacement.
- The bridge test uses the real rack, Rhythm routing, archive writer/reader and compiled mixer with simulated MIDI ports and card storage. It triggers all 16 assignments, verifies the FM-1 kit labels and editor selection, compares the overlapping PCM, clears the browser draft and restores the complete project. Six assigned synth lanes release and retrigger across the next loop while the primary WTS lane receives its own note and release.
- The project-store test writes and reloads the mapped kit with two Resample takes in the other slots. An invalid map is rejected before it can replace the valid save.

To rebuild the browser mixer from the repository root (the shipped file was last built with Zig 0.15.2; 0.13 produced earlier builds):

```sh
zig cc -target wasm32-freestanding -Oz -nostdlib -fno-builtin \
  -Wl,--no-entry -Wl,--strip-all -Wl,--export-memory -Wl,--export=__heap_base \
  -Wl,--export=kit_receive -Wl,--export=kit_render -Wl,--export=kit_active -Wl,--export=kit_clear \
  rhythm-companion/drum-engine.c -o web/drum-engine.wasm
```

## Owner bench after the Rhythm adapter is available

- Run eight long samples, then add a ninth. Record which tail ends and listen at the Rhythm master for a click, stuck voice or dropout. Repeat with quiet tails and loud transients.
- Repeat with WTS and Bass playing and the FM-1 waveform updating. Log peak Rhythm DSP load and block timing from its meter, plus FM-1 load and the change in its xrun count from the phone STATUS message. The two meters measure different processors.
- Save a test project, power-cycle and compare all 16 sample IDs, the 3–3–2 position, finger mappings and sequenced hits. Check one sound outside the finger subset.
