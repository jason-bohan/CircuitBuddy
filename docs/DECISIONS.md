# Decisions waiting on the owner

Claude Code, 12 December 2026. Every open choice from today's work, in one place, each with a recommendation. Answer in a word each ("1 yes, 2 b, …") and the agents take it from there. Decisions that need bench numbers first are at the end.

## Answer now: a minute each

| # | Decision | Options | Recommendation | Unblocks |
| --- | --- | --- | --- | --- |
| 1 | **Loop-mode Save.** It writes only the loop region today (the manual says so). The musician story says find the attack, set a loop, save the sound. | a. Keep: Loop saves the loop only. b. Save the trim with the attack, and store the loop points (a WAV `smpl` chunk or the project) | **b**: it matches the story, and the loop is still there when you want it | Product 1's last design gap; BENCH_M1 C4 |
| 2 | **Send the Arrhythmia proposal** ([draft](ARRHYTHMIA_PCM_EXTENSION.md)) to the maintainer as a GitHub issue? | yes / not yet | **Yes, after reading it**: without the extension the 16-sound kit can't run on the Rhythm, and the alternative is a whole new firmware | The kit on hardware; the firmware decision |
| 3 | **Phone's Song view:** show only, or may it select tracks on the FM-1? | a. Show only. b. Select tracks | **a for now**: commands need an owner rule and measured latency (LAPTOP_FREE B8) | iPhone app scope |
| 4 | **Phone's 512-note phrase memory fills up:** keep the most recent bars, or fuller chords? | a. Recent bars. b. Chords | **a**: you look at the phone to see where you are now | Phone Phrase view |
| 5 | **Kit view on the phone:** landscape only, or portrait too? | a. Landscape. b. Both | **a**: one layout to perfect first | iPhone app |
| 6 | **FM-1 screen's physical size** (mm, or the panel's diagonal) | a measurement | — | Legibility figures in the reviews; documentation item 5 |

## Answer when convenient

| # | Decision | Options | Recommendation |
| --- | --- | --- | --- |
| 7 | **FM-1 sampler buffer** (128 KB: the playable keyboard sample, 16 slices, Use take) | a. Keep. b. Cap at 64 KB (still one full take; sampler files ≤ ~1.5 s). c. Move keyboard-sampler playback to the Rhythm | **a until the RAM has a use**, then b |
| 8 | **What to spend freed FM-1 RAM on** (44 KB of pool free now) | more WTS voices / longer recording / kit state for Product 3 | **Longer recording**: it's the limit you'll feel first (a take is 1.49 s) |
| 9 | **Remembered USB host mode** at power-up, or the ENV gesture each time | remembered / gesture | Decide after bench B11 |
| 10 | **Where the eight phrases live**: on the Rhythm card only, or also in FM-1 flash | card only / both | **Both**: the Rhythm module cannot receive MIDI or touch the card, so the eight engine phrases must move into FM-1 firmware (Product 6); the card keeps the authoritative project record |

## After the bench session ([BENCH_SESSION.md](BENCH_SESSION.md))

| # | Decision | Needs |
| --- | --- | --- |
| 11 | Default route for fattening FM-1 synths: live through Grid FX, or printed to a Rhythm track | Bench 1.5 A/B |
| 12 | New Rhythm firmware, or a module on Arrhythmia (+ extension) | Phase 3 DSP numbers; answer to #2 |
| 13 | Kit mix headroom (½ gain or a soft clip) and a fade when a voice is stolen | Listening in phase 3 |
| 14 | Track map at cold start: read the 169 KB project image, or learn rows as they're tapped | B3, B5 |
| 15 | Raise the FM-1 to 396 MHz | Only if measured load needs it (heat, battery) |

## Repository housekeeping (not musical)

- The repo has been committed since (593 commits by 14 December 2026). (`.gitignore` excludes the 357 MB `build/` folder, so commits stay small.)
- OpenCode's config sets a 6,000-token default model and holds a Moonshot API key in plain text. Change the default model, and move the key to an environment variable.
- Antigravity's quota resets on 16 December.
