# Song Manager · SM4 shared pad keyboard map

This is the isolated logical keyboard for [SM4 #1013](https://github.com/jason-bohan/CircuitBuddy/issues/1013), using the [shared name editor](SONG_NAME_EDITOR.md).
The [header](../firmware/song-name-keys.h) has no hardware I/O, song writes, or global state. It is not yet wired to the Rhythm grid or the FM-1 screen.

## Four rows of eight

The same lookup supplies both the pad action and the mirrored label. The caller translates physical pad events to row-major zero-based 0–31 indices; these are not MIDI note numbers. The final six positions are fixed functions in all banks.

| Bank | Row 1 | Row 2 | Row 3 | Row 4 |
| --- | --- | --- | --- | --- |
| Upper | Q W E R T Y U I | A S D F G H J K | Z X C V B N M L | O P Shift 123 Left Right Space Backspace |
| Lower | q w e r t y u i | a s d f g h j k | z x c v b n m l | o p Shift 123 Left Right Space Backspace |

The numbers page starts with 1–0 and then common punctuation. Its exact 26 text keys are `1234567890!@#$%^&*()-_=+[]`.
The symbols page begins with the remaining punctuation: double quote, apostrophe, comma, dot, slash, colon, semicolon, less-than, greater-than, question, backslash, backtick, braces with vertical bar, and tilde; the final ten positions repeat 1–0. Together these pages, the letter pages and the dedicated Space key reach every printable ASCII character. Some punctuation lives on the numbers pad page because 26 positions cannot fit all punctuation; the FM-1 SELECT character strip still uses the core's digits and symbols lists.

Shift toggles upper/lower from letters and returns to upper from either numeric page. 123 switches from either letter bank to digits, then symbols, then upper. K2 can still cycle the four editor banks directly; both mirrors read the same editor bank. Left and Right move one Unicode scalar, Space inserts a literal space, and Backspace removes the previous scalar. A full 64-byte name cannot grow.

## Input and display coordination

- Use one editor and one zero-initialized caller-owned edge state. Begin with the editor's exact fresh epoch and the observed physical pad-down bitmap. Quarantine already-held pads until released. No duplicate start of the same session.
- Serialize CR events and FM-1 panel controls. Route CR pad edges **exclusively** to this keyboard when naming. Drop every stale/invalid naming event; never fall through to musical input. Use ordered, epoch-tagged press/release events, not auto-repeat. Distinct reordered edges within one epoch would require transport ordering or sequence numbers in the future adapter.
- Use `song_key_lookup` for both labels and action roles. `song_keys_highlight` reports only genuinely held keys pressed in this session. Following [PAD_STYLE](PAD_STYLE.md), held keys should be near-white, available keys soft static, and the six fixed functions distinguishable by labels and a separate soft colour. These are semantic roles, not physical LED values, animation or a tested LED implementation.
- Retire the edge state on confirm, cancel, project change or disconnect. A retirement with an old epoch cannot clear a new session. The physical adapter must continue tracking actual pad state, using the returned held bitmap intersected with its current observations to suppress normal grid triggers until release, and begin a new session with actual held state. Do not replay any naming press into the musical grid. Confirmed names and once-only proposals stay in the editor; the storage owner validates the save destination independently.

## Verification and remaining wiring

Run `python -m unittest discover -s tests/firmware -p 'test_song_name*.py'`.
The host test compiles the C map with warnings-as-errors and undefined-behavior sanitizer. It checks all 32 positions in each bank, full printable coverage, both bank keys, shared encoder/pad bank state, UTF-8 cursor/delete, duplicate press suppression, held-entry quarantine, stale release/retirement, full name and confirmation. This establishes logical input behavior only.

The remaining [SM4 issue](https://github.com/jason-bohan/CircuitBuddy/issues/1013) must route real Buddy Grid input without note triggers, recording or unrelated commands; mirror the same 4×8 layout/highlights on the FM-1; and verify mode entry/exit, unplug, project changes, and mixed inputs on the linked simulator before physical acceptance. Existing #1020 refactor files and #1027 renderer were not touched.
