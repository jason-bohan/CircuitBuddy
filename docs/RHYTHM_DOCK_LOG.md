# Rhythm-side dock log (#1274)

The Rhythm half of the computerless dock diagnostics. The FM-1 half is [#1273](https://github.com/jason-bohan/CircuitBuddy/issues/1273) ([SECOND_SCREEN.md](SECOND_SCREEN.md), `web/dock-diagnostics.js`). The FM-1 trace numbers its event kinds. The decoder adds `fm1_kind` to the Rhythm events that match one: `PROJECT` is FM-1 kind 4 (applied project), `BP_MASK` kind 5 (Buddy state) and `TRANSPORT` kind 6 (file/transport flags). The FM-1 times events in milliseconds since its boot and the Rhythm in frames since its boot, so line the two logs up on a shared change such as a transport start.

## What the Rhythm already logs (Arrhythmia 0.3.3, host 7474)

Checked against the pinned Arrhythmia source (9f4a5e2, `patches/src/devkit_abi3.c`, `cardwrite.c`, `docs/dev/devkit-sysex.md`):

- **No SD logger exists.** Nothing in Arrhythmia writes a log file.
- SysEx `09` is a 32-event RAM ring of panel inputs (pads, buttons, knobs). It holds no transport, project or file events. `tools/rhythm-renode/save_key_probe.py` reads it.
- SysEx `0B`, `0D` and `0F` report RAM counters (clock, DSP faults, a nonce-gated diagnostic report).
- The SysEx `10` card writer only writes files in `1:/MODULES` and `1:/ENGINES`, stops the running module and pauses while the sequencer runs. Module callbacks have no file API.

So there is no idle, exclusive writer that a module could use for a log file. This log stays in RAM and never writes to the card.

## Where the ring lives

A 272-byte ring at ITCM `0x3E00..0x3F0F`, written by the CircuitBuddy modules (Buddy Grid `02cbgrid.mod` and Blunt `08blunt.mod`). The layout is in [`rhythm-companion/dock-log.h`](../rhythm-companion/dock-log.h).

- Arrhythmia keeps pattern-write request blocks below `0x3E00` ("the top 512 B stay free", `pwrite.c`), and a module start only zeroes module RAM (`0x100..0x3FF`). So the ring survives a switch between Buddy Grid and Blunt.
- A module or engine install over SysEx `10` reuses the top of ITCM. After one, the ring starts again at entry 0, and the reader reports `RING_RESET`.
- A cold boot leaves ITCM undefined, so the first module frame creates the ring.

## What it records

Each module calls `dl_frame()` once per LED frame (Main task, scheduler suspended). It never writes from `clock()`, `input()` or the audio path. It logs one 8-byte entry when its state word changes: the host frame number (frames since boot, about 94 a second) and the word.

| Event | From | Meaning |
|---|---|---|
| `MOD_START` | both | A module started: Buddy Grid (2) or Blunt (8). Logged again when the same module restarts after the picker. |
| `TRANSPORT` | both | The Rhythm transport started or stopped, as the module's clock callback saw it. |
| `PROJECT` | Buddy Grid | Applied project slot and load parity (the AF 67 beacon's sample, #1048), or unknown. Blunt keeps the last value. |
| `BP_MASK` | Blunt | The Buddy Play tracks chosen in Blunt (what it announces on CC 124-126). Buddy Grid logs 0. |
| `SAVE` | Buddy Grid | `exit request set`: SAVE was pressed and Buddy Grid will hand over once queued edits drain. `exit request cleared`: the request ended, which can also mean a failed queued write, a cancel or a module restart. Neither edge is a native SAVE result (#1231 keeps that boundary). |
| `EXIT` | both | The Projects exit request, `exit request set` or `exit request cleared`, with the same meaning. |
| `DROP` | reader | More than 32 entries were written since the last read. The count of lost entries is given. |
| `RING_RESET` | reader | The ring was created again (cold boot, card install, or first read). |

Every decoded event carries `baseline`. It is true for the first retained entry on a first read, after a `RING_RESET` and after a `DROP`: that entry is the state as first seen, not a change. Don't use a baseline transport, project or mask state to line the Rhythm log up with the FM-1 trace. Use an edge between two adjacent known states (`baseline` false).

`FILE_BEGIN`, `FILE_END` and `FILE_RESULT` are reserved but not recorded yet. The Novation file service runs in stock firmware, and the stock memory field that shows an open file session hasn't been found on the 7474 emulator. Until it is, file-session events come from the FM-1 side (#1273).

## Reading it

`tools/rhythm_dock_log.py` reads the ring with SysEx `7D` (read 32 bytes of module ITCM, read-only, served by the Rhythm's Main task): nine requests, then the header again to check that nothing changed during the read.

- `Reader(send, busy)` refuses to read while `busy()` says a file session or native SAVE is in progress, because `7D` shares the USB MIDI port with the Novation file service.
- `decode()` turns a ring image into the named events above, with a cursor so that repeated polls give only new events.
- `python3 tools/rhythm_dock_log.py --port "Circuit Rhythm"` reads the unit directly (needs `pip install mido python-rtmidi`, and nothing else using the port). `--decode dump.bin` decodes a saved 272-byte image.

## Cost

- Buddy Grid grew 100 bytes, to 13,516 of its 13,520-byte limit. Any further Buddy Grid change has to find its own room.
- Blunt grew 136 bytes, to 3,244 bytes.
- A frame with no change writes one word (the frame number). `tests/rhythm/test_dock_log.py` checks that, checks that the ring survives a module switch, that an overflow is reported as `DROP`, and that both modules send the same MIDI, notes and lights as before the ring.

## Stock 7474 proof (Renode)

`tools/emulation_dashboard/dock_log_guest.py` ran on 2026-12-29 against the pinned 7474 application and synthetic NOR, with fresh guests on disposable synthetic cards (about 12 minutes). It compares the module images from before the ring (d98bb13) with the new ones:

- Buddy Grid: load, Play, Stop, a Track 1 level edit, then three panel SAVE presses. Old and new gave the same native state (slot 0, running 1 then 0, level 100, step 6 off), the same six module MIDI messages (CC 94 and CC 67 on channel 16) and the same saved project (level 83, SHA-256 `2082a53c…ca55eed`).
- Blunt: load, Play, Stop. Same native state. Blunt sent no module MIDI in either run, so only the state was compared.
- The old images leave no ring. With the new ones the ring read back over `7D` as `MOD_START` Buddy Grid, `PROJECT` slot 0, `TRANSPORT` on and off, then `SAVE` `exit request set` after the SAVE press (logged by the earlier decoder wording as "exit to native SAVE"). In a Buddy Grid → Blunt switch the earlier entries stayed, followed by `MOD_START` Blunt and its `TRANSPORT` changes.

Limits: module MIDI sent during the panel Play/Stop request itself isn't captured by the harness. No file-session, Buddy Play track or `DROP` events came up in these runs.

Physical check: bench row 1.58 in [BENCH_SESSION.md](BENCH_SESSION.md).
