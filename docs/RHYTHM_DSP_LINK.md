# How the Rhythm's main chip talks to its sound chip

The Circuit Rhythm has two processors. The STM32F746 main chip runs the sequencer, panel, card and USB. A Freescale DSP56724 makes every sound. The DSP56724 holds two DSP56300 cores. The main chip reaches both cores over one SPI bus, SPI2, with a separate select line for each core. This page describes that link well enough to build a stand-in for the sound chip in the [Renode Rhythm](RHYTHM_RENODE.md), and later to run the real sound program there. The goal is interoperability with the owner's own unit.

Novation does not document the link. Everything below comes from three sources, and each statement is marked with one of them:

| Mark | Source |
| --- | --- |
| **OBS** | observed on our Renode run of the unmodified 7474 application |
| **ARR** | stated in the public [Arrhythmia](https://github.com/llcoolkm/arrhythmia/tree/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30) sources at the commit CircuitBuddy pins. Arrhythmia patches the same 7474 build and drives the same functions, so its names and addresses apply directly |
| **INF** | our inference from the two above, not yet checked |

Novation's firmware, the sound program inside it and any disassembly stay on the owner's computer. This page and the tools that go with it contain only our own observations and code.

## The bus

| Fact | Mark |
| --- | --- |
| SPI2 at `0x40003800`, DMA1 stream 3 receives and stream 4 sends | OBS |
| Traffic is 3-byte frames, one 24-bit DSP word each, most significant byte first. The main chip's word functions keep a DSP word in bits 31..8 of a 32-bit value | OBS, ARR (`Q0_READ` "the word in bits 8..31") |
| One select line per core, and one ready pin per core that the main chip polls until it reads low before some transfers | ARR (`o1wait.c`: `O1_PIN`, "ready pin read"; `enginepack.c`: `ep_ldready_c` waits for both pins) |
| The DSP side is the DSP56300 serial host interface (SHI) in slave mode. Sample uploads switch it to a 16-bit bulk mode | ARR (`o1wait.c`: "a full SHI read"; `core0feed.c`: "the PCM upload runs the SHI in 16-bit bulk mode") |
| One semaphore guards the bus. A RAM cell holds the next address the bus will write to, so consecutive writes can skip the address frame. Writing `0xFFFFFFFF` to that cell forces a fresh address frame | ARR (`notetap.c`: `BUS_SEM`, `BUS_CACHE`) |

## Boot: loading the sound program

| Step | Mark |
| --- | --- |
| The main chip resets the DSP, then streams a program to each core in the DSP56300 bootstrap format: a word count, a load address, then that many 24-bit program words. Each send is `(count + 2) * 3` bytes | ARR (`carddsp.c`: `CD_RESET`, `CD_SEND` "bootstrap send (ptr, core): (count + 2) * 3 bytes") |
| Core 0 gets 8,173 words (`0x1FED`). Our run saw exactly this count as the first word on the bus | OBS, ARR (`crbc3.h`: `CRBC3_C0_W 0x1FED`) |
| Core 1 gets 14,187 words | ARR (`crbc3.h`: `CRBC3_C1_W`) |
| The bootstrap fills program memory only. The stock startup on the DSP then clears X, Y and the shared RAM | ARR (`engines-dev.md`, Memory and entry) |
| The wire time is about 25.6 µs per word | ARR (`engines-dev.md`) |

### The boot handshake

After the download the main chip waits for the DSP to say it is running. It reads one DSP word over and over until the word is not zero. There is no timeout in the stock code.

| Fact | Mark |
| --- | --- |
| The wait loop's stack holds return addresses `0x08031297` and `0x080312BD`. These fall inside the stock word read (`0x08031269`) and the stock handshake wait (`0x080312AD`, "wait for the requested zero/nonzero word state") | OBS, ARR (`enginepack.c`: `EP_XY_READ`, `EP_HS_STOCK`) |
| Each poll is the frame `80 80 2B` followed by `40 00 00`. The main chip reads the answer on MISO during the second frame | OBS |
| Answering `00 00 01` on the last byte of that pair ends the wait. The boot then carries on to USB, panel and card | OBS (`RhythmDspBusObserver` in `tools/rhythm-renode/RhythmPanelADC.cs`, used by the live USB bridge) |
| `80` in the first byte marks a read, and the remaining 16 bits are the address. Bit 15 picks Y memory over X, so the handshake word is Y:`0x002B` of the selected core | INF: the stock read takes `(core, address | Y << 15)` (ARR, `devkit_abi3.c` `dsp_read`), but the frame encoding itself is unverified |
| `40 00 00` is a dummy frame that clocks the answer out | INF |

## Running: words, mailboxes and rings

Once both cores run, almost everything goes through three stock functions:

| Function | Address | What it does | Mark |
| --- | --- | --- | --- |
| word read | `0x08031269` | `(core, address)`: returns the DSP word in bits 31..8 | ARR |
| word write | `0x080311DB` | `(core, word << 8, address)`: writes one word, no lock | ARR |
| shared write and read | `0x08031229`, `0x080314D7` | the same for the shared RAM both cores see | ARR |

Data addresses can be 17 bits or wider, for example `0x30410`. The DSP56724's shared RAM is `0x030000..0x037FFF`, one physical RAM seen by both cores in P, X and Y (ARR, `engines-dev.md`). The stock program keeps its note ring and its sample-memory mailboxes there.

### Notes

| Fact | Mark |
| --- | --- |
| Notes reach the DSP through a 16-entry ring in shared RAM at `0x30410`. Each entry is two words, so entry *p* is at `0x30410 + 2p` | ARR (`notetap.c`: `RING`, `ring_put`) |
| The main chip writes word 0 and word 1 of the entry, then the new producer index to `0x307B5`. The DSP advances the consumer index at `0x307B6`. The ring is full when `(cons - prod - 1) & 15` is 0 | ARR (`notetap.c`) |
| A note-on word 0 has `0x9` in bits 23..20. A note-off has `0x8`. The DSP channel, which is the track number minus one, is in bits 2..0. Other stock words use other classes. Arrhythmia's own engine words use `0xA` | ARR (`a1_cmd.c`: `vc_kind`, `vc_stock_ch`) |
| The rest of word 0 and all of word 1, which carry the sample slot, pitch and velocity, are not documented | unknown |
| The note path inside the main chip runs router → note mode → engine. The engine note-on (`0x08031A19`) and note-off (`0x08031A23`) produce the ring words. Five sites write the ring: slot, retrigger, on, forced off, release | ARR (`notetap.c`: `ENG_ON`, `ENG_OFF`, the five `hook_ring_*`) |
| A DSP reload clears the ring and both indices, but the main chip's copy of the producer index (`0x20006F38`) is not reset | ARR (`notetap.c`, `ring_free`) |

### Sample memory

Samples live in the DSP's external memory. The main chip manages them through mailboxes: it writes a request word, then polls until the DSP clears it.

| Mailbox | Address | Mark |
| --- | --- | --- |
| sample memory reset, request | `0x372FB` | ARR (`o1wait.c`: `MB_RESET_REQ`) |
| sample memory reset, busy | `0x37300` | ARR (`MB_RESET_BUSY`) |
| trim commit | `0x372FE` | ARR (`MB_TRIM`) |
| capture start and stop | addresses not named | ARR (sites 2 and 3) |

Slot uploads during a pack load, SysEx sample transfers and sample read-back switch the bus into 16-bit bulk mode. The main chip waits on the ready pin as it enters and leaves bulk mode, per core (ARR, `o1wait.c`, sites 6 to 10). The bulk frame format is unknown.

### Levels, effects and other settings

| Fact | Mark |
| --- | --- |
| The firmware keeps parameters in groups. Group `0x10 + t` holds track *t*'s channel parameters, group `0x17` is track 8's engine, and group `0x21` holds the global DSP settings | ARR (`plockfix.c`, `notetap.c`, `enginepack.c`) |
| One stock function pushes the global settings group to the DSP (`0x08030E2D`) | ARR (`enginepack.c`: `EP_SETTINGS`) |
| Which DSP addresses each parameter lands in, and how values are scaled | unknown |

### Timing

The DSP works in blocks of 32 frames at 48,046.875 Hz, about 0.666 ms per block. Core 0 waits for core 1 every block, and the budget is 163,840 DSP cycles per block (ARR, `engines-dev.md`, `dspload.py`). The track mixer runs on the DSP after the engines (ARR, "the stock track mixer after the return").

## What the emulator does today

The Renode Rhythm clocks the whole boot download out on SPI2 and gets past the handshake with a one-word stand-in. It then boots to USB, and the live USB bridge and the Go CR tests run on it. The stand-in answers nothing else. Every later DSP read returns zero and every write is dropped. So the emulated Rhythm makes no sound, sample loads may stall or fail, and nothing records what the main chip asks the sound chip to do.

## Roadmap

Each step ends with something we can run. The steps are in order. Estimates are working sessions of a few hours each, and get less certain further down.

| # | Step | Gives us | Estimate |
| --- | --- | --- | --- |
| 1 | **Bus recorder.** Replace the one-word stand-in with a recorder. It logs every frame with its time, core select and ready pins, and keeps the handshake answer | a raw trace of every exchange: boot, pack load, notes, knob turns | 1 |
| 2 | **Frame decoder.** An offline tool that turns the trace into reads, writes, bootstrap blocks and bulk transfers, with addresses and values. Check it against the known addresses above: ring writes at `0x30410`, producer at `0x307B5`, the mailboxes | the frame format confirmed or corrected, and a readable log | 1 |
| 3 | **Memory-backed stand-in.** Keep a word store per core and for shared RAM. Writes land, reads return what was written. It consumes the note ring and clears mailboxes the way the DSP would. Pack loads and sample uploads then finish instead of stalling | a booted Rhythm that loads packs, and a log of every note and setting it sends | 2 |
| 4 | **Protocol catalogue.** Play pads, the sequencer, each knob, mixer, FX and a pack load in the emulator. Tabulate which addresses and words each one produces | the command list for notes, samples, levels and effects, each marked observed | 2 to 3 |
| 5 | **Real sound program on a DSP emulator.** Run the boot stream that the main chip sends on the [dsp56300](https://github.com/dsp56300/dsp56300) interpreter that Arrhythmia's engine harness already uses. That needs two core instances with the shared RAM between them, an SHI slave model that does the bootstrap and word reads and writes, external memory for samples, and the block interrupt and audio output | the Rhythm's own audio, rendered to WAV from the emulator | 5 to 10 |
| 6 | **Join it to Renode.** Connect step 5 to SPI2 in Renode, keep the two clocks in step, and send the audio to the test hub | the emulated Rhythm plays its own sound in the test hub | 3 to 5 |

Steps 1 to 4 need no DSP code at all and carry little risk. Step 5 is the large, uncertain one. The dsp56300 project models the DSP56362 and DSP56303, not the 56724. The 56724's two cores, shared memory and SHI have to be added, and the stock program may use peripherals we have not seen yet. Step 5 also needs the boot stream as input, so it runs only on the owner's computer.

## Repeat

The Renode commands are in [RHYTHM_RENODE.md](RHYTHM_RENODE.md). Raw traces contain words from Novation's sound program, so keep them in the local `build/` folder and out of Git, as with the other Renode traces.
