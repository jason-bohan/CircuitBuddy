# Bench: reconnect the Rhythm without a stuck note or stale waveform

**Owner only · about 10 minutes · no writes or firmware installation.** This checks the USB laptop bridge with the two devices already running compatible builds. It does not qualify laptop-free operation or power-loss recovery.

## Before you start

- Use a backed-up disposable copy of Buddy Backbeat with one sustained synth (for example Organ) and two drum samples with visibly different waveforms. Keep transport stopped except when a check needs it. Leave recording disarmed. Do not press **Save**, pull the card, or unplug anything during a write.
- Use the bridge from `715b1d3` or later. For the shared-keyboard steps, use the firmware and Rhythm module pair in [PR #6](https://github.com/jason-bohan/CircuitBuddy/pull/6) or a newer matched pair. If the units are not already on a compatible pair, mark the bench **not run** rather than installing as part of this check. Record the actual versions using [Setup and recovery](SETUP_AND_RECOVERY.md).
- Connect both USB data cables to the laptop. Keep the FM-1 connected throughout, with its audio audible. Open the [sample bridge](http://127.0.0.1:8716/rhythm-samples.html), click **Connect FM-1 bridge**, and follow the disposable project.

## Checks

| Check | What to do | Pass condition |
| --- | --- | --- |
| Held note | In Rhythm **Sample**, choose the sustained synth. Hold a lit white pad and unplug **only** the Rhythm USB cable while keeping the pad held. Let go before reconnecting. | The FM-1 stops sustaining after its normal release tail. It does not wait for the missing pad release. |
| Restore once | Reconnect the Rhythm to the same USB port. Wait for the project to be followed, reselect the synth if needed, and tap one white pad once. Then press Rhythm **Up** and tap it again. | One onset and one release per tap, with no replay of the old held note. The second tap is one octave higher, unless the split was already at its upper limit. |
| Read interrupted | In the drum editor, start a read of the longer sample. Disconnect only the Rhythm while the bridge says it is reading sample audio. Reconnect and tap the different drum to request a fresh read. | The interrupted read may time out; it does not finish by painting the old sample after reconnect. The fresh request shows the second filename and waveform. If the first read completed before unplugging, repeat or mark this row **not exercised**. |

Write down the bridge commit, FM-1 build, Rhythm version/module, browser version, and which row passed or failed. For a failure, include the last bridge message and any wrong filename, extra note, or delayed release you heard. Stop on an unexpected write indication.

## What has already passed in software

On merged `715b1d3`, [bridge-reconnect.mjs](../tests/engines/bridge-reconnect.mjs) passed alongside the shared synth pads, browser pages and crop queue tests in the full Linux suite (21 JavaScript suites, 96 Python tests, and C/native simulator checks). Leak detection was disabled for this sandbox; address and undefined-behavior checks stayed enabled. The harness removes just the Rhythm output while leaving the input visible, and delays an old WAV response. A real USB unplug may remove both ports together, so the physical test does not replace that regression.
