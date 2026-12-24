# Song Manager · FM-1 naming keyboard mirror

![Actual host-rendered FM-1 LCD with the G key held and A selected by SELECT](song-name-keyboard-panel.png)

The 240×240 image is captured from the **compiled firmware renderer** using the normal strip canvas, palette and fonts, not a mockup or a physical dock capture. The example is Save As, with G held on the fifth pad of the second row. The editor inserted G at its caret and the matching LCD key is white. SELECT's independent choice A has a mint border on the first pad of the second row.

## Layout

The grid is the exact row-major [shared 32-pad map](SONG_NAME_KEYS.md), including positions on the numbers/symbol pages and the fixed six function keys. The narrow LCD tiles abbreviate Shift, Right, Space and Backspace as Shft, Rght, Spc and Del. A static soft mint fill identifies text keys, soft lilac identifies function keys, and near-white identifies held input, consistent with [PAD_STYLE](PAD_STYLE.md). The encoder's selected character stays outlined and visible in the SEL hint even when different pad(s) are held. The title/caret and remaining byte count are the existing shared editor display. K1, K2, SELECT, SEL, SEQ, HOME and SAVE remain labeled; no duplicate input buffer.

## Integration contract

The FM-1 opens the map on HOME + SAVE. K4 left switches to the
character strip and K4 right returns to the map. Both use the same
session. A new logical pad press reveals the map automatically.

The physical adapter still needs to route events to the following
functions in `song-name-session.h` on the input thread.

1. Call `cb_song_pads_begin(epoch, held)` with the current editor epoch
   and an observed down-mask. Already-held pads stay quarantined until release.
2. Forward ordered row-major edges through `cb_song_pad(epoch, pad, down)`.
   Consume them exclusively, including stale and refused events.
3. On exit, disconnect or project change, call `cb_song_pads_end(epoch)`.
   HOME and SAVE retire the keyboard immediately. The matching end call
   retrieves any held mask once. Suppress those physical keys until release.
   A new pad session cannot replace an uncollected held mask.

The panel's blocked flag mirrors the editor's confirmation gate. The
current RAM draft guard prevents copying a draft over itself. It cannot
prove destination availability on a card. Duplicate display titles are
allowed by the [manifest](SONG_MANIFEST.md). The storage owner must
independently verify identity and destination before writing.

## Tests

Run `python -m unittest discover -s tests/firmware -p 'test_song_name*.py'` with generated firmware fonts available (normal host/device build). The host LCD harness checks that strips cover the full 240 rows without cuts, every one of the 32 tiles draws ink in its own bounds in all four banks, every press and release lights only its matching logical tile, quarantined entry keys do not light, SELECT is independent, a blocked destination refuses confirmation, and long UTF-8 titles, full names, cancel, confirm and stale epochs retain correct behavior. A same-name title is still confirmable when the caller verifies a free destination.

Physical pad routing, LEDs and linked-device verification remain [SM4 #1013](https://github.com/jason-bohan/CircuitBuddy/issues/1013). For owner acceptance, open Save As and test every row against the real Rhythm pads; change banks with either K2 or 123/Shift; test held-entry/release, a mixed encoder+pad title, and cancel without song changes. Check that no note or recording triggers during entry, that the white highlight follows physical hold/release, and that normal play resumes only after old held pads release. No physical writes are done here.
