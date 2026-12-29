# Diagnosing a Buddy Play lookup

Run these commands from the repository root under Linux or WSL with the
linked-test dependencies, recursive FM-1 submodules and compiled Blunt module.
The runner compiles the FM-1 host. It drives the Blunt module in a Rhythm
stand-in with a synthetic card. Both inputs and outputs stay local.

```sh
python3 tests/linked/dock_reference_run.py --case ready --out ready.json
python3 tools/dock_reference.py circuitbuddy-dock-trace.json --against ready.json
python3 -m unittest discover -s tests/linked -p 'test_dock_reference*.py' -v
```

Choose a fresh output filename for each case. Leave off `--out` to print JSON.

| Case | What to look for |
| --- | --- |
| `ready` | BEGIN, ACK, directory and END. PRESET selects Blunt, the FM-1 sends one note-on and note-off pair, and the final host readiness probe reads 2. |
| `refusal` | The card answers BEGIN with `FILE_RESULT refused-03`. The host closes the session without requesting the directory. |
| `timeout` | BEGIN receives no reply. The runner checks that the pending job clears and readiness stays at 0. |
| `link-loss` | The test disconnects during a held note. The host clears readiness. The earlier successful directory exchange still appears. |

For the FM-1 Bluetooth viewer, start tracing before the lookup, perform the
gesture once, stop and download the local JSON. The reader accepts
`circuitbuddy-dock-trace-v1` from [the viewer](https://github.com/jason-bohan/CircuitBuddy/pull/1276).
Omit `--against` to inspect the events alone. Check the `BP_READY` timeline.
The final `bp_ready` can be 0 after closing a preset that reached 2 earlier.
An FM-1 TX event records submission. Check for a separate RX acknowledgement.

The viewer omits directory entries, data blocks and the directory type.
Comparison skips those fields on both sides. A busy submission, write job
or opcode 1 without a read/write flag makes the comparison inconclusive.
For a successful lookup the five shared events are FILE_BEGIN, FILE_ACK,
DIRECTORY, DIRECTORY_COUNT and FILE_END. A refusal can instead show
FILE_BEGIN, FILE_RESULT with `refused-03`, and FILE_END. Repeated attempts
count separately, so a single refusal differs at event 4 from two attempts.

The reader also accepts a saved Renode `usb` array or continuous `phases` from
`native_save_trace.py`. Choose a recording covering the same operations as the
reference. `F->R` denotes the USB host sending to the Rhythm and `R->F` the
reply. In a standalone Renode capture the host can be a test driver. The
reader cannot identify that host or infer FM-1 readiness, so `bp_ready`
is null. Times are relative to the first observed MIDI message in each log.

Comparison checks file operations in order, including direction, available
object types and refusal code. `first_difference` counts file events starting at 1.
Matching operations alone cannot establish a successful load, audible output,
or a live BLE connection. Exit status 0 means the report was generated and
any requested comparison matched. Status 1 means different or inconclusive.
Status 2 means invalid or incomplete input.

Keep raw captures local. Reports retain at most 256 events with a drop count.
Note and controller traffic is counted without pitches or values. File bytes
and filenames stay out of the report. The reader rejects inputs over 32 MiB
and captures marked as incomplete. A report with drops, unknown file commands
or write traffic cannot establish a match.
