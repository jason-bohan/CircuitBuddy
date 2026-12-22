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

# 2. Build against a dsp56300 checkout that has the SHI (2026-09 or later):
cmake -S tools/rhythm-dsp-emu -B build/rhythm-dsp -G Ninja -DCMAKE_BUILD_TYPE=Release -DDSP56300_SOURCE=/path/to/dsp56300
cmake --build build/rhythm-dsp --target rhythm-dsp

# 3. Run core 0 on the recorded frames:
build/rhythm-dsp/rhythm-dsp --boot build/rhythm-renode/dsp-core0/core0-boot.u24 \
    --frames build/rhythm-renode/dsp-core0/core0-frames.txt --out build/rhythm-renode/dsp-core0/report.txt
```

`--mips` sets the instruction rate (default 245.76, Arrhythmia's 163,840 cycles per 32-frame block) and `--run-us`
how long to run when there are no frames.
