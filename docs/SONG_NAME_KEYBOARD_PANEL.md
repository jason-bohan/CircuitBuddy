# Song Manager · FM-1 naming keyboard mirror

![Actual host-rendered FM-1 LCD with the G key held and A selected by SELECT](song-name-keyboard-panel.png)

The 240×240 image is captured from the **compiled firmware renderer** using the normal strip canvas, palette and fonts, not a mockup or a physical dock capture. The example is Save As, with G held on the fifth pad of the second row. The editor inserted G at its caret and the matching LCD key is white. SELECT's independent choice A has a mint border on the first pad of the second row.

## Layout

The grid is the exact row-major [shared 32-pad map](SONG_NAME_KEYS.md), including positions on the numbers/symbol pages and the fixed six function keys. The narrow LCD tiles abbreviate Shift, Right, Space and Backspace as Shft, Rght, Spc and Del. A static soft mint fill identifies text keys, soft lilac identifies function keys, and near-white identifies held input, consistent with [PAD_STYLE](PAD_STYLE.md). The encoder's selected character stays outlined and visible in the SEL hint even when different pad(s) are held. The title/caret and remaining byte count are the existing shared editor display. K1, K2, SELECT, SEL, SEQ, HOME and SAVE remain labeled; no duplicate input buffer.

## Using the direct USB hub

1. Finish recording. Release any held edit steps and leave layout editing.
   Open the FM-1 editor with **HOME + SAVE**.
2. In the updated Rhythm Buddy Grid, hold **Mixer**, tap **Save** and
   release Mixer. Check for mint and lilac pads and **CR LIVE** on the FM-1.
   If those indicators are absent, release the controls and check the link
   before playing any pads. An older module still has its old Save behavior.
3. Use the 32 pads or FM-1 controls together. K4 left shows the character
   strip. K4 right or a new pad press returns to the map. A key held at
   entry must be released before it can type.
4. Release all pads and tap **Save on the Rhythm once** to leave keyboard
   mode. It refuses to leave with a pad held. Confirm the RAM draft with
   **FM-1 SAVE** or cancel with **FM-1 HOME**. Outside keyboard mode the
   usual Rhythm Save/exit action applies.

The pinned 7474 module can send MIDI only. Opening or closing the FM-1
editor cannot remotely switch the Rhythm. If the FM-1 cancels, changes
projects or disconnects first, Buddy Grid stays in silent typing mode
until the local exit gesture. For a reconnect, wait for CR LIVE again.
The keyboard is for the direct hub with Buddy Grid running. It does not
take over the stock Rhythm pages, PC bridge or other modules.

## Wire and ownership

Buddy Grid tracks a separate physical 32-bit mask on every pad event.
On entry it releases only live piano owners through their normal note-off
path. The sequencer keeps its gates. Typed presses, buttons and knob turns
cannot reach performance, edit or recording handlers. Existing transport
and project reporting continue. The OXI convention of soft static colours
and near-white held pads is adapted to 26 text and six function positions.

On USB cable zero, polyphonic key pressure messages with status 0xAF
use these decimal keys. The FM-1 accepts them only from the connected
Rhythm on the direct route.

| Key | Data |
| --- | --- |
| 32–36 | Actual down-mask, least significant seven bits first, four bits in the final packet |
| 37 | Pad 0–31 in bits 0–4, bit 5 set on press and clear on release |
| 38 | Exit after all pads lift |

The initial snapshot and refresh every eight frames establish ownership.
Only an edge types. A complete snapshot repairs lost releases and quarantines
unobserved presses. Incomplete snapshots are discarded. After 400 ms without
a complete refresh the FM-1 clears highlights and waits for a new snapshot.
An offline lift disappears from the next baseline. A continuous hold cannot
type again until a real lift and press. A missed character must be retyped.
No automatic restart, card writes or guessed all-up state are required.

The panel's blocked flag mirrors the editor's confirmation gate. The
current RAM draft guard prevents copying a draft over itself. It cannot
prove destination availability on a card. Duplicate display titles are
allowed by the [manifest](SONG_MANIFEST.md). The storage owner must
independently verify identity and destination before writing.

## Tests

Run `python -m unittest discover -s tests/firmware -p 'test_song_name*.py'` with generated firmware fonts available (normal host/device build). The host LCD harness checks that strips cover the full 240 rows without cuts, every one of the 32 tiles draws ink in its own bounds in all four banks, every press and release lights only its matching logical tile, quarantined entry keys do not light, SELECT is independent, a blocked destination refuses confirmation, and long UTF-8 titles, full names, cancel, confirm and stale epochs retain correct behavior. A same-name title is still confirmable when the caller verifies a free destination.

The paired test in `tests/linked/test_song_grid.py` runs the compiled
Buddy Grid image and FM-1 host against a synthetic card. It checks the 32
LED triples, FM-1 highlights, mixed typing, shared live/sequencer pitch,
record suppression, missed edges, project changes, and unplug both with and
without a release. This is simulated evidence for [#1013](https://github.com/jason-bohan/CircuitBuddy/issues/1013).

## Owner bench pending

With the matching firmware and module on a backed-up rig, follow the steps
above. Check all four rows and both bank controls. Hold G, disconnect USB,
release G and reconnect. Reopen the editor and verify an empty caret and
no stuck key. Repeat while continuing to hold G until after re-entry.
Confirm that only a fresh press types, HOME leaves the old draft unchanged,
and returning to performance never retriggers a held key. Check that
keyboard Save does not launch a Parts write or exit Buddy Grid.
