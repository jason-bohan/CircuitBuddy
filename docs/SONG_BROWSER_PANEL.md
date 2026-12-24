# Songs on the FM-1

| Filtered list | Dependency detail |
| --- | --- |
| ![Two Midnight Run songs on different packs](song-browser-list.png) | ![Vocal take 02 missing on pack 07](song-browser-detail.png) |

These 240 × 240 captures use the firmware renderer and synthetic observations.
The second Midnight Run is incomplete. It can be inspected, but its missing
take blocks Open. The panel draws a supplied snapshot and has no device,
storage or input side effects.

## Connecting the browser model

Include `song-browser-panel.h` after the panel helpers. Use the same immutable
snapshot for the rows, filter, current selection and details. The adapter
retains the browser view ID and row keys. Labels and row positions can
repeat across scans and are never valid identifiers.

- For `song_list_draw`, pass the already filtered rows in model order.
  Use the position of the selected key or −1 when there is no match.
  Start a scan with the scanning state. Unknown card, failure and idle
  states hide old rows even if a stale array is supplied.
- Supply the zero-based pack and one-based project exactly as stored in
  the binding. Use −1 for absent values. The panel adds one only to the
  displayed pack. Preserve the model's openable flag and warning about
  newer unverified revisions. Unknown states default to unverified.
- SELECT moves through the model. SEL inspects the exact selection.
  For `song_detail_draw`, pass its revision as decimal text and the entire
  matching file list, including files outside the five visible rows.
  Offset is the zero-based first visible file. SEQ goes back.
  The LCD abbreviates long labels and displays unsupported glyphs as ?.
- SEL on an eligible detail may request the model's Open flow. Revalidate
  the view and identity through the [selection gate](SONG_SELECTION.md).
  The hint is never permission to change a project or a report of success.

## Verification

Build the host fonts and run
`python3 -m unittest discover -s tests/firmware -p test_song_browser_panel.py`.
The test captures every LCD strip and checks page changes, duplicate
locations, stale selection, missing dependencies, invalid bindings and
off-screen file failures. The optional two arguments to the C harness
write the example list and detail frames as big-endian RGB565.

Live input dispatch, transport of verified snapshots, manual selection,
repair and restoration remain part of [#1016](https://github.com/jason-bohan/CircuitBuddy/issues/1016).
