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
| Each frame is its own transfer. PD9 goes low before the frame and high after it, so PD9 is the select line for everything after boot. A read is one 6-byte transfer | OBS (first capture) |
| PD0 pulses before every command frame (every read and every write address) and never before a data word. Our decoder tells commands from data by this pulse | OBS (first capture) |
| The DSP side is the DSP56300 serial host interface (SHI) in slave mode. Sample uploads switch it to a 16-bit bulk mode | ARR (`o1wait.c`: "a full SHI read"; `core0feed.c`: "the PCM upload runs the SHI in 16-bit bulk mode") |
| One semaphore guards the bus. A RAM cell holds the next address the bus will write to, so consecutive writes can skip the address frame. Writing `0xFFFFFFFF` to that cell forces a fresh address frame | ARR (`notetap.c`: `BUS_SEM`, `BUS_CACHE`) |

## Boot: loading the sound program

| Step | Mark |
| --- | --- |
| The main chip resets the DSP, then streams a program to each core in the DSP56300 bootstrap format: a word count, a load address, then that many 24-bit program words. Each send is `(count + 2) * 3` bytes | ARR (`carddsp.c`: `CD_RESET`, `CD_SEND` "bootstrap send (ptr, core): (count + 2) * 3 bytes") |
| PD6 pulses low twice for about 55 ms each, ending 1.05 s after power-on: most likely the DSP reset | OBS (boot structure) |
| PD9 selects core 0 and PD8 selects core 1. During a bootstrap load the select stays low for the whole block. Each core first gets a small loader at P:0, then its main program, all as count, address, words | OBS (boot structure) |
| Core 0: 8 words, then 8,173 words (`0x1FED`). Core 1: 64 words, then 14,187 words (`0x376B`). The order is core 0 loader, core 1 loader, core 0 program, core 1 program. Core 1's count word goes 93 µs before the rest of its block | OBS, ARR (`crbc3.h`: `CRBC3_C0_W`, `CRBC3_C1_W`) |
| After the loads, every frame gets its own select pulse on PD9, and PD8 is never selected again. Everything after boot goes to core 0, and core 0 reaches core 1 through the shared RAM | OBS (boot structure), INF |
| The bootstrap fills program memory only. The stock startup on the DSP then clears X, Y and the shared RAM | ARR (`engines-dev.md`, Memory and entry) |
| The wire time is about 25.6 µs per word | ARR (`engines-dev.md`) |

### The boot handshake

After the download the main chip waits for the DSP to say it is running. It reads one DSP word over and over until the word is not zero. There is no timeout in the stock code.

| Fact | Mark |
| --- | --- |
| The wait loop's stack holds return addresses `0x08031297` and `0x080312BD`. These fall inside the stock word read (`0x08031269`) and the stock handshake wait (`0x080312AD`, "wait for the requested zero/nonzero word state") | OBS, ARR (`enginepack.c`: `EP_XY_READ`, `EP_HS_STOCK`) |
| Each poll is the frame `80 80 2B` followed by `40 00 00`. The main chip reads the answer on MISO during the second frame | OBS |
| After the loads the main chip writes tables to core 0 (X:`0x0c00`, `0x2000`, `0x1600` and shared `0x30200`, a few hundred words each), then polls the boot status. Answering `00 00 01` on the last byte of that pair ends the wait. The boot then carries on to USB, panel and card | OBS (`RhythmDspBusObserver` in `tools/rhythm-renode/RhythmPanelADC.cs`, used by the live USB bridge) |
| `80` in the first byte marks a read, and the remaining 16 bits are the address. Bit 15 picks Y memory over X, so the handshake word is Y:`0x002B` of core 0 | OBS (frame format below), ARR (`devkit_abi3.c` `dsp_read` takes `(core, address | Y << 15)`) |
| About 160 ms later the main chip resets sample memory (mailboxes `0b 7300`, `0b 72fb`), writes 512 words at shared `0x30000`, sends 8 stop entries through the note ring and writes 25 of the 32 words of each track's block. Background polling of Y:`0x002F` starts 1.39 s after power-on | OBS (boot structure) |

## Frame format

| Frame | Meaning | Mark |
| --- | --- | --- |
| `8b aaaa`, then `40 00 00` | read one word. Bit 7 of the first byte means read. The DSP answers on MISO during the `40 00 00` frame | OBS |
| `0b aaaa`, then data words | write. Each data word goes to the next address. When the next write follows on, the main chip sends only the data word and skips the address frame | OBS, ARR (the address cache) |
| low nibble `b` of the first byte | address bits 17..16 plus one more bit: `0b 0410` is the note ring that Arrhythmia calls `0x30410` in shared RAM | OBS, ARR |
| low nibble `0` of the first byte | core-local memory. Bit 15 of the address picks Y over X: `80 802f` reads Y:`0x002F` | OBS, INF |
| the PD0 strobe | core 0 tells a command word from a data word by ESAI port C pin 8, a GPIO input it reads in its SHI receive handler. Held high from each command frame to the next data frame, the tables land, the boot status read answers `000001` and replies go out on HTX; without it the core treats every word as data. Core 0 drives pin 9 as an output | INF (`tools/rhythm-dsp-emu`, `--strobe pc8`) |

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
| A note-on entry is word 0 = `9t vv 0t`, word 1 = `00 00 00`: `t` is the track minus one and `vv` the velocity. Track 1 at velocity 100 is `90 64 00`, track 2 is `91 64 01` | OBS |
| Before each note-on entry the main chip writes `0000ff` to local X:`0x0095 + t` | OBS (meaning unknown) |
| After the entry it writes the new producer index to `0b 07b5`. When its copy says the ring is full it first reads `0b 07b6` (consumer) and `0b 07b5` | OBS |
| The ring is exactly 16 entries, `0b 0410..042f`. With the consumer index reading 0, the firmware treated the ring as reset, wrote the 16th note at `0410` and set the producer to 1. When the stand-in answered 15 for both indices, it wrote entry 15 at `042e` and wrapped the producer to 0 | OBS (recorder and stand-in runs) |
| Stop sends one entry per track: word 0 = `8t 00 0t`, word 1 = `00 00 03`, then one more for track 1 | OBS |
| A MIDI note-off on a one-shot drum track sends nothing | OBS |
| Word 1 of a note-on carries the pitch in its top byte, as signed semitones from note 60: note 48 gives `f4 00 00`, note 60 `00 00 00`, note 72 `0c 00 00` | OBS (catalogue run) |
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
| A CC on track 1 writes one word into a block at `0b 07c8..07db`, listed below. The value is the CC value, 0 to 127, except where noted. A CC that does not change the value sends nothing | OBS |
| CC 8 (sample slot) and CC 16 first queue a stop entry (`80 00 00`, `00 00 03`) for the track | OBS (catalogue run) |
| Program change, CC 123 and every other CC from 1 to 119 send nothing to the DSP | OBS (catalogue run) |
| Each track has a 32-word block: track *T* starts at `07c8 + 0x20 × (T − 1)`, so track 8's block is `08a8..08c7`. Level, pitch and filter sit at the same offsets on all 8 tracks | OBS (tracks run) |

Track 1's block, from the catalogue run. Add `0x20` per track:

| Address | CC | Notes |
| --- | --- | --- |
| `07c8` | 8 | sample slot |
| `07c9` | 12 | stepped: 100 sends 2 |
| `07ca`..`07cd` | 14, 15, 16, 17 | switches: 100 sends 1 |
| `07ce` | 21 | pitch, clamped to 4..124 |
| `07cf`, `07d0` | 22, 23 | sample start and length, coarse |
| `07d1` | 24 | |
| `07d2` | 25 | distortion |
| `07d3` | 26 | |
| `07d4`, `07d5` | 27, 28 | filter, resonance |
| `07d6`, `07d7` | 86, 87 | sample start and length, fine |
| `07d8` | 29 | level |
| `07d9` | 30 | pan |
| `07da`, `07db` | 31, 32 | reverb and delay sends |

### Timing

The DSP works in blocks of 32 frames at 48,046.875 Hz, about 0.666 ms per block. Core 0 waits for core 1 every block, and the budget is 163,840 DSP cycles per block (ARR, `engines-dev.md`, `dspload.py`). The track mixer runs on the DSP after the engines (ARR, "the stock track mixer after the return").

### Background polling

About every 3.9 s the main chip writes `004189` to Y:`0x0113..0x0115` of the selected core, whatever the input (OBS).

Even when nothing happens the main chip reads Y:`0x002F` of the selected core about 6,600 times a second, and reads shared `0x371D5` and `0x30001` every 9 to 18 ms. The stand-in answers 0 to the first two and the firmware carries on. `0x371D5` is the slot the DSP is recording into: the live cores answer `0x80` (idle) throughout. Answered 0, the main chip saw slot 0 start recording at its first poll (the edge detector at `0x0802F204`, state machine `0x200484F0`) and rewrote slot 0 on the card, which is what `--skip 0x0803cc78` used to hide; the stand-in now answers `0x80` until the main chip writes the word. During the boot download the main chip also writes PB10, PB11 and PB12 low and PE1, PE7, PE8 and PE9 high (OBS). Which of those reset the DSP or pick the boot mode is not yet known.

### Later downloads and the sample requests

With a card the main chip downloads the DSP program three times (about 0.50, 1.07 and 1.76 s). Each download starts with one uncommanded transfer of 30 bytes (count, address and 8 words), then the long program transfer. By default the stand-in answers the boot status (Y:0x002B) with 1 only once, as the live bridge has always done. `ReadyAfterEveryDownload` (dsp_trace `--ready-every-boot`) answers it again after each 30-byte preamble. Measured on a card run with it on (2026-12-23):
- After download 2 the main chip polls X:0x4E90..0x4E97 for 277 ms; they stay 0 and it downloads a third time.
- After download 3 it reads the card: 1,548 single-block reads (about 775 KB) between 1.82 and 2.19 s. The pack in the test card has 80 WAVs, 12.6 MB in all, so this is not the samples themselves. Nothing crosses SPI2 in bulk, and the main chip's SDRAM at 0xC0000000 stays empty.
- During those reads it polls 0B:0x71D2 80 times. With the word at 0 it only polls. Preset to 1 (`--dsp-word 0b:71d2=000001`, a word only the DSP writes), it writes one request per poll to 0B:0x72F8, the 16-bit index 0..79 in the high bits and 1 in the low bits: one per sample.
- Either way it then clears a 192-word table at 0B:0x0140..0x01FF (64 slots of 3 words?) and goes on to the project. No sample data reaches the DSP, and banks 05 and 08..0F are never written.

What the cores do with a request, from both emulated cores fed that trace (2026-12-23, `--watch`): core 0 clears 0B:0x72F8, moves 0B:0x71D2 on by 0x1000 from 0x300000, counts 0B:0x71D0 up from 0x036748 and 0B:0x71D1 down from 0xA87, and shows the index in 0B:0x71D3 while busy (0x400000 when idle). `AnswerSampleRequests` (dsp_trace `--sample-requests`, off by default) answers those words the same way. With it on, the main chip uploads samples:
- Per block it sends a 2-byte command `20 00`, a write command to bank 0x10 at the block's address (0B:0x71D2 shifted right by 8: 0x3000, 0x3010, ...), a command `20 01 00`, then the data as uncommanded transfers of 2,048 bytes (some of 512 to 1,536 at a sample's end), about 2.45 MB for samples 0 to 23 (314 blocks) by 3.14 s. SPI2 stays in 8-bit mode; the card is read all the while (5,170 block reads).
- At 3.137 s the main chip stops: select stays high, no more SPI2 bytes, and the CPU spins in one short loop with SPI2 idle (TXE set, RXNE clear) and both DMA streams off.
- Fed the same bytes (`--bytes`, cut by the SHI's word size), core 0 switches its SHI to 16-bit words (HCSR control 0x10A9 to 0x10A5) when the upload starts and back to 0x10A9 after it. It takes them through the SHI receive interrupt (vector 0x44, FIFO not empty), not by DMA: no DMA channel is armed on an SHI request source.
- The recorder stamps a whole 2,048-byte DMA burst with one time, so the harness paces `--bytes` at the SPI clock (`--spi-hz`, default 21 MHz). Paced, and with 16-bit words left-aligned in HRX, core 0 takes all 1.23 M words without an overrun, and its handler writes them from X:0x300000 up past 0x430000 (`--mem-words 0x800000`; the default 0x400000 drops the top).
- Each landed word holds one 16-bit PCM sample in its top 16 bits. Checked on the owner's computer against the card copy's WAV data: 94 of 111 filled 4K-word blocks match a WAV's sample data over the whole block, 16 more match at their start, from 24 different files (samples 0 to 23).
- Core 1 still sends no ESAI frames in this run, so there is no audio yet.
- The main chip's stop at 3.137 s was in the emulator's SD model, not the DSP. Its loop polls the SD driver's state byte (the handle at 0x20000108, +0x30), waiting for a block read to finish. Renode runs a read's data phase at the nearest synced state, which can come before the driver's ICR write of 0x7FF after CMDREND; that write cleared DATAEND, so the read never completed. `RhythmSDMMC` now holds a DMA read's drain until that ICR write (or 16 synced states without one). With it the upload runs to the end: all 80 samples on the card copy, 1,587 blocks, 13.9 MB over SPI2, by 10.67 s.
- The next stop, at 10.85 s, was also the SD model. Renode sizes a CMD24 block from DCTRL's block size when the data phase runs, and that phase ran before the driver's DCTRL write, so it took the old DCTRL (0x08, a 1-byte block). The 128 FIFO words took the count past 0 (FIFOCNT read 0xFFFE01) and DATAEND never came. `RhythmSDMMC` now sets the block length again when DTEN starts a write (109 times in a run to 15.6 s), and starts the write DMA only once the block is set up. The card stays read-only. With it the firmware runs on: notes sent from 11.72 s reach the DSP (note ring writes 0B:0420 to 0B:042B, one per note).
- Renode's `--console` crashed twice about 7 minutes into a run (SemaphoreFullException in its console input thread) when its stdin had ended; `dsp_trace.py` now gives it a pipe that stays open.
- Core 0 owns the audio output: it sets up ESAI transmit (TCR 0x817D10) and sends frames; core 1 never writes its ESAI registers. Over that trace with notes from 8.62 s (both cores, `--bytes`), core 0's frames stay silent (1 non-zero frame in 434,961), so the note path to the output is not modelled yet.
- Round 16 (2026-12-23). The notes in that run (8.62 s on) came while the main chip was still uploading samples (to 10.67 s): it sent none of them to the DSP. Core 1 answers core 0 once per audio block through ICPR2/ICPR1 (19,503 counter writes each way in the 15.6 s run) and reads no sample memory; on the chip the cores share external memory, so the harness can now give core 1 core 0's words from 0x300000 (`--share-ext`).
- The 1,632 SHI overruns all come at 10.8 to 10.9 s, in 24-bit words, and are not pacing (at most 714 bytes in a millisecond): at 10.836 s core 0 masks its SHI receive interrupt (priority off, at PC 0x0DC7) and never unmasks it, while the main chip goes on sending 174-word writes to bank 0x10 and polling. With `--hold-full` (the sender waits while the FIFO is full) there are no overruns, but nothing more goes in: the rest of the 15.6 s trace (204,412 bytes and frames, the notes among them) waits behind the full FIFO. Core 0 keeps running its main loop and sending silent frames (685,140 frames, none non-zero). What unmasks the SHI on the chip, or how core 0 reads it after 10.836 s, is the next question.
- Round 17: nothing unmasks it on the chip, because the chip never masks it. Core 0's program names IPRP in two places only, the start-up code at 0x1B01 and a routine at 0x09CC on the audio-block path, and neither runs at 10.836 s. IPRP changed (0x000009 to 0x200100) inside the SHI receive handler (vector 0x44, entry 0x0150), which stored the second word of the main chip's first 522-byte burst there. After the upload the main chip sends a write command, the `20 01 00` mode word and 16-bit data in one burst after one strobe pulse (PD0); the handler picks the command or data path on a port C bit, which the harness held high for the first word of a transfer only. With the level held for the whole command burst (`--strobe-whole`), the SHI stays on: no overruns, HCSR switches between 16- and 24-bit words for each burst, and the whole 15.6 s trace goes in.
- The notes then reach both cores: the main chip writes them into the note ring at X:0x030420 to 0x03042B (one entry per note, at 11.72, 12.36, 13.00, 13.64 and 14.28 s), and the ring index at 0x0307B5 counts up. Core 1 polls that index (about 124 M reads) and reads the ring entries (28 reads). Sample memory holds 407,580 non-zero words up to 0x43FFFF. The output is still silent: core 0's 661,121 frames are all zero and core 1 sends no ESAI frames. Core 0's ESAI transmit DMA reads from X:0x07A8xx, and core 1 writes nothing there even with external memory shared from 0x040000 (`--share-from 40000`). Where core 1 puts what it renders for a note, and how it reaches 0x07A8xx, is the next question.
- Round 18. The DSP56724 reference manual (DSP56724RM rev. 1, chapter 3) gives each core its own internal P/X/Y RAM from 0 (core 0 up to 28K X and 24K Y words, core 1 up to 12K X and 10K Y), eight 4K-word blocks of shared RAM at 0x030000 to 0x037FFF that both cores see at the same addresses, one physical RAM for P, X and Y, and external memory from 0x040000 through the EMC. Each core has its own peripherals at the same addresses (core 1's are PIC_1, DMA_1, ESAI_2, SHI_1 and so on), plus ESAI_1 (core 0) and ESAI_3 (core 1) in Y space. The harness's shared window matches that.
- 0x07A8xx was a red herring: logged every 0.5 s through the run, core 0's ESAI DMA stays on small fixed buffers (transmit from Y:0x0020 to 0x0022, receive into Y:0x0028 to 0x002A); only the value at the end of the run had drifted.
- Core 1 does act on a note. After 11.72 s it runs code it never ran before (0x016E to 0x018A, 0x01E5 to 0x0268) and writes a new page of its own X RAM (X:0x2000 to 0x2FFF, 263,302 writes) and a little shared RAM at X:0x037xxx (1,558 writes). It writes no peripheral but its ICC poll word: no DMA, no ESAI.
- Core 0's transmit buffer Y:0x0020 to 0x0022 never changes during the run, and around the first note core 0 reads none of core 1's new X:0x037xxx words. So nothing reaches the output yet; which core 0 code should fill Y:0x0020 and from what is the next question.
- Round 19. Neither core writes ESAI_1 or ESAI_3 (Y space) at all: every Y peripheral write is now recorded, and core 0 writes only the ICC poll word and a few port set-up registers there (core 1 the same, plus one ICC word). The harness models no Y-space ESAI, but nothing is lost by that. Core 0's DMA channels 0 and 1 take ESAI (X) receive and transmit requests (DRS 11 and 12 in DSP56724RM table 5-10); no channel uses the ESAI_1/ESAI_3 requests (21/22) and channels 2 to 5 are off. The transmit DMA is 1-D (post-increment source, fixed destination) from Y:0x0020, and core 0 rewrites its addresses (DSR1, DDR0) 249,769 times in the run, so Y:0x0020 to 0x0022 really is the output buffer.
- Core 0 renders the tracks itself: its per-block code reads the shared voice blocks at 0x0307xx to 0x0308xx (from 0x0AFF to 0x0B87) and the note ring (0x0394 to 0x03A9), and around the first note it reads external memory continuously in 90 moving 4K-page windows from 0x051000 to 0x0FFxxx (delay lines, it seems). It reads no sample memory (0x300000 up) before or after the note. Shared RAM holds signed data near full scale at the end (0x036000 to 0x036FFF: 2,312 non-zero words). So the note is taken but no voice starts playing a sample; what tells a track which sample to play is the next question.
- Round 20. The card trace was recorded against the stand-in, so the main chip's later choices follow the stand-in's answers. After the last download (1.78 s) they differ from core 0's at 11 addresses: words the main chip wrote before that download that core 0's new program clears or replaces (0B:0001, 0003, 000D, 0015, 00BD, 0111), and words only the DSP writes (00:802F, which core 0 sets to 4; 0B:08C8; 0B:71D5). `--core-word` makes the stand-in give core 0's answers from the third download on. Re-recorded that way, the main chip takes a different path (it acknowledges 802F with 5 after every poll and no longer reads the 08C8 table), and core 0 answers 802F with 0 after each acknowledgement: a handshake, which a fixed answer cannot follow. The voice blocks (8 tracks, 0x20 words from 0x0307D8) are written by the main chip at 10.83 s with words +4 to +8 at 0 for tracks 1 to 6, in both recordings; core 0's per-track code reads those words every block and they never become non-zero for the tracks the notes play. The sample slot table (0B:0100 to 01FF) is written once, 48 of 256 entries non-zero, and not cleared. Output is still silent. The next step is a live link (Renode's main chip and the harness's two cores exchanging each SPI transfer), so every answer comes from the cores.


### Panel switches

`RhythmPanelKeys` on SPI4 answers the panel scan: 28 bytes per scan, four transfers of 7 bytes, the first of them switch bank 3. A switch is named here by its scan position (0-27) and bit, which is what `Press(position, bit)`, the `panel` scenario step and `renode_usb_server`'s `panel_press` command take. Found by pressing each bit on the emulator (`--scenario panelsweep`, 2026-12-23):

| Position:bit | Behaviour on the emulator |
| --- | --- |
| 0:1 | Shift: SysEx `08 01` on press and `08 00` on release |
| 0:6 | Play (logical button 17), as before |
| 0:0, 0:2, 0:3, 0:4, 7:2, 7:3, 7:4 | view buttons: each reports a view code in Novation SysEx `04 <view> <sub>` (0x11, 0x0C, 0x0D, 0x0E, 0x02, 0x04, 0x05) |
| 14:4, 14:5, 14:6, 21:3 | view `02` with sub-views 1 to 4 |
| Shift with 7:3, Shift with 0:4 | views 0x09 and `0A 04` |

The view codes are not yet tied to button names. No switch bit, and no panel ADC input held high (`--scenario adcsweep`, `RhythmPanelADC.SetLevel`), played a sound: the 32 velocity pads are not found yet. Found later (2026-12-26): they are ADC3 (`RhythmPanelADC` unit 2), ranks 0 to 3. The panel DMA block holds eight scans of four ranks on the three ADCs (96 halfwords, rank-major with the ADCs interleaved), and the pad scanner (object 0x2000A8B4, two index tables in flash) reads pad 8g+k from scan k, rank 3−g, of ADC3: a selector steps the pads once per scan. Held high on every scan, as the earlier sweep did, a rank presses eight pads at once and they report pressure (255) through the firmware's pad pressure event (the third of the panel event thunks, 0x080295E8; button, pot and encoder are the others, 12 bytes apart). `RhythmPanelADC.SetPad(pad, level)` now holds one pad in its own scan, the pads rest at 0 (at midscale they read as already held and a press gave no strike), and the `padadc` step presses one: pads 16, 20, 24 and 28 at full scale each strike (the hit thunk's pad number matches) and play, as below, and half scale gives MIDI velocity 83 against 127. That pressure is aftertouch: in the boot view the sub-views it reaches have an empty pressure method, which is why pressure alone played nothing. A strike is a separate event: the scanner's classifier sends it, with velocity, on a second listener list (scanner object +44; pressure is on +48), whose listener calls the pad hit thunk 0x080295B4 with (pad, velocity, pressed, context). The `pad` scenario step now calls that thunk (pad 0-31, velocity 1-255, 0 releases), and in the boot view a strike on any of the bottom 16 pads plays the selected track: two note ring entries to the DSP and USB MIDI note 60 on channel 1, on and off, as a MIDI note does, with MIDI velocity half the pad's (255 gives 127, 128 gives 64, 64 gives 32; `pads`, 2026-12-26). The top 16 pads are the step pads in that view and play nothing. A struck pad sounds live (`padlive`, rhythm-dsp --serve): pad 16 at 255 and 128 starts within 0.4 dB (left) and 1.6 dB (right) of track 1's MIDI note 60 at 127 and 64, and halving the velocity lowers both by about 6 dB. ADC unit 0 rank 7 held high makes the main chip write X:0015..0016 of core 0.

## What the emulator does today

The first capture (2026-12-22) used `tools/rhythm-renode/dsp_trace.py run`. It recorded 17 simulated seconds: boot, USB, a note on every track, three velocities, nine CCs on track 1 at three values each, then Start and Stop. The tables above marked "first capture" come from it. Later runs used `--stand-in` with `--scenario catalogue` (every CC on track 1, note numbers, program change) and `--scenario tracks` (level, pitch and filter on each track).

A second run with the memory-backed stand-in booted to USB just the same and produced the same notes, stop entries and knob writes, with the ring indices now consistent. The firmware also sends 8 ring entries during boot. The stand-in treats Y:`0x002B` (boot status), Y:`0x002F` (the constant poll) and the sample-memory mailboxes as words the DSP owns: it logs the main chip's writes there but answers 0, as a finished request would read. Some reads arrive with their `40 00 00` frame in a separate transfer; both the decoder and the stand-in handle that.

The Renode Rhythm clocks the whole boot download out on SPI2 and gets past the handshake with a one-word stand-in. It then boots to USB, and the live USB bridge and the Go CR tests run on it. The stand-in answers nothing else. Every later DSP read returns zero and every write is dropped. So the emulated Rhythm makes no sound, and sample loads may stall or fail. The recorder (`RhythmDspRecorder`) answers the same way and also logs every frame.

With a card attached, the one-word stand-in is not enough. A run with a read-only copy of the Buddy card (`--scenario files --card`) showed the firmware resetting and re-downloading the sound chip three times, and the file session open was refused with code 03. The same run with the memory-backed stand-in booted once, the open was accepted, and listing packs returned `00_Buddy`. So `LiveRhythmBridge` (`tools/rhythm-renode/live_usb_bridge.py`) now loads the memory-backed stand-in whenever it attaches a card. Pass `dsp_stand_in=True` or `False` to choose either way.

## Roadmap

Each step ends with something we can run. The steps are in order. Estimates are working sessions of a few hours each, and get less certain further down.

| # | Step | Gives us | Estimate |
| --- | --- | --- | --- |
| 1 ✓ | **Bus recorder.** Replace the one-word stand-in with a recorder. It logs every frame with its time, core select and ready pins, and keeps the handshake answer | a raw trace of every exchange: boot, pack load, notes, knob turns | 1 |
| 2 ✓ | **Frame decoder.** An offline tool that turns the trace into reads, writes, bootstrap blocks and bulk transfers, with addresses and values. Check it against the known addresses above: ring writes at `0x30410`, producer at `0x307B5`, the mailboxes | the frame format confirmed or corrected, and a readable log | 1 |
| 3 ✓ | **Memory-backed stand-in.** Keep a word store per core and for shared RAM. Writes land, reads return what was written. It consumes the note ring and clears mailboxes the way the DSP would. Pack loads and sample uploads then finish instead of stalling | a booted Rhythm that loads packs, and a log of every note and setting it sends | 2 |
| 4 ✓ | **Protocol catalogue.** Play pads, the sequencer, each knob, mixer, FX and a pack load in the emulator. Tabulate which addresses and words each one produces | the command list for notes, samples, levels and effects, each marked observed | 2 to 3 |
| 5 | **Real sound program on a DSP emulator.** Run the boot stream that the main chip sends on the [dsp56300](https://github.com/dsp56300/dsp56300) interpreter that Arrhythmia's engine harness already uses. That needs two core instances with the shared RAM between them, an SHI slave model that does the bootstrap and word reads and writes, external memory for samples, and the block interrupt and audio output | the Rhythm's own audio, rendered to WAV from the emulator | 5 to 10 |
| 6 | **Join it to Renode.** Connect step 5 to SPI2 in Renode, keep the two clocks in step, and send the audio to the test hub | the emulated Rhythm plays its own sound in the test hub | 3 to 5 |

### Step 5 in detail

What the [dsp56300](https://github.com/dsp56300/dsp56300) emulator already offers, checked at its 2026-12-09 head:

| Need | State upstream |
| --- | --- |
| DSP56300 core, interpreter and JIT | yes |
| SPI slave side of the SHI, the port the main chip talks to | yes, in the DSP56362 peripherals (added 2026-09) |
| Bootstrap loader (count, address, words) | yes, fed from the host port today; needs feeding from the SHI |
| P, X and Y sharing the same words above an address | yes (bridged external memory, through the host MMU) |
| Two cores sharing RAM `0x030000..0x037FFF` | no. The host-MMU buffer could map one shared block into both cores' memory |
| DSP56724 memory sizes and its peripheral addresses | no; start from the DSP56362 layout and adjust from what the boot program touches |
| ESAI audio out and the block clock | ESAI exists; its wiring on the Rhythm is unknown |

Order of work:

1. Build a small harness, in its own GPL-3.0 folder because the emulator is GPL, that runs one core and feeds it the boot download from a trace on the owner's computer.
2. Add the second core and the shared RAM, then replay a whole trace: boot, notes, knobs.
3. Answer the main chip's reads from the emulated cores in place of the stand-in, first offline against a trace, then live over a socket from Renode.
4. Find where the cores write audio and render it to WAV.

Steps 1 to 4 need no DSP code at all and carry little risk. Step 5 is the large, uncertain one. The dsp56300 project models the DSP56362 and DSP56303, not the 56724. The 56724's two cores, shared memory and SHI have to be added, and the stock program may use peripherals we have not seen yet. Step 5 also needs the boot stream as input, so it runs only on the owner's computer.

Where step 5 stands (2026-12-22). The harness is in [tools/rhythm-dsp-emu](../tools/rhythm-dsp-emu/README.md), and `dsp_trace.py extract` splits a recorder trace into its inputs.
- **Booting.** Both cores boot through their own loaders with `--rom-boot`, with every word arriving at its recorded time. Core 0's first 8-word block re-enters the boot ROM, which then loads the 8,173-word program at P:0. Core 1's 64-word block is a loader that reads 20 typed records into its own P, X and Y memory and jumps to P:0x100.
- **Interrupts.** Core 0 takes the SHI receive interrupt at vector slot 0x44 (numbered as on the DSP56362), once per frame, and the ESAI receive-last-slot interrupt at 0x3E for audio. The external IRQ pins are disabled.
- **The strobe.** PD0 reaches core 0 on ESAI port C pin 8, a GPIO input its SHI handler reads to tell a command word from a data word (`--strobe pc8`). Core 0 drives pin 9 as an output, high while it handles a command, which looks like a busy line back to the main chip. With the strobe modelled the tables land in X (0x0C00..0x0FFF, 0x1600..0x193F, 0x2000..0x23FF), core 0 answers the boot status read with 1 and sends 99,191 reply words on the SHI.
- **Both cores.** Core 0 then waits on core 1 through the inter-core block at Y:0xFFFFD0..0xFFFFDB, which the DSP56720/56721 reference manual (chapter 14) describes; the 56724 is taken to match. With `--core1`, both cores run in one process, sharing `0x030000..0x037FFF`, and handshake through that block. Core 0 then runs about 1,700 distinct addresses of code instead of 85. It reads words in shared RAM that only core 1 writes, and the constant poll Y:`0x002F` answers 4 instead of 1.
- **Next.** Compare the reply words with a capture from a real Rhythm (our trace's replies came from the stand-in), mirror DMA writes to shared RAM, and look at what core 0 sends out on the ESAI, which is where the audio is.
- **Live link (2026-12-23).** A recording made against the stand-in can't follow handshakes that change with every answer. The main chip polls 00:802F about 26,000 times and writes back after each answer. So the main chip has to talk to the emulated cores directly. [RhythmDspLink.cs](../tools/rhythm-renode/RhythmDspLink.cs) takes the stand-in's place on SPI2 and sends every byte and pin change (PD0, PD9, PD8), stamped with Renode's virtual time, to a server over TCP. Each byte waits for the DSP's byte back. Its `Ready` output follows the ready pin level the server returns. [dsp_link_server.py](../tools/rhythm-renode/dsp_link_server.py) gives the wire format and a reference server for tests, and `dsp-link-test.resc` checks the Renode side. The DSP side is `rhythm-dsp --serve PORT`, and `dsp_trace.py run --link PORT` starts Renode against it. While connected, the link also sends a time tick ('T', every `TickMicroseconds` of virtual time, 1 ms by default, with no answer), so the DSP keeps running and making audio while SPI2 is quiet.
- **Master Volume and the factory calibration word (2026-12-24).** Live, the whole sample preload completes and every note reaches the DSP, but core 0's last output stage multiplies by a smoothed gain (X:1BD3) that follows X:00D1, and the main chip writes 00:00D1 only from the Master Volume knob (0.75 = 0x600000 for a knob reading of 192 of 255). The firmware scales each ADC2 knob reading by the STM32F7's factory VREFINT_CAL word (system memory 0x1FF0F44A) over ADC1's VREFINT reading. Renode had nothing mapped there, so every knob read 0, no knob event fired and the output stayed muted. `RhythmFactoryCal` (in [RhythmPanelADC.cs](../tools/rhythm-renode/RhythmPanelADC.cs), mapped in `rhythm-panel.repl`) now supplies typical calibration words, and the panel ADC powers on with VREFINT at the calibrated value and Master Volume at about 192. `dsp_trace.py --knob UNIT:RANK=START[,AFTER]` overrides a panel input. With that, the main chip sets the level itself at start-up. - **First sound (2026-12-24).** The words at +4..+8 of a voice block are unused per-note slots: the block is a per-track parameter block at 0x0307C8 + 32 x track, filled from the project at boot. What kept the notes silent was timing in the harness: each ready-pin wait ran core 0 ahead while Renode's main chip sat blocked on its byte, so the DSP ended up about 25 s ahead of the link and every note played at once when Renode disconnected. `rhythm-dsp --serve` now carries that lead as an offset (logged as `LINK_OFFSET`), so later messages land that much later in DSP time, as the main chip's own delay would on the board. With that, a live notes8 run (note 60 on tracks 1-8, project settings from the card, Master Volume 192, no injections) plays every track at its own time in both channels: track 1 a kick around 105 Hz, hold levels between about -30 and -60 dB RMS, each decaying after its note-off. The `ccnotes` scenario (track CCs, then notes8) still gives a steady 1533 Hz tone from track 2 on, caused by one of the test CCs; a few one-sample clicks on the left channel were also open; they are gone (2026-12-26): a one-sample outlier count (a sample far from the mean of its two neighbours while they agree) finds none on either channel in the ten latest live runs (notes8, fullnotes, ccnotes, cc7tracks, t4hold, pan7, lvl7, pitch2 and the headroom run), while it still finds them (both channels, 1 to 5 each) in the early ccnotes runs from before the sample preload and ready-pin fixes.
- **All eight tracks (2026-12-25).** Two later faults turned out to be emulation-only. (1) Output went silent about 20 ms after the first voice ended because dsp56300 runs an interrupt vector through its JIT even when the harness uses the interpreter, and the JIT stacks SR without the interpreter's pending lazy N/U/E flags. An ESAI interrupt between core 0's `tst b` and `jpl` sent it down the wrong branch and closed its master gain gate. [patches/0001](../tools/rhythm-dsp-emu/patches/0001-interrupt-settles-lazy-ccr-before-jit-vector.patch) settles those flags first and adds a dsp56300 unit test. (2) A boot-time state machine commits slot 0 as a fresh recording, deleting the slot's file on the emulated card and streaming blank data into its sample RAM (the 1533 Hz tone); `dsp_trace.py --skip` bypasses it while it's being identified. With both, a live notes8 run plays all eight tracks, about -23 to -35 dB at each note-on, each decaying after its note-off.
- **What each track plays (2026-12-25).** With both link fixes, `notes8` and `ccnotes` run live with no `--skip`. The Rhythm plays its working project, not the card's session file (which holds defaults on slots 0 to 7). The track block the main chip writes (shared Y:`0x0307C8` + 32·t) carries what it plays: word 0 is the sample slot, 6 Pitch (CC 21), 8 Decay (CC 23), 12 LP filter (CC 27), 16 Level (CC 29), 17 Pan (CC 30), 18 Reverb send (CC 31) and 19 Delay send (CC 32), each named by sending the CC and reading the word back (`ccnotes`, `cc7bisect`). Track 8's block has another layout (its synth engine). In this project the slots are 6, 68, 47, 3, 9, 5 and 6 for tracks 1 to 7, Decay is 127 everywhere and the reverb sends are 90, 70, 80, 124, 0, 56, 62 and 32. Against the samples in those slots every track fits: the long tail on track 3 is its 1.8 s sample and track 8's is the engine, not runaway voices. Every sample track starts 14 to 20 dB under its sample in 100 ms RMS bins. Part of that is the project's gain, and it scales linearly: with Master Volume at full (X:1BD3 0.99 instead of 0.75, +2.4 dB) and every Level at 127 (`fullnotes`, `--knob 1:3=4095`), each note-on rose by 2.4 dB plus 20·log10(127/Level), within 0.2 dB (tracks 1, 2, 3, 5 to 8: +4.2 to +17.5 dB; track 4's notes8 onset overlaps track 3). That leaves about 6 to 16 dB, varying with each track's pitch; pan is not part of it: at Pan 64 both channels play at full level, and hard left or right (`pan7`) leaves the near side unchanged (within 1 dB) and drops the far side about 19 dB, the rest there being the centred reverb return. Core 0's output stage adds no fixed scale either: it multiplies each L/R mix word by the smoothed Master Volume gain (X:1BD3) with no shift and writes it to the DMA ring the ESAI sends (live program read with `--disasm-end`). Nor does core 0's master processing (P:0xC30, which writes the mix buffer the output stage reads): snapping its input (X:0x4802 L, X:0x4824 R) and output (X:0x4A98) during a held Track 7 note (`lvl7`) gives the same RMS within 0.1 dB at Level 100 and at Level 30, so its gain is unity, not level-dependent. The one fixed scale found is where that input is made: the buses are blended and halved (`asr #1`, −6 dB) on the way into X:0x4802. The pitch spread was the window, not the voices: core 1 hands core 0 the voices in X:0x30470 (L/R; X:0x304B0 stayed silent), and measured there against the sample over the same played span (the span scaled by playback speed, found by matching envelopes) each voice is a fixed copy of its sample at every pitch (`pitch2`): Track 7 at −22.6 dB (Pitch 64) and −22.7 dB (Pitch 100), Track 3 at −24.9 dB (Pitch 124) and −25.0 dB (Pitch 64), about 20.5 and 18.7 dB under the sample once their Levels (100 and 62) are taken out. Core 0 then lifts that bus by about 8 to 9 dB on the way to X:0x4802 (net of the halving), so the sample-to-output gain is a fixed −14 to −18 dB per track, plus Master Volume. Where core 1 makes its scale is not yet found in its code. Track 3's sound ends about 0.9 s after its note-on because its 1.79 s sample plays roughly an octave up (Pitch 124), not by a release. Track 4's apparent flat hold in `notes8` was track 3's 1.8 s sample still sounding under it. Played alone (`t4hold`), track 4 starts at -36 dB and falls to -67 dB within 100 ms with its reverb send at 0 (its sample is about 100 ms long); with the project's send of 124 the reverb return carries a tail from -46 to -67 dB over the next 900 ms. Track 7's drop to -63 dB in `ccnotes` was emulation-only: the harness copied DMA, REP and modulo-addressed writes to the shared RAM between the cores only at its 1 ms window sync, and core 1 sometimes missed a voice start (`cc7tracks`: the note after track 4's controls). With [patches/0002](../tools/rhythm-dsp-emu/patches/0002-memory-write-hook.patch) every shared write reaches the other core at once; track 7 plays at -22 dB in `ccnotes` and `cc7tracks`, and `notes8` is unchanged.
- **Live boot (2026-12-23).** Both cores boot from the live bytes: core 0 under PD9, core 1 under PD8, with PD6 as the DSP reset. Core 0 answers the boot status read 00:802B with 1, takes core 1's ready word and runs its per-block loop, and core 1 runs its own. Three things had to match the hardware:
  - A command transfer is the one right after PD0 rises. PD0 falls right after the command. The falling edge also works for the back-to-back status reads, but it put the flag on the word after a write command, so the 1,024-word table at X:0x0C00 went astray and core 0 never left its wait for X:0x0FFF.
  - Each byte takes at least 8 SPI clocks after the one before it, as offline. Renode clocks bytes much faster than the wire.
  - Bytes go into the SHI from the exec callback, inside the instruction that runs at their time, as offline. Delivering them between steps lands them after a whole DO loop.
  - A word's reply is taken only once core 0 has every earlier byte. Taken earlier, a data word of the X:0x2000 table (bit 21 set) was read as a mode word, and the SHI went to 16-bit mode. Then the main chip never saw X:0x4E90 or 0B:0x71D2 and downloaded three times.
- **Live card run (2026-12-23).** Two downloads, not three. Download 2's program (12,275 words) writes X:0x4E90 and serves the 80 sample requests. 71D2 runs from 0x300000 in 0x1000 steps and 71D3 counts 0 to 0x4F. That is a 4K-word preload per sample, about 860 KB over SPI2. External memory needs `--mem-words 0x1000000`: the EMC maps the SDRAM linearly over all 16M words for X and Y (bank 6: SDRAM machine, base 0, every address bit masked, 13 rows, 9 columns, 24-bit port), and the program reads above 0x800000. After the preload the main chip writes 5 to 00:802F, polls it (answered 0) for about 0.85 s, reads 0B:0001 and 0B:0003 (0x000F00), and then stops using SPI2. Both cores keep running their block loops. The note-on entry is 0x90+track, velocity, track index, then the pitch offset from note 60. Core 0 uses voice-block word +4 as an offset into the X:0x0095 trigger flags and +5 to +8 as envelope parameters.

## Repeat

Make a `--midi` stage as in [RHYTHM_RENODE.md](RHYTHM_RENODE.md), then record and decode:

```sh
python3 tools/rhythm-renode/dsp_trace.py run --stage "$stage" --out build/rhythm-renode/dsp-trace-1
python3 tools/rhythm-renode/dsp_trace.py decode build/rhythm-renode/dsp-trace-1/trace.txt
```

To run the memory-backed stand-in (`RhythmDspStandIn`, wired to PD0 and PD9) instead of the recorder, add `--stand-in`. It writes `stand-in.txt`, one line per read, write and consumed ring entry, and prints them per scenario step. Its self-test needs no firmware:

```sh
(cd tools/rhythm-renode && renode --disable-xwt --plain --console dsp-standin-test.resc)
```

`run` writes `trace.txt`, `summary.json`, `decoded.json` and `renode.log`. The decoder prints reads by address and every write for each scenario step, and hides the values in the boot segment. On Windows it starts Renode in WSL, like the live USB bridge. Raw traces contain words from Novation's sound program, so keep them in the local `build/` folder and out of Git, as with the other Renode traces.
