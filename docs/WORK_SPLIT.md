# What runs where: FM-1 and Circuit Rhythm, for speed, CPU and RAM

Claude Code, 12 December 2026. Owner's request: optimise what each box does, to increase speed and lower CPU and RAM use. [LAPTOP_FREE.md](LAPTOP_FREE.md) (OpenCode) lists the 28 bridge jobs and where each moves; this page adds what each costs and proposes the split. The second owner item, FM-1 synths through the Rhythm's engine, is Codex's next task, and it lands on the same answer for the biggest RAM win (move 1).

## FM-1 memory, measured

> **These are dated snapshots, not contradictions.** The figures below were measured at different times on 12 December as the firmware changed: 17:02 before the RAM moves, then the browser-paging build, then later builds recorded in [PANEL_BENCH.md](PANEL_BENCH.md). Use the newest dated table. The Chord engine (`firmware/chord.h`, 12 voices of small state, no sample buffers) and later engines are not in any of them yet; the next device build should be measured and added here. Test counts elsewhere grow for the same reason.

From the built firmware (`firmware/build/circuitbuddy.elf`, `readelf`/`nm`, 12 Dec 17:02):

| Region | Used | Of |
| --- | --- | --- |
| Program (flash) | 183,012 B | — |
| Pool (`.pool`, large buffers) | **320,588 B** | 344,064 B (93 %) |
| Static RAM (`.bss` + `.data`) | 80,876 B | — |

The largest buffers in RAM:

| Symbol | Bytes | What it is |
| --- | --- | --- |
| `cb_samples` | 131,072 | The standalone sampler's audio (65,536 frames) |
| `track_pcm` | 98,048 | Resample takes: 383 blocks × 128 frames × 16 bit (~2.22 s at 22,050 Hz; one block went to Buddy Play layers, #639) |
| `cv_px` | 69,120 | The screen canvas: one off-screen region for `cv_blit` |
| `track_wts` | 18,312 | WTS voices on the extra tracks |
| `cb_names` | 12,288 | 128 file names × 96 bytes for the browser |
| `mr_seg`, `mr_q`, `mr_wire`, `mr_mh`, `mr_msg` | ~14,800 | USB screen mirror |
| `uo_ring`, `ua_ring`, `abuf` | 14,336 | USB audio and output rings |
| `cb_delay` | 2,048 | Chorus delay line |
| `bass_lane` | 1,652 | Bass voices and patterns |
| `phone_hashes` + pixel path | ~1,500 | Phone picture mirror |

**Two thirds of the pool, 229 KB, is audio held in FM-1 RAM** that the Rhythm can play from its own SD card.

## Browser paging and USB display builds, 12 December 2026

These are device ELF section sizes in bytes, measured with `readelf -SW firmware/build/circuitbuddy.elf`. The baseline is the ELF immediately before this change. It is slightly newer than the 17:02 inventory above.

| FM-1 build | Pool | BSS | Data | Pool free |
| --- | ---: | ---: | ---: | ---: |
| Before, 128 names and USB pixel mirror | 320,588 | 78,332 | 2,576 | 23,476 |
| Development, 16 names and USB pixel mirror | 309,836 | 78,892 | 2,576 | 34,228 |
| Default device, 16 names and logical USB display | 300,036 | 73,020 | 2,576 | 44,028 |

The default build frees **20,552 bytes of pool and 5,312 bytes of BSS**. The browser's name buffer fell from 12,288 to 1,536 bytes. Selection still spans up to 128 entries. Crossing a 16-name boundary fetches the next window from the bridge. An older bridge can still supply its full listing, from which the device keeps the selected window.

Both builds answer the logical display request on its incoming USB or BLE port. A USB browser can connect with Bluetooth off. For USB pixel debugging, build with `FM1B_MIRROR=1 python3 tools/build_fm1.py firmware`. The default manifest sets `mirror = false`. Comparing the two current builds isolates the SDK mirror cost at 9,800 pool bytes and 5,872 BSS bytes. `nm -S` confirms the mirror buffers are absent from the default ELF.

The native simulator, phone decoder and bridge suites cover port isolation, USB reconnect, page boundaries and legacy listings. **Bench** checks remain for a physical browser connection, simultaneous USB and BLE viewing, and dropout counts while scrolling during playback.

## Step 3 audit, 12 December 2026

**Decision: retain the two sample banks.** Browser **PLAY** uses a short audition. **SEL** loads the file for pitched playback across the FM-1 keyboard and 16-way slicing. **Resample → SEL (Use take)** promotes a complete take to that same playable keyboard. A 32,768-frame take at 22,050 Hz needs 65,536 bytes for one lossless mono copy. A 32 KiB budget for all sample banks cannot hold even that single copy at its current rate. Printing supplies a playable Rhythm track, but the FM-1 keyboard and slice player still read local PCM. [Sampler controls](USER_MANUAL.md)

| Bank and use | Where the firmware uses it |
| --- | --- |
| Incoming PCM for load, previews and selected regions | `app_sysex` writes chunks to the inactive bank. A completed load swaps banks. A completed region copy commits the staged PCM to the selected track after checking capacity. The previously loaded sound or take survives an interrupted transfer. |
| Short auditions and preview graphics | `app_render` reads the inactive bank for browser PLAY and for pitched held-key trim/loop monitoring. `panel_preview_wave` reads it to draw the browser preview. |
| Playable sample and slice keys | `app_render` reads the active bank across the entire loaded sample or the requested sixteenth. |
| Use take | `cb_use_take` copies the complete track take into the inactive bank and swaps it into the keyboard player. Recording and take export use the separate `track_pcm` pool. The per-take block table and restore limit also depend on `CB_FRAMES`. |

The native simulator loaded 32,768 frames with sound only in the last sixteenth. Slice key 16 produced a nonzero signal (peak 3,140 in 16-bit output). A second check recorded to capacity and verified that **Use take** published all 32,768 frames. All 56 native/phone tests and nine JavaScript suites passed.

| Default device ELF | Sample banks | Pool used | BSS | Data |
| --- | ---: | ---: | ---: | ---: |
| Before audit | 131,072 B | 300,036 B | 73,020 B | 2,576 B |
| After audit | 131,072 B | 300,036 B | 73,020 B | 2,576 B |

Both readings used the same ELF, SHA-256 `f0b0153a1f63fd8e5a2fd8585b27d3f698cd117cd8fce6e0805a9e3eab401cac`. A future reduction needs separate storage for the playable sample and an interruption-safe way to stage exact region replacements. **Bench** for that change: compare the browser audition and held-key trim/loop against the source, play the last slice, then check the phone dropout counter while previewing over a running pattern. Expect the final slice to sound and no new xruns.

## CPU

The FM-1's audio load is in the SDK (`plat_cpu_pct`: % of the render budget; `plat_xruns`: dropouts since boot), but CircuitBuddy never showed it. **It now does, on the phone:** the logical second screen sends a STATUS message once a second (`firmware/phone-display.h`, cmd 0x15; [SECOND_SCREEN.md](SECOND_SCREEN.md)). Any bench test can read the FM-1's load and dropouts without a debugger. The Rhythm's side comes from the Arrhythmia devkit's DSP meter ([RHYTHM_FIRMWARE_DECISION.md](RHYTHM_FIRMWARE_DECISION.md)).

What each box is good at: the FM-1 is a 360 MHz synthesiser with ~344 KB of pool. The Rhythm is a sampler with its own sample memory, an SD card, per-track distortion and filters, sidechain, master FX and the final mix. The split below plays to that.

## The proposed split

| Job | Today | Proposed | Why |
| --- | --- | --- | --- |
| Synthesis: WTS, Bass, Juno chorus | FM-1 | **FM-1** | What it is for |
| Kit sample playback | Rhythm | **Rhythm** | Unchanged |
| Resample takes (playback) | FM-1 RAM (`track_pcm`, 96 KB) | **Rhythm**: write each finished take to a Rhythm slot and play it on a Rhythm track | Frees 96 KB, removes their render cost from the FM-1, and the takes get the Rhythm's per-track processing: the "fatter" sound the owner wants (Codex's task) |
| Long sample audition | FM-1 RAM (`cb_samples`, 128 KB) | **On hold (owner decision).** Codex's audit: the buffer is also the playable keyboard instrument (SEL), the 16 slices and Resample → Use take (a full take is 64 KB), so it can't shrink to a preview without losing those. Options: keep it; cap it at 64 KB (one full take, shorter sampler files); or move the keyboard sampler's playback to the Rhythm | 0 KB now; 64 KB if capped |
| Effects on FM-1 synths | FM-1 chorus only | FM-1 keeps the chorus; **Rhythm** adds distortion, filter, sidechain and master FX on the resampled or routed audio | The Rhythm's engine already runs; no FM-1 cost |
| Sequencing, transport | Bridge (laptop) | **FM-1**, with the Rhythm module owning the pads (LAPTOP_FREE S5) | One clock, no laptop |
| Screen canvas | 69 KB, one region | Draw in horizontal bands (e.g. 240 × 48 = 23 KB) | Frees ~46 KB; costs more, smaller blits: measure redraw time first |
| File browser names | 128 × 96 B | A page of 16 names at a time | Frees ~10 KB |
| USB screen mirror | Always built | Release builds without it once the phone's logical screen ships | Frees ~15 KB and its CPU |
| Phone picture mirror | Pixel rows | Logical messages (done) | 315 B per page instead of ~115 KB of radio traffic |

## Order, smallest risk first

### 2026-12-12 device measurement with Chord and Organ

The release configuration, build **C7C2801B**, linked a 201,252-byte application into the 581,564-byte slot. These sizes come from the section headers of its device ELF. The linker reports 83,852 bytes of ordinary RAM including alignment, leaving 14,452 bytes there and 44,028 bytes in the pool. The image includes the native Organ engine and its panel. CPU load and dropouts require the physical unit.

| ELF section | Bytes |
| --- | ---: |
| `.text` | 194,912 |
| `.data` | 2,588 |
| `.bss` | 81,260 |
| `.pool` | 300,036 |

Organ bench ELF `build/organ-bench/build/circuitbuddy.elf` · linker checks and build ID `build/organ-bench/device.log` — local build outputs, not committed (`/build/` is ignored, so this is a bench-only path, not a link).

### Work sequence

1. **Measure.** Bench: FM-1 `cpu_pct`/xruns from the phone and the Rhythm's DSP meter for each case in the Rhythm decision plan, plus: Bass Poly with arp + WTS + two Resample takes playing; the same with the screen redrawing every frame.
2. **Resample takes move to the Rhythm** (Codex, with the audio-engine task). Then shrink `track_pcm` to what recording needs before the write.
3. **Sampler buffer reduction on hold.** The step 3 audit above identifies the local keyboard, slicing and take-promotion dependencies.
4. **File names paged and USB pixel mirror development-only.** Software checks passed. Physical checks are **bench**.
5. **Banded canvas**, only if the RAM is needed and redraw time stays inside a frame.

Each step must keep the native and bridge tests green and is checked on the bench for dropouts (xruns stay 0) before the next.

## Audio budget (M3 software)

Claude Code, 15 December 2026. This section measures the FM-1 render with every engine that can sound at once, and the Rhythm kit mixer with eight long tails. It sets a budget and caps what exceeds it. The FM-1 measurement on the device is the owner's bench check below.

**How it was measured.** [`tests/firmware/audio_budget.c`](../tests/firmware/audio_budget.c) is compiled with the host simulator's own command line (`-O2 -ffp-contract=off`, the device's float model). It includes `plat_host.c`, so it runs the real `app_render` and the real panels. The block size and rate come from the firmware: `APP_BLOCK` = 256 frames at 44.1 kHz, so the render has 5.805 ms, which is **22,676 ns a frame**. Each scenario holds its notes for 400 blocks and then releases them, with 60 more blocks timed for the tails. Every block is timed. The scenario runs 7 times. For each block position the fastest of the 7 runs is kept, which removes the host's own interrupts. The table shows the mean and the **worst block**. The bench also reads the host's clock with a chain of dependent multiplies, so the same run gives cycles a frame. [`tests/firmware/test_audio_budget.py`](../tests/firmware/test_audio_budget.py) builds it, prints the table and runs the checks.

The scenario patches are each engine's costliest settings:
- **WTS:** chorus on.
- **Bass:** Poly 4, saw-to-square morph, drive, resonance and env mod up.
- **FM:** six voices, ratio 3, depth and feedback up.
- **Chord:** three Maj7 roots, which makes 12 voices.
- **Organ:** Full registration, fast rotor, 8 voices on a lane.
- **Takes:** the 7 Resample tracks looping.

**Host timing is not device timing.** The host is a 13th-gen Intel core at about 3.5 to 5 GHz, and it is out of order. The FM-1 runs at 360 MHz (`plat_cpu_khz`), single precision, and is built `-Os`. Two device estimates are shown, and both are **estimates**:
- **Floor:** the device takes as many cycles as the host, `worst host cycles a frame ÷ 8,163`, where 8,163 is the device cycles in one frame's 22,676 ns at 360 MHz. A simpler in-order core cannot do the same C in fewer cycles.
- **Plan:** twice the floor, for `-Os`, in-order issue and memory waits.

The bench measurement replaces both. Host timings vary by about 20 % from run to run, because the host's clock and load change. The steal counts and costs in the table are deterministic.

| Scenario (budget on) | Voices | Cost | Steals | Mean ns/frame | Worst ns/frame | Host % of block | Device floor % | Device plan % |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Idle | 0 | 100 | 0 | 26.0 | 28.2 | 0.12 | 1.2 | 2.5 |
| WTS, 8 voices | 8 | 228 | 0 | 61.4 | 65.0 | 0.29 | 3.0 | 6.0 |
| Bass Poly 4 | 4 | 420 | 0 | 101.1 | 107.2 | 0.47 | 5.1 | 10.2 |
| FM, 6 voices | 6 | 400 | 0 | 90.3 | 132.1 | 0.58 | 7.0 | 13.9 |
| Chord, 12 voices | 12 | 244 | 0 | 51.7 | 59.2 | 0.26 | 3.5 | 6.9 |
| Organ, 8 voices | 8 | 332 | 0 | 67.4 | 82.3 | 0.36 | 5.5 | 11.0 |
| **M3 rig**: all five above at once | 38 | 1,224 | 0 | **285.1** | **344.6** | **1.52** | **16.3** | **32.7** |
| M3 rig + 7 Resample takes | 45 | 1,294 | 0 | 362.7 | 429.9 | 1.90 | 19.7 | 39.5 |
| M3 rig, Organ on 2 lanes | 46 | 1,456 | 0 | 363.7 | 426.8 | 1.88 | 20.6 | 41.2 |
| M3 rig, Organ on 4 lanes | 62 | 1,920 | 0 | 469.6 | 557.0 | 2.46 | 28.9 | 57.8 |
| M3 rig, Organ on all 7 lanes, **uncapped** | 86 | 2,616 | — | 592.9 | 718.9 | 3.17 | 47.5 | **95.1** |
| the same, capped | 60 | 1,872 | 26 | 416.4 | 529.0 | 2.33 | 30.3 | 60.6 |
| M3 rig + 7 takes + 6 WTS lanes of 8, **uncapped** | 93 | 2,404 | — | 564.2 | 682.7 | 3.01 | 44.6 | **89.3** |
| the same, capped | 74 | 1,927 | 19 | 443.0 | 517.2 | 2.28 | 33.7 | 67.4 |
| Everything: 16 WTS, 6 WTS lanes of 16, Organ on 7 lanes, takes, **uncapped** | 169 | 4,340 | — | 1,059.7 | 1,244.2 | 5.49 | 69.0 | **138.0** |
| the same, capped | 63 | 1,616 | 106 | 377.0 | 534.7 | 2.36 | 35.4 | 70.8 |

**A full panel repaint**, measured as `app_redraw` and then `app_frame`, takes 47 to 69 µs on the host for every engine page and the visualizer. The FM page and the Engines page cost the most. A repaint runs in the main loop, which the audio interrupt pre-empts, so it does not add to the block. It does share the CPU: at one repaint per 16 ms UI frame, the device estimate is **4.9 % (floor) to 9.8 % (plan)** of the CPU.

**The budget is 70 % of the block.** The other 30 % pays for:
- the UI, with up to ~10 % for a full repaint every frame (planning estimate);
- the 2 kHz USB interrupt, which nests inside the render, together with MIDI, BLE and the phone link;
- the uncertainty of a host-to-device estimate.

A render that hits 100 % drops a block, so 70 % is the highest share that keeps a full screen and the radios running without an xrun.

**What exceeds it.** By the planning estimate, the M3 rig uses 33 % of the block. That stays true with the 7 takes and up to 4 Organ lanes (58 %). Everything in the M3 milestone fits without a cap. Two engines have no voice pool of their own: the Organ, with 8 voices on each of 7 lanes, and the WTS lanes, where any held pitch on 6 lanes is a voice. These two go past the line:
- Organ on all 7 lanes: 95 %.
- 6 WTS lanes of 8 voices: 89 %.
- Everything at once: 138 %, which would drop audio.

Bass (8 voices), FM (6) and Chord (12) are bounded by their own pools.

**The cap is a cross-engine steal that releases cleanly.** [`firmware/voice-budget.h`](../firmware/voice-budget.h) runs once per block after every engine has chosen its voices. `app_render` gains one call, and the WTS lanes now choose their voices after it. It adds about 1.7 KB of RAM: 16-bit ages, flags and Organ tokens.
- **Cost:** it adds up what is sounding in cost units. A unit is a host cycle a frame. The weights are VB_WTS 16, WTS lane 25 + 20 a voice, Bass 80, FM 50, Chord 12, Organ lane 40 + 24 a voice, take 10, and base 100. These were measured by the bench, and the Cost column above is this sum.
- **Steal:** while the sum is over `VB_BUDGET` (2,000), it releases the **oldest** held Organ voice or WTS-lane voice.
- **Release:** a stolen voice goes through its engine's own release, 18 ms for the Organ and the note-off fade for WTS, so it does not click. Its key plays again at its next note-on.
- **No double steals:** a stolen voice that is still fading is not counted, so one overload never steals twice.
- **Notes that never sounded:** a voice stolen in the block it starts costs nothing, because the WTS lanes now pick their voices after the budget.

`VB_BUDGET` = 70 % × 8,163 device cycles ÷ 2 (planning) ÷ 1.4. The divisor 1.4 is the worst block's measured excess over the model's cost. With the cap on, the heaviest combinations sit at 61–71 % by the planning estimate.

The test proves the cap on the host:
- The M3 rig and the 4-lane Organ steal nothing.
- Every over-budget combination is held under the budget.
- Organ on 7 lanes fits until 6 WTS lanes of 8 arrive. Then 41 Organ voices, the oldest, are stolen, and all 48 new WTS notes sound.
- Each stolen voice falls at exactly the Organ's release step (0.00126 a frame), with none cut. All are silent in 23 ms.
- No stolen voice is stolen again.
- A one-voice steal, measured against the same scene with no steal, has a largest frame-to-frame step of **0.0018** of full scale. Cutting the same voice gives **0.044**, a 24 times larger step.

**Rhythm kit mixer.** [`tests/firmware/kit_budget.c`](../tests/firmware/kit_budget.c) runs `rhythm-companion/drum-engine.c` in the Arrhythmia engine's 32-frame blocks at 48 kHz, which allows 20,833 ns a frame. The kit has 16 sounds, with tails up to 2.4 s.

| Kit scenario | Voices | Mean ns/frame | Worst ns/frame | Host % of block |
| --- | ---: | ---: | ---: | ---: |
| Idle | 0 | 3.6 | 3.7 | 0.018 |
| 8 long tails | 8 | 9.8 | 13.2 | 0.063 |
| 8 long tails, each with a cutoff lock (low-pass on) | 8 | 11.5 | 15.1 | 0.072 |
| 16 hits on one step, filtered (8 sound, 8 replace the oldest) | 8 → 4 | 8.8 | 15.1 | 0.072 |

The mixer is bounded at 8 voices by `KIT_VOICES` and needs no cap. It runs on the Rhythm's DSP56300, a different processor with a different instruction set. Host cycles say nothing about its cost there, so **no device estimate is given**. The figure that matters is the engine-span allowance: 65,626 cycles per 32-frame block, or 2,051 cycles a frame ([RHYTHM_FIRMWARE_DECISION.md](RHYTHM_FIRMWARE_DECISION.md)). That is for the bench.

### Bench: audio budget on the device (owner)

These are physical checks. Nothing here installs anything. Read `cpu` (`plat_cpu_pct`, % of the render budget) and `xruns` from the phone's second-screen STATUS ([SECOND_SCREEN.md](SECOND_SCREEN.md)). Note `xruns` before each step.

1. **Idle.** Transport stopped, nothing held. Record `cpu`. Expect a few %.
2. **M3 rig.** Play these together:
   - WTS: hold 8 keys, chorus on.
   - Bass on Poly 4: hold 4 notes, with Drive, Resonance and Env Mod up.
   - FM: 6 notes, with depth and feedback up.
   - Chord: three held roots on Maj7.
   - Organ: 8 notes on Full with the fast rotor.

   Hold them for 30 s. Record peak `cpu`, and whether `xruns` changed. Expect **at most 70 %** and no new xruns. This table plans for about 33 %.
3. **The same with the screen redrawing.** Run the Rhythm's clock. Hold **LFO** for half a second to open the Visualizer, which follows the clock, and repeat step 2. Then, still holding, change pages between FM, Engines and Organ: each change is a full repaint, and these are the costliest pages. Expect `cpu` within a few points of step 2, and no new xruns.
4. **Organ on every lane.** Put Organ on all six tracks plus the standalone lane. Hold 8 notes on each from the bridge, and listen. Expect no dropouts. Expect the oldest notes to fade out (budget steals) rather than click. Record peak `cpu`.
5. **Rhythm kit.** Hit eight long tails (cymbals, rides, open hats) with step 2 running. Then hit a ninth. Read the Rhythm's DSP meter as well as the FM-1's `cpu`. Expect no click where the oldest tail is replaced.

Report the four `cpu` figures. If step 2 or 3 reads above 70 %, or step 4 drops audio, lower `VB_BUDGET` in `firmware/voice-budget.h` in proportion: new = 2,000 × 70 ÷ the measured %. If the bench reads far below the plan, the budget can rise the same way.

## Not decided

- How much pool to give back, and to what: more WTS voices, longer recording, or a 16-sound kit's state on the FM-1 (Product 3).
- Whether the FM-1 should raise its clock to 396 MHz (`cpu_clock = 396` in `fm1.toml`; `plat_cpu_396`). Only if measured load needs it: heat and battery are the costs.
