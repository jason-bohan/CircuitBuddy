# Song Manager name editor · shared core

[SM3 #1012](https://github.com/jason-bohan/CircuitBuddy/issues/1012) /
[core #1024](https://github.com/jason-bohan/CircuitBuddy/issues/1024).
The [freestanding editor](../firmware/song-name-editor.h) implements **one**
bounded text/cursor/session shared by future FM-1 and Rhythm controls. It is
not yet wired to an FM-1 page or the Rhythm's keyboard/module, and does not
write anything, open a project or generate an ID. Antigravity's refactor
claims take precedence over integration changes. The 240×240 screen and
pad-mirroring behavior are separate SM3/SM4 acceptance work.

## State and gesture contract

Initialize one caller-owned, zeroed `struct song_name_editor` (76 bytes on
the tested host, at most 80 by the test). Begin with the intended action,
a fresh positive, monotonically increasing session epoch and initial title
bytes. No second begin overwrites an active or confirmed editor. UTF-8 title
bytes, not code points, count toward the 64-byte limit in
[SM2's manifest](SONG_MANIFEST.md#identity-and-revision). The editor validates
initial UTF-8 without normalizing, truncating or silently replacing bytes.
ASCII printable characters are insertable; preexisting valid Unicode scalar
sequences can be preserved, traversed and deleted without splitting a UTF-8
sequence. The future panel renderer must show unsupported glyphs safely;
cursor position here is a byte offset at a scalar boundary, not a pixel
column or Unicode grapheme index.

| FM-1 gesture | Core operation | Behavior |
| --- | --- | --- |
| SELECT turn | `song_name_browse` | Wrap selection within the current bank; no insertion. |
| SEL press | `song_name_insert_selected` | Insert selected character at cursor, advance cursor. |
| K1 turn | `song_name_cursor` | Move left/right one Unicode scalar per tick, clamp at ends. |
| K2 turn | `song_name_bank` | Cycle upper case, lower case, digits, symbols; a changed bank starts at its first character. |
| SEQ press | `song_name_backspace` | Delete whole scalar immediately before cursor, no operation at start. |
| SAVE press | `song_name_confirm` | Validate nonempty name with no leading/trailing whitespace. Freeze a proposal; nothing saved yet. |
| HOME/cancel | `song_name_cancel` | Retire edit/proposal before it is consumed; original caller title remains unchanged. |

Rhythm pad input must use the same `song_name_insert`, cursor, bank and
backspace operations. The upper/lower case banks contain A–Z and a–z,
digits 0–9, and a complete printable ASCII symbol bank including Space.
There must be no second buffer on the Rhythm. This core doesn't map pads
or send SysEx; SM4 must take account of [pad style](PAD_STYLE.md) and
the refactored input protocol. The screen adapter should render the current
text, cursor, selected character, active bank, bytes remaining, and action
hints. The editor provides those fields directly: `text`, `cursor`,
`length`, `bank`, `song_name_selected` and `song_name_remaining`. A
refused insert at capacity or a whitespace-only/invalid confirmation
must show a reason and preserve the working text.

Each gesture carries the epoch of the active editor session. The controller
serializes inputs from both panels, assigns the event epoch when admitted,
and drops retired or duplicate press events before dispatch; the core rejects
the wrong epoch. Do not stamp a late message with a new epoch. A project/pack
change, unplug or canceled naming gesture must cancel the old epoch, including
a frozen proposal not yet consumed. Flush pending inputs before reinitializing
controller state; don't recycle epochs while any old event can arrive.
The caller must suppress musical triggers, recording and unrelated commands
while editing (still SM4 integration work).

## Save proposal versus storage

The four intents are `SONG_NAME_SAVE`, `SONG_NAME_RENAME`,
`SONG_NAME_SAVE_AS`, and `SONG_NAME_DUPLICATE`.
A successful confirm freezes input. `song_name_take` returns the title
and exact intent once for that epoch, with `new_id` true for Save As or
Duplicate and false for Save/Rename. No new UUID is allocated here; SM5
allocates and verifies the revision using SM2. Duplicate display titles
are valid; the index distinguishes identities instead of asking the core
to infer an overwrite. On a rejected confirmation nothing is consumed.
Once a proposal is taken, its downstream owner must still confirm the
same song/project, stopped transport and correct storage destination
before any write. A failed write does not mean "Song saved."

## Evidence

```sh
PYTHONPATH=tests/firmware python -m unittest -v test_song_name_editor
```

The host C harness compiles the **actual header** with warnings as errors
and checks mixed SELECT and pad-style inserts, full 64-byte buffer,
all printable ASCII banks, huge encoder deltas, Unicode cursor/delete,
malformed UTF-8 and trim, empty/oversized titles, active-session refusal,
retired input, canceled frozen proposal, single consumption and distinct
copy/rename intent. This is not a physical test, screen test or module
build; no static firmware RAM has been added because the core is not wired
to app.c yet. Future integration must lease/budget state, prove the actual
screen and release/cancel behavior, and respect the existing RAM reserve.
