# Rhythm sound-chip harness (roadmap step 5)

This folder is licensed **GPL-3.0-only**, unlike the rest of CircuitBuddy (MPL-2.0), because it links the
[dsp56300](https://github.com/dsp56300/dsp56300) interpreter, which is GPL v3. Nothing outside this folder includes
or links it. See [docs/RHYTHM_DSP_LINK.md](../../docs/RHYTHM_DSP_LINK.md) for the protocol and the roadmap.

`rhythm-dsp` runs the Circuit Rhythm's own sound program on one emulated DSP56300 core:

1. It reads the bootstrap stream the main chip sent to that core (count, address, words; several blocks) and loads
   the blocks into P memory. It starts at the last block's address.
2. It lists the peripheral registers the loaded program names (addresses only).
3. With `--frames`, it replays the main chip's later word frames through the core's SHI (the SPI slave) at their
   recorded times, and counts the words the core answers to each read.
4. It reports where the core spent its time (`HOT_PCS`).

What it doesn't do yet: the second core, the RAM the two cores share from `0x030000`, the DSP56724's own memory
map, and audio output. Those are the next parts of step 5.

## Inputs stay on the owner's computer

The boot streams hold Novation's sound program. Make them only on a computer that holds a Rhythm firmware stage,
keep them under `build/`, and never commit them or paste them anywhere public. The same goes for the report's PC
lists. CircuitBuddy keeps only this harness and the decoder.

```sh
# 1. Record a trace with the bus recorder (tools/rhythm-renode/dsp_trace.py run), then split it:
python tools/rhythm-renode/dsp_trace.py extract build/rhythm-renode/dsp-trace-1/trace.txt --out build/rhythm-renode/dsp-core0
#    -> core0-boot.u24, core1-boot.u24 (24-bit big-endian words) and core0-frames.txt ("<us> <c|d> <word>")

# 2. Build against a dsp56300 checkout that has the SHI (2026-09 or later), with patches/*.patch applied
#    (git -C /path/to/dsp56300 apply patches/0001-...patch, then 0002):
cmake -S tools/rhythm-dsp-emu -B build/rhythm-dsp -G Ninja -DCMAKE_BUILD_TYPE=Release -DDSP56300_SOURCE=/path/to/dsp56300
cmake --build build/rhythm-dsp --target rhythm-dsp

# 3. Run core 0 on the recorded frames:
build/rhythm-dsp/rhythm-dsp --boot build/rhythm-renode/dsp-core0/core0-boot.u24 \
    --frames build/rhythm-renode/dsp-core0/core0-frames.txt --out build/rhythm-renode/dsp-core0/report.txt
```

`patches/0001-interrupt-settles-lazy-ccr-before-jit-vector.patch` is needed for audio past the first second or so.
dsp56300 builds with its JIT, so even under `execInterpreter` an interrupt's vector runs through the JIT, which reads
the SR directly. The interpreter keeps N, U and E pending until the SR is read, so a long interrupt taken between a
`tst` and its branch stacked the SR without N, and the branch went the wrong way after `rti`. On the Rhythm that
closed core 0's master gain at a random moment (in notes8, 13.19 s after the boot) and the output went silent for
good. The patch settles the pending flags before the vector runs and adds the interpreter test
`longInterruptKeepsCcr`.

`patches/0002-memory-write-hook.patch` adds `DSP::writeHook`, called after every X, Y or P write that goes through
`memWrite` or `memWriteP`, which instructions and DMA both use. The harness hooks each core's writes to the shared
RAM (030000-037FFF, and external memory with `--share-ext`) and copies them to the other core after the step. Before,
it predicted them from each instruction's disassembly, which misses DMA, REP loops and modulo-wrapped addresses; those
words reached the other core only at the next 1 ms window sync, up to 1 ms late (about 3% of core 0's shared writes,
mostly its voice areas at X:0x030430-0x0304AF and X:0x030750-0x03078F). That delay made core 1 miss a voice start now
and then: in `cc7tracks`, track 7's note after track 4's controls was silent. The window sync stays as a backstop.

`extract` also writes `core0-boot-times.txt` and `core1-boot-times.txt`, the trace time of every boot word. The
harness finds them next to the `.u24` file (or takes `--boot-times`), and then keeps every time the trace's own: the
core starts after its last load word, and frames arrive as long after that as they did on the Rhythm.

`--rom-boot` boots as the 56300 bootstrap ROM leaves things for an SPI slave boot: only the first block goes into P
memory, the SHI is enabled as a 24-bit SPI slave, and the rest of the stream is clocked in through the SHI at its
recorded times, so each core's own loader places its payload. Core 0's first block re-enters the ROM, which the
harness stands in for by loading the next block itself. Core 1's first block is a loader that reads typed records.
SHI words go in from the peripherals' exec callback, inside the core's execution, because the interpreter runs a
whole DO loop in one step.

The core runs on dsp56300's interpreter, one instruction at a time; `--jit` uses the JIT instead. A lone JIT `exec()`
leaves PC at a block's start when the block ends without a branch, so a boot loader repeats its first instruction.

While frames arrive (or, without frames, after boot) the harness traces every instruction the core executes and
reports counts and addresses only: entries into each vector slot's handler, accesses to the X and Y peripherals and to
the shared RAM (030000-037FFF), split between handlers and the main program, the most used private addresses, the DMA
channels' registers, and how often the instructions that write HTX ran. `--no-trace` turns it off.

`--serve PORT` runs the cores live against Renode instead of a recording: start it first, then
`dsp_trace.py run --link PORT` (see [RHYTHM_DSP_LINK.md](../../docs/RHYTHM_DSP_LINK.md)). It takes one client and boots
both cores from the bytes as they arrive. Each reply is the byte core 0 shifts out. It takes no `--boot`, `--bytes`,
`--frames` or `--rom-boot`, and keeps `--share-ext`, `--wav` and the reports. PD6 low only stops the cores until the
next download; `--serve-reset` also resets the DSP's hardware there. Progress goes to stderr every 10 ms of virtual
time. A `T` message (a time tick, no payload and no answer) only brings both cores up to its time, so they keep
running, and `--wav` keeps recording, while SPI2 is quiet. When the DSP has been run ahead of the link (a ready-pin wait or a drain runs core 0 on while Renode's main chip is blocked on its reply, its clock stopped), the later messages are taken as that much later, as the main chip's own wait would have made them on the board, so the DSP keeps running beside them; each new offset is a `LINK_OFFSET link_us … offset_us …` line, and the SERVE line ends with the total. Without it the waits put the DSP 25 s ahead and it stood still through the notes. The ready pin is port C pin 9: core 0's SHI handler raises it when a mode word (bit 21) comes in, and its main loop drops it once it has set the SHI's word size (16-bit if bit 8 is set, else 24-bit). The main chip holds the next transfer until it falls, and so does the harness (`--ready pc9`, the default; `--ready mode` is the older wait for the word size the last mode word asked for, which missed the mode word sent inside the runtime block command's own transfer and so sent the first 27 words of each sample block before the DSP had switched). With `--ready pc9` the harness also holds any word, inside a transfer too, until the SHI is in the size the last mode word asked for: a read-back burst sends its 16-bit mode word, the words and the 16-bit leave word under one select, and pc9 rises only once the handler runs, so the words went in as 24-bit and the switch landed on the next read (0B:71D5 then read 0 or noise, and the main chip saw slot 0 start recording). A mode word is any bit-21 word core 0 takes with pc8 high, as its handler decides, so with `--strobe-whole` every word of a command transfer counts; the SERVE line counts these holds as `mode_waits`. The word after a read command carries the answer, so the harness also holds it until core 0's SHI handler has written HTX (HTDE clear): taken earlier, while a long interrupt kept the handler waiting, the reply was the last word sent again (0B:71D5 read 0, the 00:802F answer before it, though the DSP answered 0x80 when the word went in). The SERVE line counts these as `reply_waits` (`reply_wait_max_us`, `reply_timeouts`; the cap is `--ready-cap-us`). `python tools/rhythm-renode/dsp_live_wav.py RUN --out FILE.wav --marks` puts a `--wav` recording on the main chip's clock (16-bit stereo at 48,046.875 Hz, frame 0 = link time 0, through the LINK_OFFSET lines) and prints the level and a rough pitch for each scenario mark; `RecordedVoices` in tools/rhythm_voice.py plays such a WAV behind the sample player's interface. Keep both under build/. `--disasm FILE` writes the loaded program's disassembly and exits: Novation's code, keep it under build/. The ready-pin wait runs core 0 at most `--ready-cap-us` (default 2000; a wait that succeeds takes about 150 us): with the old 0.5 s cap every MIDI event after the boot timed out twice, because no command in it carries the mode bit and the DSP stays in 16-bit words, so each event ran the DSP a second on its own. Each timeout is a `READY_TIMEOUT` line with the time, the size asked for and held, core 0's PC and the last eight command frames. `--word-log FROM_US TO_US` writes every word into core 0's SHI to stderr (main-chip words only: keep it local).

`--peek x:4e90:8` reports core 0's words there when the first frame arrives and at the end, and how many times they
changed, sampled once a simulated millisecond (repeatable; x, y or p).
`--bytes core0-transfers.txt` (written by `dsp_trace.py extract`) replaces `--frames`: one whole transfer per line, which
the harness cuts into words of the SHI's current size (HCSR HM1:HM0: 8, 16 or 24 bits) as it delivers
them, so a 16-bit bulk upload arrives as 16-bit words. Shorter words go in left-aligned, with the low byte cleared, as
the SHI loads "the two most significant bytes" into HRX (DSP56720RM 10.3.4). The BYTES line counts the words of each size.

dsp56300's SHI raises no DMA requests, so the harness does: after every word and between instructions it triggers the
channels armed on SHI HTX empty (DRS 13), FIFO not empty (14) and FIFO full (15), the codes of DSP56720RM table 5-12,
for as long as those conditions hold. `--shi-level` also keeps the receive interrupt asserted while HRNE (or HRFF, by
HRIE) holds, as the hardware does, instead of once per arriving word. The SHI line counts words lost to a full FIFO
(overruns), DMA requests that reached an armed channel, and interrupts raised by the level.

`--spi-hz N` (default 21 MHz) paces `--bytes`: the recorder stamps a whole DMA burst with one time, so each byte goes in
no sooner than 8 SPI clocks after the one before. `--mem-words N` sizes each core's X/Y/P (default 0x400000); the sample
upload addresses words past that. `--dump A:ADDR:N:FILE` writes words at the end as big-endian 24-bit for local checks
only (keep the file on that computer). WRITE_PAGES counts writes by 4K-word page, for the main program and handlers.
`--hold-full` makes the sender wait while the SHI receive FIFO is full instead of losing the word, as the main chip
waits on the DSP's ready line; the rest of the trace moves later by the time held (HOLDS line), and the run goes on up
to `--hold-max-us` (default 2 s) to send what is left. OVERRUNS counts lost words by 100 ms, word size and
command/data. `--share-ext` gives core 1 the same external memory as core 0 from 0x300000 (the samples), mirrored per
instruction plus a full compare every 200 window syncs; `--share-from HEX` moves its start (core 0's ESAI DMA plays
from X:0x07A8xx) (`ext_syncs`, `ext_words_copied` on the CORE1 line). The watch
log also records `shi_rx_ipl`, the SHI receive interrupt's priority (-1: masked), with the PC; AFTER_SHI_MASKED lists where
core 0 runs for 200 ms after it masks it.
`--strobe-whole` (with `--bytes`) holds the `--strobe pc8` level for every word of a command transfer, not just its
first: after the sample upload the main chip sends a write command, the `20 01 00` mode word and the data in one
burst after one strobe pulse, and the SHI handler picks command or data on that pin. `--probe FROM TO` (trace µs)
watches core 0 per instruction in that window: PROBE_IPRP logs each IPRP change with the PCs around it and the address
registers before and after, PROBE_PATH the last addresses run before the SHI receive interrupt was masked, and
PROBE_READS_AFTER the data addresses read after it. `--flow FROM TO` (hex) lists core 0's control flow there as
structure only: branch kind, target, tested address and bit, no program words. CORE1_SHARED_READS lists core
1's reads of the shared window as address runs with counts.
`--split-us T` splits core 1's report at trace time T: CORE1_WRITE_PAGES_BEFORE/AFTER (4K pages, its own view),
CORE1_PERIPH_WRITES_BEFORE/AFTER, CORE1_PCS_BEFORE/AFTER and CORE1_PCS_ONLY_AFTER; it also sets `--probe`'s before and
after. `--dma-log MS` logs core 0's DMA channels 0 and 1 (DSR, DDR, DCO) every MS of trace time as DMALOG lines.
With two cores the report also has Y_PERIPH_WRITES per core (every Y peripheral write: count, non-zero, min, max;
ESAI_1/ESAI_3 transmit writes go to `<wav>.ytx<core>.raw` when `--wav` is given), CORE0_PERIPH_WRITES and
CORE0_SHARED_READS (core 0's reads of the shared window per 256-word block, with the reading PCs), and `--probe` adds
PROBE_EXT_READS (core 0's reads of external memory by 4K page, before and after).
`--poke-at US x:ADDR=VALUE` writes one word of core 0's memory once its time passes US (diagnosis only; repeatable).
With `--split-us`, CORE1_SHARED_WRITES_BEFORE/AFTER list core 1's writes to the shared window as address runs.
`--step-log FILE` writes every core 0 instruction in the `--probe` window to FILE: time, PC, SR, instruction count, SP and each data address with
the word read (keep it local). With `--share-ext`, EXT_PAGES counts per 64K page of external memory the non-zero words
in each core's view and the words that differ.
CORE0_VOICE_WORDS lists, for each voice-block word (0x030700 to 0x0308FF) core 0 reads, its reads, how many found it
non-zero and the first reading PC.

`--watch x:371d0:8` samples the same way but logs every change with its trace time (`WATCH us x:ADDR old -> new`,
up to 4,000 lines), and with any `--watch` also each change of the SHI's HCSR control bits. `--watch-from-us US` logs
those word changes only from trace time US on, so a long boot does not use up the 4,000 lines.

READ lines count each read command's replies. A reply shown as `stale(word)` went out while HTDE was still set: the
core had not written HTX since the previous word, so the SHI sent that word again.

`--strobe` says how the main chip's PD0 strobe reaches the DSP. `pc8` (the one that works) holds ESAI port C pin 8
high from each command frame to the next data frame: core 0's SHI receive handler reads that pin to tell a command
word from a data word. `pc8low` is the inverse, and `irqa`, `irqb` and `irqd` raise that external interrupt before each
command frame instead. dsp56300's SHI has no slave-select input, so a slave-select strobe cannot be tried.

`--c1-at PC` logs, from `--watch-from-us` on, every 8th time per voice (Y:0x1405) that core 1 reaches PC: its r0 and
the X and Y words at r0-2 to r0+2 (`C1AT us voice V r0 R x-2 .. y2 ..`, up to 8,000 lines; DSP state, keep local).

`--snap [c0|c1]A:ADDR:N` (repeatable) writes those words of core 0 or core 1 to `--snap-out FILE` every
`--snap-ms` (default 5) of trace time, between `--snap-from-us` and `--snap-to-us` (`SNAP us c1x:000044 w ...`; DSP
state, keep local).

`--disasm-end FILE` writes core 0's internal P memory (0x0000–0x7FFF) at the end of the run, disassembled: the
program as it runs after the live downloads (Novation's program, keep the file local).

`--disasm-core1 FILE` writes core 1's internal P memory (0x0000–0x1FFF) at the end of the run, disassembled: Novation's
program, so keep the file local.

`--core1 core1-boot.u24` runs core 1 in the same process, booted ROM-style from its own stream and times, stepped
after each core 0 instruction until it reaches the same trace time. The two share the shared RAM (030000-037FFF): a
word one core writes there is copied into the other's memory after the instruction (DMA writes are not mirrored). Both
cores' Y:FFFFD0-FFFFDB is the inter-core communication block (ICC) as the DSP56720/56721 reference manual describes it
(chapter 14; the 56724 is taken to match): ICDR1/ICDR3 written by one core are read by the other as ICDR2/ICDR4, which
clears the flag, and ICPR2 is a poll word the other core reads as ICPR1. Every run reports ICC accesses per register.
Once a simulated millisecond the harness also compares the whole shared window in both cores and copies any word one
core changed that the per-instruction mirror missed, such as a DMA write (`window_words_copied` on the CORE1 line).

`--wav out.wav` writes what core 0 sends on its ESAI transmitters as 24-bit PCM at 48,046.875 Hz (the header says
48047): one channel per enabled transmitter (TE bits of TCR) and per slot of the frame (TDC + 1 in TCCR). Core 0 enables
TX4 only, in network mode with 2 slots of 32 bits carrying 24-bit words (TSWS 0x1F), so the file has 2 channels. The
harness paces each core's ESAI at 48,046.875 frames per trace second (48,037.5 at the default `--mips`, from whole
instructions per frame); dsp56300's own estimate ran it at 57,609. `out.wav.times.txt` gives the trace time of every
4800th frame, to line the audio up with the trace's markers. Core 1 enables no transmitter. The WAV line reports frame
and channel counts, how many frames held a non-zero word, and the ESAI setup it used. `ZERO_READS` lists, for each core,
the private X/Y ranges the program read that never held a non-zero word when read, busiest first: on a run without the
card's samples, the empty sample memory shows up there.

`--mips` sets the instruction rate (default 245.76, Arrhythmia's 163,840 cycles per 32-frame block) and `--run-us`
how long to run when there are no frames.
