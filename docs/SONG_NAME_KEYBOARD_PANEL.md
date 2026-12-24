# Song Manager · FM-1 naming keyboard mirror

![Actual host-rendered FM-1 LCD with the G key held and A selected by SELECT](song-name-keyboard-panel.png)

The 240×240 image is captured from the **compiled firmware renderer** using the normal strip canvas, palette and fonts, not a mockup or a physical dock capture. The example is Save As, with G held on the fifth pad of the second row. The editor inserted G at its caret and the matching LCD key is white. SELECT's independent choice A has a mint border on the first pad of the second row.

## Layout

The grid is the exact row-major [shared 32-pad map](SONG_NAME_KEYS.md), including positions on the numbers/symbol pages and the fixed six function keys. The narrow LCD tiles abbreviate Shift, Right, Space and Backspace as Shft, Rght, Spc and Del. A static soft mint fill identifies text keys, soft lilac identifies function keys, and near-white identifies held input, consistent with [PAD_STYLE](PAD_STYLE.md). The encoder's selected character stays outlined and visible in the SEL hint even when different pad(s) are held. The title/caret and remaining byte count are the existing shared editor display. K1, K2, SELECT, SEL, SEQ, HOME and SAVE remain labeled; no duplicate input buffer.

## Integration contract

Include [song-name-keyboard-panel.h](../firmware/song-name-keyboard-panel.h) after the existing panel helpers. Call `song_keyboard_panel_draw(editor, keys, epoch, destination_blocked)` instead of the character-strip draw while naming with the Rhythm pad keyboard. The renderer has no I/O beyond the normal LCD canvas, does not mutate the editor or key state, and draws nothing for inactive or stale sessions.

The destination flag is **not a display-name collision check**. Duplicate display titles are allowed by [the manifest](SONG_MANIFEST.md). Pass an independently verified destination-availability decision to both this draw and the existing FM-1 `song_panel_input` gate (whose parameter is named collision). A valid title and independently available destination permit confirmation; an occupied, ambiguous or unverified destination blocks it. No storage writes are authorized by the renderer or input proposal.

Redraw after *every* name, bank, caret, held-pad or destination change. Wire the [edge state](SONG_NAME_KEYS.md) from real ordered events and suppress musical input during naming; release, disconnect and cancellation need the documented retirement/actual-held-state suppression. This change does not wire app dispatch, the Rhythm's physical LEDs, the pad-event protocol or SAVE publication.

## Tests

Run `python -m unittest discover -s tests/firmware -p 'test_song_name*.py'` with generated firmware fonts available (normal host/device build). The host LCD harness checks that strips cover the full 240 rows without cuts, every one of the 32 tiles draws ink in its own bounds in all four banks, every press and release lights only its matching logical tile, quarantined entry keys do not light, SELECT is independent, a blocked destination refuses confirmation, and long UTF-8 titles, full names, cancel, confirm and stale epochs retain correct behavior. A same-name title is still confirmable when the caller verifies a free destination.

The actual live LCD and Rhythm-pad handoff remain [SM4 #1013](https://github.com/jason-bohan/CircuitBuddy/issues/1013). For owner acceptance, open Save As and test every row against the real Rhythm pads; change banks with either K2 or 123/Shift; test held-entry/release, a mixed encoder+pad title, and cancel without song changes. Check that no note or recording triggers during entry, that the white highlight follows physical hold/release, and that normal play resumes only after old held pads release. No physical writes are done here.
