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
| `track_pcm` | 98,304 | Resample takes: 384 blocks × 128 frames × 16 bit (~2.23 s at 22,050 Hz) |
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

Both builds answer the logical display request on its incoming USB or BLE port. A USB browser can connect with Bluetooth off. For USB pixel debugging, build with `FM1B_MIRROR=1 python3 platform/fm1-base/tools/build.py firmware`. The default manifest sets `mirror = false`. Comparing the two current builds isolates the SDK mirror cost at 9,800 pool bytes and 5,872 BSS bytes. `nm -S` confirms the mirror buffers are absent from the default ELF.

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

## Not decided

- How much pool to give back, and to what: more WTS voices, longer recording, or a 16-sound kit's state on the FM-1 (Product 3).
- Whether the FM-1 should raise its clock to 396 MHz (`cpu_clock = 396` in `fm1.toml`; `plat_cpu_396`). Only if measured load needs it: heat and battery are the costs.
