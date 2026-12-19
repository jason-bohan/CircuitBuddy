# Phone display response: controls first, rendering second

The OP-Z is a useful reference for a screen that responds to physical controls, not evidence for how its app draws. The [official app guide](https://teenage.engineering/guides/op-z/app) describes the paired controls, and [published OP-Z USB measurements](https://github.com/kmorrill/op-z-sysex/blob/main/docs/native-state-sync-analysis.md#latency) time small MIDI state updates separately from larger project transfers. Those numbers do not measure a touchscreen or Bluetooth.

## What we can reproduce now

Run the following after generating the host simulator headers with the Linux setup in the README:

```sh
python -B -m unittest discover -s tests/firmware -p 'test_display_feedback.py'
```

The regression drives the existing firmware sender and iPhone decoder with fixed packet budgets. It simulates **the state after a control changes**; it does not press an actual knob or draw an iPhone frame.

| Case | Baseline observed on `83a813c` |
| --- | --- |
| Trim knob, idle / new waveform pending | 1 / 7 send opportunities at the selected budget; the intermediate blocked value never replayed |
| Scan turn during a dense roll refresh | 4 send opportunities before the latest value arrived; the finished roll still had all 21 notes |
| Page change during waveform transfer | New page seen on the next opportunity; the incomplete old transfer didn't block the page |
| Kit pad held then released | Both visible states delivered with capacity available; this does not cover a whole tap during a blocked interval |

The counts are **send opportunities, not milliseconds**. Assertions check correct latest values and eventual delivery with the chosen budgets; they do not require the current ordering.

## Controls ahead of bulk transfers (slice 8)

`phone_logical_step` in `firmware/phone-display.h` now sends HELLO and PAGE first, as before, then **controls** (TRANSPORT, KNOBS, MARKERS, CURSOR, DESTINATION, KIT, ENGINE), then **bulk** (STATUS, RACK, TITLE, VIEW, PEAKS, pad names and thumbnails, PHRASE). Each bulk transfer resumes where the link last filled. If controls used the room and left bulk blocked, bulk leads the next step, so a sweeping knob or a running playhead cannot starve a transfer. Under constant control traffic a value waits at most one extra step, and bulk moves at least every other step.

A pad pressed and released while the link is full is shown pressed once, then released, so a whole tap no longer disappears. A held pad stays shown as held.

`tests/firmware/logical_priority.c` (run by `tests/firmware/test_display_feedback.py`) measures this with 24 packets per step. One 20-packet note fragment fits in a step; two do not. It checks the worst case over every point in each transfer. After each case, a fresh viewer gets a full snapshot with unlimited room, and the interrupted viewer must match it field for field.

| Worst case, 24 packets per step | Before (`594aff8`) | After |
| --- | --- | --- |
| Trim knob during a five-fragment waveform transfer | 6 steps, 99 packets | 1 step, 19 packets |
| Scan during a dense 140-note bar (20 fragments) | 21 steps, 407 packets | 1 step, 7 packets |
| Scan sweeping on every step while that bar streams | 20 steps behind | 1 step behind; bar complete in 40 steps |
| Pad tapped and released while the link is full | press and release lost | both shown |
| Final state equals a full snapshot | yes | yes |

The snapshot check found one decoder difference. The iPhone decoder kept the previous page's knob values after a page change, while the browser decoder cleared them. `LogicalState.c` now clears them too. The older harness, `tests/firmware/logical_pressure.c`, now gives the first notes 24 packets instead of 20, because ENGINE goes ahead of them.

These numbers are still send steps in the simulator, not phone redraw time. Real USB and Bluetooth delays are the owner bench in step 3 below.

## Redraw only what moves (slice 9)

The browser second screen (`web/second-screen.js`) now paints what doesn't move into offscreen layers and copies them back: the sample waveform with its markers, the phrase roll with its keyboard and notes, the song rack, each kit pad, the WTS frame stack, the Bass filter curve, the FM operators and trace, and the Organ drawbars. Only the playhead, cursor, arp step, knob strip and Scan, Decay or Rotor readouts repaint each message. Each layer's key holds everything it reads plus the canvas size and transform. Page, track, zoom, marker, engine and resize changes therefore repaint it. Add `?timing` to the address to log receipt, decode and draw times to the console.

[`tests/second_screen/second-screen-redraw.mjs`](../tests/second_screen/second-screen-redraw.mjs) replays every `design/second-screen/*.syx` recording through the real decoder and drawing code. Each recording gets a motion tail: playhead, pad hits, knob turns, zoom, and page, track and engine changes, plus a resize. It replays once with layers and once without. A recording canvas resolves each layer copy into the operations it holds, and all 279 frames draw identically. Canvas calls per message, before → after:

| Message | Before | After |
| --- | --- | --- |
| CURSOR (sample playhead) | 385 | 38 |
| TRANSPORT (phrase/song playhead, arp step) | 394 | 54 |
| KNOBS | 315 | 41 |
| STATUS | 393 | 44 |
| ENGINE (Scan, Decay, Rotor turns) | 659 | 209 |
| KIT (pad hit) | 147 | 89 |
| PEAKS, PAGE, MARKERS (layer repainted) | 259, 192, 284 | 266, 197, 291 |

That is 102,249 calls before and 26,805 after (74 % fewer). A repainted layer costs about 7 calls for the copy. The iPhone scene (`ios/CircuitBuddyDisplay/LogicalScene.c`) is not cached yet. It draws through `CBCanvas` callbacks inside UIKit's `drawRect`, so a cache belongs in `DisplayApp.m` as a `CGLayer` per key. Core Graphics can't run in the Linux host tests, so that change needs Xcode and profiling on the phone. The web layer keys are the recipe.

### iPhone timing run

On a Mac, open `ios/CircuitBuddyDisplay.xcodeproj`. In the Run scheme's Arguments tab, enable `-CBDisplayTiming` under Arguments Passed On Launch. Run the app on the phone and filter the Xcode console for `CBTiming`. Disable the argument for normal use.

Wait for the initial logical display to draw. In Live, turn Scan on the WTS page (`scan`), change pages (`page`), and tap and release a pad on the Kit page (`pads`, a held-pad bitmask). Switch to Song, wait for its first draw, then start and stop playback (`playing`, 1 or 0). Repeat each gesture idle and during a waveform or dense roll transfer. Record the app build, phone and link alongside the console output.

| Console field | Interval |
| --- | --- |
| `main_wait_ms` | CoreMIDI callback entry to decoder start on the main queue, including copying the packet list |
| `decode_ms` | Main-thread decoding of the callback's bytes |
| `draw_wait_ms` | End of decode to entry into the first UIKit draw of the surviving value |
| `draw_ms` | Entry into that draw through completion of the Core Graphics scene |
| `receipt_to_draw_end_ms` | Sum of the four intervals on the same monotonic clock |

Each control retains one pending timestamp. Duplicate values and unrelated traffic preserve it. A newer value replaces it and increments `superseded`. Returning to the previously drawn value before UIKit draws produces a superseded count alone. Each callback contributes its final decoded state, so press and release within a single callback can yield no row. For split SysEx the receipt time comes from the callback that completes it. The first draw after connection or a local Song/Live switch establishes a baseline. Pixel fallback is outside this probe.

Report the median and worst total for each gesture and link, and record superseded counts and missing gestures separately. The phone clock starts after the MIDI link and ends before screen presentation. Use the same-frame video in step 3 for physical control-to-visible latency. `tests/store/test_display_timing.py` checks timestamp selection with the real decoder and a synthetic clock. The Xcode build, Core Graphics timing and USB/Bluetooth comparisons require the Mac and phone bench.

## Next slices

1. **Deliver control feedback before bulk data.** Done in software; see above. Keep page and revision ordering. After that, give visible knob values, page state and pad feedback a bounded wait; then let waveform and note chunks make bounded progress. Keep only the latest value while a knob sweeps, but test a quick press/release separately so a whole tap cannot vanish behind a snapshot. Don't smooth away real button changes or invent missing mappings. Start by moving the Trim and Scan paths through the existing replay and compare measured burst counts. Coordinate with the existing sender and decoder owners.
2. **Measure and reduce the iPhone's draw work.** Record receipt, main-thread decode, and first draw of the new value as separate times. Compare a Scan turn, page change, pad tap, and play/stop, both idle and mid-transfer. Keep the existing graphics. Cache stable waveform or kit artwork by revision and redraw only the moving marker, highlight, or affected text where profiling shows that helps. Consider interpolating only the playhead, and freeze it on Stop or lost sync. Confirm the cache invalidates on track, zoom or page changes.
3. **Owner bench after the software checks.** Film a control, the FM-1 and the phone in the same frame, or use the app's timestamps alongside the video. Compare USB and Bluetooth **where the same phone supports the connection**, and note the build, phone and link. Repeat each gesture idle and with a waveform or dense roll loading. Record median/worst visible delay, missed gestures, and audio dropouts. A missing update is a mapping problem, not a timing sample. No flashing or card writes are necessary for this comparison once the matched builds are already installed.
