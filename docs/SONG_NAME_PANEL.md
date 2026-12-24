# FM-1 song naming

![Save As with Midnight Run and M selected](song-name-panel.png)

This is a 240 × 240 host capture from the FM-1 renderer. The screen and
input adapter are isolated for #1012 pending app dispatch integration.
The browser song picker has its own layout.

Turn SELECT to browse the seven-character strip and press SEL to insert
the highlighted character. K1 moves the caret. K2 cycles uppercase,
lowercase, digits and symbols. The open box in symbols inserts a space.
SEQ deletes the preceding character. HOME discards the edit. SAVE confirms
a valid, available name. The counter measures UTF-8 bytes. Unsupported
characters display as one question mark per scalar and survive editing.

## Integration contract

Include `song-name-panel.h` after `panel-ui.h`. Begin one shared editor
session with the intended action and a fresh epoch. Route its controls
exclusively to `song_panel_input` while editing. Serialize CR edits on the
same session before evaluating the current title against the song index.
Pass that collision result to both input and drawing, excluding the
current ID for Save and Rename. Recompute after edits before repainting.
HOME wins over every other panel control. Bank, selection and cursor
deltas precede SEQ, SEL or SAVE, in that priority order.

Draw on entry and changes. On confirmation consume the proposal once.
Save and Rename retain the ID. Save As and Duplicate require a new ID.
The owner must recheck availability before committing. The panel never
writes to storage or changes the loaded song.

## Bench after wiring

1. Open Save As. Check the header, selected character, caret and remaining
   bytes. Move through both ends of each bank and a long name.
2. Insert with a Rhythm pad, move back with K1, then insert using SEL.
   Expect one caret and both edits in order. HOME must leave the song intact.
3. Try an empty name, outer spaces and another song's name. SAVE should stay
   disabled. Confirm a unique name and verify the ID behavior above.
