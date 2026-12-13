# Phone display response: controls first, rendering second

The OP-Z is a useful reference for a screen that responds to physical controls, not evidence for how its app draws. The [official app guide](https://teenage.engineering/guides/op-z/app) describes the paired controls, and [published OP-Z USB measurements](https://github.com/kmorrill/op-z-sysex/blob/main/docs/native-state-sync-analysis.md#latency) time small MIDI state updates separately from larger project transfers. Those numbers do not measure a touchscreen or Bluetooth.

## What we can reproduce now

Run the following after generating the host simulator headers with the Linux setup in the README:

```sh
python -B -m unittest discover -s tests -p 'test_display_feedback.py'
```

The regression drives the existing firmware sender and iPhone decoder with fixed packet budgets. It simulates **the state after a control changes**; it does not press an actual knob or draw an iPhone frame.

| Case | Baseline observed on `83a813c` |
| --- | --- |
| Trim knob, idle / new waveform pending | 1 / 7 send opportunities at the selected budget; the intermediate blocked value never replayed |
| Scan turn during a dense roll refresh | 4 send opportunities before the latest value arrived; the finished roll still had all 21 notes |
| Page change during waveform transfer | New page seen on the next opportunity; the incomplete old transfer didn't block the page |
| Kit pad held then released | Both visible states delivered with capacity available; this does not cover a whole tap during a blocked interval |

The counts are **send opportunities, not milliseconds**. Assertions check correct latest values and eventual delivery with the chosen budgets; they do not require the current ordering.

## Next slices

1. **Deliver control feedback before bulk data.** Keep page and revision ordering. After that, give visible knob values, page state and pad feedback a bounded wait; then let waveform and note chunks make bounded progress. Keep only the latest value while a knob sweeps, but test a quick press/release separately so a whole tap cannot vanish behind a snapshot. Don't smooth away real button changes or invent missing mappings. Start by moving the Trim and Scan paths through the existing replay and compare measured burst counts. Coordinate with the existing sender and decoder owners.
2. **Measure and reduce the iPhone's draw work.** Record receipt, main-thread decode, and first draw of the new value as separate times. Compare a Scan turn, page change, pad tap, and play/stop, both idle and mid-transfer. Keep the existing graphics. Cache stable waveform or kit artwork by revision and redraw only the moving marker, highlight, or affected text where profiling shows that helps. Consider interpolating only the playhead, and freeze it on Stop or lost sync. Confirm the cache invalidates on track, zoom or page changes.
3. **Owner bench after the software checks.** Film a control, the FM-1 and the phone in the same frame, or use the app's timestamps alongside the video. Compare USB and Bluetooth **where the same phone supports the connection**, and note the build, phone and link. Repeat each gesture idle and with a waveform or dense roll loading. Record median/worst visible delay, missed gestures, and audio dropouts. A missing update is a mapping problem, not a timing sample. No flashing or card writes are necessary for this comparison once the matched builds are already installed.
