# Organ

Hold a chord and turn **K1 Stops** from Flute through Warm and Gospel to Full. The picture shows the five drawbars moving into position. **K2 Rotor** runs from a slow 0.7 Hz turn to a fast 6.7 Hz spin. The stereo cabinet takes a moment to catch up. New patches open on Warm with a slow rotor.

**Try it now in the browser.** Open the engine, click **Hold chord**, then change Stops and Rotor. The virtual FM-1 keys and a connected MIDI keyboard play independent notes. The Organ feeds the virtual FM-1 insert, so you can enable Juno chorus as you play. Save and Load on the lab page recall the selected engine and both controls. [Open Organ](http://127.0.0.1:8716/?engine=organ)

**On an FM-1 running the Organ build.** For a local audition, press **HOME**, press **SEL**, turn **SELECT** to Organ and press **SEL**. To use it in a song, connect the project bridge, choose an assignable track (3–8) on the Rhythm and select **Organ** in the FM-1 engine picker. Play with the FM-1 keys. The lane has its own patch and piano roll. **REC** arms the lane. In its roll, K2 still controls Rotor. Saving the linked project keeps the note events, registration and rotor setting.

## Sound and controls

**Rhythm Start** (knob 2) controls Rotor while the bridge follows an Organ slot. Press **Sample** and release it, hold an assignable number **3–8**, turn **Start** or tap **▲/▼** until the FM-1 highlights **Organ**, then release the number to apply. Turn Start with the number released to hear the rotor. The local Organ page also accepts Start with the updated FM-1 build and bridge. In both cases FM-1 **K2** continues from the last speed. Returning to the drum kit restores the drum controls.

Buddy Grid's updated Rhythm module sends relative Start movement to the bridge. A held track number takes priority for engine selection, and a held step keeps its per-hit edit. The native Rhythm panel sends an absolute Start position on CC 22.

For the hardware redraw check, hold a chord, sweep Start, then turn K2. The rate and ring should move together while the header and drawbars stay steady. Turn K1 to change the drawbars. Switch to the drum kit and select two different rows outside the finger-pad corner to verify the waveform changes.

### Record a chord change over Buddy Backbeat in the emulator

After an overdub, stop playback and click **Undo last take** beside **Record Organ**. This brings back the previous Organ notes, gates and rotor automation while the drums keep their pattern. A recorded Rotor sweep plays with the loop; stopping returns the cabinet to its live knob setting. **Save pattern** keeps the result. Reloading starts a fresh undo history.

Open [Buddy Backbeat with Organ](http://127.0.0.1:8716/?engine=organ&pattern=buddy-backbeat). The bare link has drums only until you play Organ. **Hold chord** to audition it or open the **two-chord demo** for a take that plays automatically when you press Play. To record your own take, click **Record Organ** and then **Play pattern**. Use the FM-1 keys or click **Hold chord** and change **Chord** from F major to B♭ major while it rings. Turn **Rotor** where you want the cabinet to speed up. Click **Finish recording**, then **Release chord** to listen to the captured notes by themselves over the drums. The attacks, key releases and rotor targets snap to sixteenths. A first rotor move later in the bar also captures the opening speed so the acceleration repeats.

**Edit** shows the drawbar registration, rotor target rate, and keys for the notes being played. The rotor moves during a take or live audition, and stays still when reduced motion is enabled. **FX** offers the existing FM-1 **Juno chorus**: Enable/Bypass, Mode I / II / I + II, and Tone. Its traces show the opposite delay sweeps, not audio levels. It is the same shared insert as **FM-1 inserts**, before the Rhythm mix, not a new per-track effect. Switching tabs does not interrupt the pattern; **Rhythm Grid FX** still apply to the mix. **Stop** ends playback and releases the latched audition chord. **Save pattern** and **Reload pattern** keep the Organ take in this browser. [Two-chord example with a Rotor change on step 9](http://127.0.0.1:8716/?engine=organ&pattern=buddy-backbeat&take=rotor)

Each key drives five additive tonewheel pitches. Flute starts with the 8-foot fundamental alone. Warm adds a 16-foot bass and a 4-foot octave. Gospel introduces the upper fifth. Full brings up all five stops. The engine supports eight simultaneous voices per Organ instance. It fades in a new key and releases a lifted key independently. Rotor changes the delay and level reaching the left and right channels. In mono the pitch movement remains audible.

Open **Organ piano roll** in the lab, or press **Note** on the virtual Rhythm while Organ is selected. Pitches run vertically and each blue bar spans the note’s gate. In the **Rotor** lane, click a numbered point, then click an empty cell under its new step. **Save pattern** keeps the edit with the song. [Open the edited take with B♭ on step 9 and fast Rotor on step 13](http://127.0.0.1:8716/?engine=organ&pattern=buddy-backbeat&take=rotor&rotorStep=13&view=roll)

LOOM calls its organ Bellows. CircuitBuddy uses its own tonewheel code. The OP-1 reference informed the choice to give this engine one instrument picture whose visible controls correspond directly to its sound. [LOOM-8](https://charlesvestal.github.io/fm1-loom/) · [OP-1 field synth guide](https://teenage.engineering/_img/6275254dfb267f0004b9e832_original.pdf#page=10)

## Implementation and checks

Engine type **7**, FM-1 page **16**. Project patches contain `[stops, rotor]`, with ranges 0–3 and 0–127. The existing slot channel carries MIDI notes. Under the CircuitBuddy SysEx prefix `F0 7D 43 42`, decimal command 98 restores `slot stops rotor` and command 97 reports that payload when the performer edits a slot. Both messages finish with `F7`. The bridge archives the patch alongside the phrase. The local audition has its own patch for the current session.

The hardware engine and browser AudioWorklet compile the same C renderer. To rebuild the checked-in browser binary from the repository root with Zig 0.13:

```sh
zig cc -target wasm32-freestanding -O2 -nostdlib -Wl,--no-entry -Wl,--strip-all \
  -Wl,--export-memory -Wl,--export=init -Wl,--export=patch -Wl,--export=key_on \
  -Wl,--export=key_off -Wl,--export=render tools/organ_wasm.c -o web/organ.wasm
```

The C and WebAssembly tests exercise independent releases, registration changes while holding notes, the rotor ramp and stereo output. The native simulator tests play a dyad from the keys and play a sequenced slot with another engine selected. The bridge and project tests check slot assignment, patch validation and save/reload.

**Owner bench.** Start Buddy Backbeat, assign Organ to a spare track, and hold a chord. Sweep Stops and Rotor. Listen over the Rhythm master in stereo, release one key, then release the rest. Record a phrase, switch to the kit, save, restart and listen again. Check for clicks and watch FM-1 STATUS load and dropouts, particularly with two independent Organ lanes sounding together.
