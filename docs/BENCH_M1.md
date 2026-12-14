# Bench check · Milestone 1, a playable sample editor

These are the physical checks that close Milestone 1 in [ROADMAP.md](../ROADMAP.md). The native and bridge tests already cover the logic. What is left needs ears, the FM-1 panel and a real SD card. Allow about 40 minutes. Write the result on each line (✅ / ❌ + a note) and paste the sheet back for the next agent.

**Before you start**

- [ ] Use a **spare Rhythm project** and a copy of the pack. Saving writes new WAVs to empty SD slots and reassigns pads.
- [ ] Back up the Rhythm card (copy the whole card to the laptop).
- [ ] Installing the candidate reboots the FM-1 and clears its working take. Save any take you want to keep first.
- [ ] Install `firmware/build/circuitbuddy.fwsc`, then open the [bridge](http://127.0.0.1:8716/rhythm-samples.html) in Edge or Chrome. Click **Connect FM-1 bridge** and leave the page open while it follows the project.
- [ ] Wiring: both boxes on laptop USB data ports. FM-1 out → Rhythm Sample In. Listen on the Rhythm headphones.

Write down the bridge's build/commit line and the FM-1 version: ______________________

## A. The screen identifies what you are editing

| # | Do | Expect | Result |
| --- | --- | --- | --- |
| A1 | Rhythm **Sample** → kit → tap the kick row (outside the finger corner). | FM-1 shows `SAMPLE / TRIM`, the kick's filename and its waveform. `Loading key audition...` clears within a few seconds. | |
| A2 | Tap a row whose file has a long name (over ~20 characters). | Name readable on one line. Note what is cut off. | |
| A3 | Tap a long WAV (several seconds). | Waveform and duration in ms appear. A lower-rate audition copy is expected. | |

## B. Audition stays live under a held key

| # | Do | Expect | Result |
| --- | --- | --- | --- |
| B1 | Short kick. Hold an FM-1 key and turn **K1** a few clicks right. | The attack is audibly softer or later **while the key is still held**, with no retrigger click. The white cursor follows playback. | |
| B2 | Hold **PLAY** and turn K1 slowly. | Fine movement: the `ms` value changes in small steps. Note whether you can hear the steps. | |
| B3 | Press **SEL** for Loop. Hold a key on the long WAV and move K1/K2 (violet flags). | After In, the sound sustains between the flags without retriggering. The loop seam: click / slight click / smooth? | |
| B4 | Set Loop in = In and Loop out = Out. | Both bracket and flag stay visible at each end. | |
| B5 | Release the key. | Sound stops; nothing hangs. | |

## C. Save names the destination before writing

| # | Do | Expect | Result |
| --- | --- | --- | --- |
| C1 | Trim the kick, press **SAVE**. | Screen shows `Save trim to` / `Pad N`. Nothing is written yet. | |
| C2 | Turn **SELECT** to a **different** pad, press **SEL**. | `Writing crop to SD` then `Verifying WAV...`, then a status line. The bridge page shows the written filename. | |
| C3 | Play that pad on the Rhythm. | You hear the trimmed kick. The source pad is unchanged. | |
| C3a | Use a source with two distinct hits. Preview only hit two, save to a spare pad, then compare the new WAV with that region of the original. | Only hit two plays. The saved crop retains the source samples at the writer’s supported rate. | |
| C4 | Repeat in **Loop** mode on the long WAV. | The saved pad contains **only the loop region**, as the manual says. Note whether that is what you wanted (see the open decision in [design/review](../design/review/README.md)). | |
| C5 | SAVE, then **SEQ**. | Cancelled; nothing written. | |

## D. Recall after a restart

| # | Do | Expect | Result |
| --- | --- | --- | --- |
| D1 | Save the Rhythm project. Power-cycle both boxes. Reconnect the bridge. | The project opens. | |
| D2 | Play the pad from C2. | The same trimmed sound. | |
| D3 | On the laptop, compare the new WAV on the card with what the bridge reported (size, name). Check that the source WAV is still there, unchanged. | Bytes match; source untouched. | |

## E. Failure cases

| # | Do | Expect | Result |
| --- | --- | --- | --- |
| E1 | Use a card or pack with **no empty sample slot**, then try C2. | A clear error on the FM-1. No pad changes, no partial file. | |
| E2 | Start C2, then **pull the Rhythm's USB cable** during `Writing crop to SD`. Repeat with the FM-1's cable. | After reconnecting, the pad still has its old sound **or** the new verified one, never a broken file. Note what the screen said. | |
| E3 | Pull the cable while a key is held in B1. | Audio stops cleanly; the editor recovers after reconnect. | |
| E4 | Trim or loop a region longer than 30 s, then SAVE. | Refused with a reason on the FM-1; nothing written; the source untouched. (The Rhythm writer's limit; suggested in OpenCode's review.) | |

## Hand back

For a same-pack project change, open a drum waveform in project A, switch to project B in the same pack, and try saving the old edit. Record the message. Both projects should retain their pad assignments. Tap another drum and return to fetch a fresh waveform. If a switch occurs after a write has started, check the verified file and the pad assignment separately.

Paste this sheet (with results) into the chat or commit it as `docs/bench/M1-<date>.md` (create the `docs/bench/` folder first). Any ❌ becomes a roadmap item. When all of A–E pass, Milestone 1 is done.
