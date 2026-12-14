# Docs sweep, 14 December 2026 (OpenCode)

Report only: no prose below has been rewritten. Each row is a statement that reads as older than a ROADMAP row
marked ✅. The owner or the agent that owns the text decides the wording.

Checked with `python tools/check_docs_links.py` (new): every relative link and `#` anchor in `docs/*.md`,
`README.md` and `ROADMAP.md`, with GitHub heading ids, case-sensitive paths and a check that the target is
actually committed. After the one fix below, `docs/*.md` has **0 broken links**. The three remaining problems
are in `ROADMAP.md`, which this sweep may not edit; they are listed after the table.

## Statements overtaken by done ROADMAP rows

| File | Line | What it says | What ROADMAP says now |
| --- | --- | --- | --- |
| `docs/DECISIONS.md` | 37 | "The repo has **no commits yet**. A first commit, even a local one, protects today's work." | Long since committed: `90d5443` and hundreds of earlier commits; rows cite merged PRs (#85, #248) and tagged commits. |
| `docs/DECISIONS.md` | 23 | Decision 10 recommends **"Card only"** for where the eight engine phrases live. | Product 6 row (2026-12-12): the module "cannot receive MIDI or touch the card", so "the eight engine phrases must move into FM-1 firmware". |
| `docs/ENGINE_TRACKS.md` | 9 | Tracks 3–8: "Each slot can hold a kit, WTS, Resample or Bass." | Chord (2026-12-12), FM (2026-12-13), Organ (2026-12-12) and Formant (2026-12-13) are assignable engines too; the picker has seven local rows. |
| `docs/ENGINE_TRACKS.md` | 13 | "The Rhythm's panel Save continues to handle the native project separately. The single authoritative project file is separate roadmap work." | Rows 42–45: one Rhythm Save writes the Buddy kit and engine archive and a fresh session reloads it; only native Rhythm project edits still need native Save twice. |
| `docs/PARAMETER_LOCKS.md` | 3 | "This is the planned behavior, not a list of shipped mappings." | Row 177 ships the first slice (base Start, per-hit Start and cutoff locks); row 182 adds knob 7. The document now contains shipped mappings. |
| `docs/PARAMETER_LOCKS.md` | 60 | "`editKitSound("cutoff", delta)` does the same for low-pass cutoff (browser panel; **no physical knob yet**)." | Row 182: with the Mixer closed, Rhythm knob 7 (`AF 86`) edits the kit sound's cutoff; the same file's line 66 already says so. |
| `docs/RHYTHM_KNOB_AUDIT.md` | 22–26 | "## First fix to test" presents Start → assigned WTS Scan as untested, with the bridge edit still to be coordinated. | Row 92 ✅: "Rhythm Start updates the assigned WTS lane", proven by `tests/wts-start.mjs`. |
| `docs/SECOND_SCREEN.md` | 9, 14 | "## The four views" and the Phrase row "Phrase grid, Bass, WTS". | Rows 164, 229, 232 and 74 add Bass, WTS, FM, Chord and Organ pages. The same file already says "six landscape views" at line 57. |
| `docs/USER_MANUAL.md` | 159 | "**The planned CircuitBuddy Save screen** shows the song name, Rhythm pack and project slot…" | Rows 42, 43 and 101: the one-press Save exists and saves the kit, drum sequence, Organ notes, gates and Rotor together; line 323 of the same manual already describes it. |
| `docs/USER_MANUAL.md` | 179 | Storing CircuitBuddy project data on the card "is still under investigation"; keep both halves "until a released version explicitly supports a complete one-card save". | Rows 42–45 and 101: the Buddy Grid Save plus bridge archive is built and reloads in a fresh simulator session; only the physical restart is bench. |
| `docs/USER_MANUAL.md` | 187 | "**Planned device workflow.**" for fetching a take and editing it. | "Where the code actually is": the drum sample editor and destination save are real in the built `circuitbuddy.fwsc`; M1 is "code path complete, never run on hardware". |
| `docs/USER_MANUAL.md` | 221 | "Both the custom grid and automatic recognition are planned." | Rows 180, 42 and 260: the custom Buddy Grid is built (`rhythm-companion/02cbgrid.mod`) and has run on devkit 7228; automatic recognition is still open. |
| `docs/USER_MANUAL.md` | 391 | "On the current **eight-sound prototype**, press **Sample**, then **1** on the Rhythm." | Rows 177 and 182 call the current kit the **16-sound** kit; line 389 of the same manual says Track 1 holds 16 assignable sounds. |
| `docs/WORK_SPLIT.md` | 7 | "The Chord engine … and later engines are **not in any of them yet**; the next device build should be measured and added here." | Row 231 and this file's own later section "2026-12-12 device measurement with Chord and Organ" record a build that includes both. |
| `docs/ONE_INSTRUMENT_DESIGN.md` | 19 | "prototype the local Visualizer in the panel simulator **once the FM-1 UI files are available**". | Row 178: `firmware/visualizer-panel.h` ships; the user manual's Visualizer section documents hold-LFO and the return to the page underneath. |
| `docs/ONE_INSTRUMENT_DESIGN.md` | 40 | "**Queue sections next** once both devices can agree on a launch." | Rows 46, 180, 183 and 184: the next-bar Verse/Fill cue is implemented in the bridge and the Rhythm module, with the amber CUE / mint LIVE band. |
| `README.md` | 49 | "In the current hardware prototype, **1** in Rhythm Sample view opens the **eight-sound kit**…" | Rows 177 and 182: the kit is the 16-sound kit. Listed here for its owner; this sweep changes no README text. |

## Fixed in this sweep

- `docs/WORK_SPLIT.md` line 104 linked `../build/organ-bench/build/circuitbuddy.elf` and `../build/organ-bench/device.log`.
  Both exist on this machine but `/build/` is git-ignored, so the links are dead on GitHub. They are now plain
  code paths with a note that they are local build outputs.

## Broken links this sweep may not edit

| File | Line | Link | Why it fails / what it should point at |
| --- | --- | --- | --- |
| `ROADMAP.md` | 112 | `docs/SYNTH_PADS.md#bench--owner` | No such heading. `docs/SYNTH_PADS.md` has `## Owner bench`, so the anchor is `#owner-bench` (the same file works at that anchor on line 106). |
| `ROADMAP.md` | 121 | `build/organ-bench/build/circuitbuddy.fwsc` | `/build/` is git-ignored; the file is not in the repository, so the link is dead on GitHub. |
| `ROADMAP.md` | 122 | `build/iphone/CircuitBuddyDisplay-Xcode-3b31c380975f.zip` | Same: a build output under the ignored `/build/`, not committed. |

`README.md`'s link to `platform/fm1-base/LICENSING.md` resolves inside the `fm1-base` submodule and is not broken.
