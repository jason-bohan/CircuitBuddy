# Circuit Rhythm firmware: options, evidence and benchmark plan

Claude Code, 12 December 2026. Prepared for the roadmap's architecture checkpoint after Products 1–2. The owner is open to a brand-new Rhythm firmware if the evidence calls for it (ROADMAP.md, 2026-12-12). This page says what evidence decides it and how to collect it in one bench session.

## The three paths

| | A · Stock + bridge | B · Module on Arrhythmia | C · New Rhythm firmware |
| --- | --- | --- | --- |
| What runs on the Rhythm | Novation 2.0.1 unchanged | Novation 2.0.1 patched by [Arrhythmia](https://github.com/llcoolkm/arrhythmia), plus `cbuddy.mod` | Our own image for the whole instrument |
| Exists today | Yes: sample editor, kit follow, phrase archive through the laptop bridge | Yes: `rhythm-companion/grid.c` has run on devkits 7228 and 7474 (pad grid, page buttons, pattern writes into the native project via `MC_PW_WRITE`) | No |
| Laptop needed to perform | Yes, for anything beyond stock MIDI | Not for the grid; still for file transfer until a module can reach the card | No |
| Owns the audio engine, SD and pads | Novation | Novation, with module hooks | Us |
| Cost | Done | Weeks per feature, bounded by the host API | Months to years. Needs reverse-engineering of the codec, pad matrix, SD, USB and DSP, with no Novation source. |
| Install risk | None | Patches the official file on your machine; needs firmware 2.0.1 build 5706 with bootloader 4799; back up the card first | Highest: a new image for an unsupported target, and recovery depends on the bootloader |
| Redistribution | Free | Our module is MIT; the patcher never ships Novation code | Must not contain Novation code; clean-room only |

**Default: B, with A as the fallback when no module host is installed.** C is warranted only if the bench shows a hard blocker in B that no module or host change can remove.

## What would force C

Any one of these, measured, makes B a dead end for the product as specified:

1. **Kit polyphony.** Eight overlapping one-shots plus a ringing cymbal on the native engine already exceed the DSP budget (Product 3's exit test), *and* the host gives a module no way to add voices.
2. **No path to the card.** A module cannot read or write an arbitrary file on the SD card, and the host has no hook for one. In that case Product 5's one-card save and Product 6's laptop-free performance are impossible on B.
3. **Module RAM.** The module's state must fit below `0x3d0 - MC_RAM` (checked by `_Static_assert` in `grid.c`), which is under 1 KB today. That cannot hold the eight-track phrase cache that Product 4 needs. Before choosing C, ask whether the host can map a larger region.
4. **Input latency.** At the host's ~94 Hz frame (about 10.6 ms), a pad tap to FM-1 note takes more than one clock tick (25 ms at 100 BPM / 24 PPQN) end to end.

If none of these holds, B ships everything on the roadmap at a fraction of C's cost and risk.

## Active-pack PCM adapter audit

**Decision, 12 December 2026.** The released Arrhythmia 0.3.3 interface cannot connect the [16-sound, eight-voice kit](DRUM_ENGINE.md) to the active pack. It can run a custom renderer on a Rhythm track. The missing operation is resolving an assigned pack slot to readable sample frames with a known length, format and lifetime. Keep path B as the first candidate, with an extension to the Arrhythmia host. A whole new Rhythm firmware becomes relevant if a host extension cannot safely expose the audio or the resulting mixer misses its deadline on hardware.

### Where the sample path ends

- **Pad to engine.** The Sample page can select 16 engine sounds. Source 8 latches that engine-local sound number at note onset. The module can audition a native track's bound sound, but the audition call returns no audio for a custom voice to mix. The pack loader counts the 128 sample-slot results and binds the control-side sound selection when loading finishes. It does not publish a pack slot directory to the DSP. [Engine sound slots](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines-dev.md#sound-slots-and-starting-sounds) · [Pack completion](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/patches/src/enginepack.c#L676-L757)
- **Engine to PCM.** The DSP has stock-owned external sample memory, but the public engine interface supplies neither a bounded read handle into it nor a streaming reader. The three granted internal windows total 6,288 24-bit words. The proposed engine bank table facility is for engine-owned data, and the current loader refuses table descriptors and the DATA capability. ABI 0x302's factory-sound query returns FM parameters. None of these paths resolves a WAV in the active pack. [Engine contract](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines-dev.md) · [Production platform policy](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/tools/abi3_usb_policy.json)
- **Onset to voice.** Platform 1 admits at most four host-addressed lanes. An engine could maintain eight internal one-shot tails if the host delivers each hit and the engine handles lane reuse, release and kill correctly. That needs a separate routing test even after sample access exists. [Loader admission checks](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/patches/src/cre3.h#L204-L228)

### Offline evidence

At SDK revision `9f4a5e2d`, the SDK's `engine_file.py check3` marked its unchanged `web/engines/303.dse` statically eligible. I also compiled the SDK's production `cre3_header()` and ran the following cases in host memory with platform 1's qualified policy. The variants exercise header admission only.

| Header input | Observed loader result |
| --- | --- |
| Unchanged 303 control | Accepted (0) |
| Drum class, 16 sound slots, four lanes | Accepted (0) |
| Same drum header, eight lanes | Rejected at check 7 |
| Eight lanes with LANES8 requested | Rejected at check 5 |
| DATA requested, tested with ABI 0x300 and 0x302 | Rejected at check 5 |
| One table descriptor | Rejected at check 12 |

**Kit DSP load remains unmeasured.** The emulator runs DSP56300 engine code against supplied memory and a mixer stub. Injecting a test cymbal there would bypass the pack lookup and external-memory traffic that decide feasibility. The published 65,626 cycles per 32-frame block is the platform's engine-span allowance including shim overhead. The whole-core budget is 163,840 cycles per block. Neither figure is an observed mixer cost. [Emulator scope](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/tools/dsp/emulator/README.md) · [Meter and budget](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/dev/dsp-meter-and-budget.md)

### Owner bench for this decision

1. **Baseline on the installed build, read-only.** Record the host build and available meters. Use existing pack sounds and live pads with Record off. Capture a long cymbal alone and then with a kick. Measure idle, one hit and overlapping stock voices, then repeat with FX. Read accumulated DSP meter values after stopping. Label these recordings and per-core means/peaks as the stock baseline. This check needs no project save or card write.
2. **Prove the host read interface when available.** Require a pack identity or generation, slot number, frame count, format/rate and an immutable sample view or bounded stream. Resolve all 16 assignments, include a high-numbered pack slot and test an empty slot separately. Compare a distinctive late transient against the source. Switch packs and reload while a tail is active. Check that the previous sample is retired safely and the next hit uses the new assignment.
3. **Measure the actual adapter.** On one logical drum track, compare one, four and eight overlapping hits with all seven other engine slots running. Retrigger across host lane reuse, listen for the cymbal tail through the kick, then add a ninth hit and check the intended oldest-voice steal and any clicks. Repeat with FX. Record peak engine span and overruns, both cores' mean and peak load, read stalls and audible dropouts. At unity pitch, eight mono 16-bit voices consume 512 source bytes per 32-frame block (about 0.77 MB/s at the engine rate), before format conversion or interpolation. Check worst-case reads against the block deadline. Phone STATUS measures the FM-1 separately.

## Bench session (owner, about 60 minutes)

Use a spare SD card, or back up the whole card to the laptop first. The Arrhythmia SDK in `build/product4-sdk/` includes `tools/dspmeter.py` to build or extract the meter and `tools/dspload.py` to read an installed meter. It also includes `tools/levelmeter.py` for audio levels and `tools/capture.py` for the latency test. Record the Arrhythmia release and devkit build number: ______

| # | Measure | How | Record |
| --- | --- | --- | --- |
| 1 | DSP idle and with Buddy Backbeat playing | Read the devkit DSP meter, transport stopped, then playing | __ % / __ % |
| 2 | DSP at eight overlapping kit voices | Program all eight drum tracks on step 1 with long samples (a cymbal on 8); play at 100 BPM | __ % peak; any dropout? |
| 3 | DSP with FX | Repeat 2 with reverb and delay on, and Grid FX engaged | __ % peak |
| 4 | Module RAM ceiling | Read `MC_RAM`, the module region size and any larger region the SDK documents | __ bytes |
| 5 | Module file access | Search the SDK for an SD read/write call; if there is one, time writing and reading back 64 KB from a test module | present? __ ms / __ ms |
| 6 | Pattern write round trip | Time `MC_PW_WRITE` of one 16-step clip until `MC_PW_OK` | __ ms |
| 7 | Pad → FM-1 latency | Record both audio outs into the laptop; tap a pad that triggers an FM-1 note; measure the offset across 20 taps | median __ ms, worst __ ms |
| 8 | Bulk transfer during play | Fetch one sample over USB while the pattern plays; listen for timing slips | slips? |

Paste the filled table back into the chat or commit it as `docs/bench/rhythm-<date>.md`. The deciding agent then applies the "what would force C" list above and records the decision in ROADMAP.md.

## If the answer is C

Start with a feasibility spike, not the product. Bring up the pads, LEDs and one audio voice on a second, spare Rhythm. Prove that recovery through the bootloader works before touching the owner's main unit. Use clean-room notes only: never copy, disassemble into the repo, or redistribute Novation firmware. A new image is also the one place where the implementation language is open: weigh Rust (memory safety for a long-lived, network-free instrument; embedded-hal and RTIC/Embassy) against C (the hardware's vendor examples and the existing module code) during the spike, once the MCU is identified.

## Sources

- Arrhythmia project and releases (patcher for firmware 2.0.1 build 5706 / bootloader 4799; the devkit adds a DSP load meter, module loader and SDK): [github.com/llcoolkm/arrhythmia](https://github.com/llcoolkm/arrhythmia), [release 0.1.1](https://github.com/llcoolkm/arrhythmia/releases/tag/v0.1.1)
- Circuit Rhythm storage (microSD, 32 packs of 128 samples): [Novation product page](https://www.novationmusic.com/circuit/circuit-rhythm)
- Repository evidence: `rhythm-companion/grid.c` (module RAM budget, `MC_PW_*` pattern writes), README §"Sequencing and optional Rhythm firmware", manual §"Earlier Rhythm companion (host 7228)" and §"Editing Buddy Backbeat on the Rhythm (host 7474)".
