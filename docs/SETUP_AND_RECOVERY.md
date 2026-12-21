# Install, back up, roll back

Part of Product 7 ("ship a setup someone else can repeat"). Read this before **every** install on either box. Commands run from the repository root in PowerShell, with `mido` and `python-rtmidi` installed (`pip install mido python-rtmidi`).

## Before every install: four records

1. **Versions.** Run `python platform/fm1-base/tools/fm1_install.py --info` and note the FM-1 identity it prints. On the Rhythm, note the firmware version from Novation Components. If Arrhythmia is installed, also note its release and devkit build.
2. **Rhythm card.** Power off the Rhythm, take out the microSD card, and copy the **whole card** to a dated folder on the laptop (`Backups\Rhythm-2026-12-12\`). Every pack, project and sample lives there. Saving a crop or a project writes to this card.
3. **FM-1 take.** Installing reboots the FM-1 and **clears its working take**. Save any take you want to keep to the Rhythm card first (Resample → SAVE).
4. **Known-good package.** Copy the currently installed `circuitbuddy.fwsc` to `Backups\FM-1\circuitbuddy-<date>-<sha8>.fwsc` before building a new one, so you can go back. Get the SHA-256 with `Get-FileHash firmware\build\circuitbuddy.fwsc`.

## Install CircuitBuddy on the FM-1

```powershell
python platform/fm1-base/tools/fm1_install.py firmware/build/circuitbuddy.fwsc
```

The installer asks the running firmware to start the update loader. It writes only the 4 KiB sectors that changed, restarts the FM-1 and checks the identity afterwards. An install that is cut off resumes: run the same command again.

## Roll back the FM-1

| Situation | Do |
| --- | --- |
| New build misbehaves but starts | Install the known-good package from step 4 with the same command. |
| FM-1 does not start | It enters **m-bootloader's MIDI mode** by itself (or open its recovery menu). Run the same install command with the known-good package. That mode writes the program but not the resource region; the installer sends that to the running firmware afterwards. |
| Back to the factory firmware | Install M-VAVE's own FM-1 package the same way (identity `FM-1_0xx`). |

**Gap:** CircuitBuddy is not built with `backup = true` in `firmware/fm1.toml`, so `fm1_backup.py` cannot save the FM-1's own settings yet. That only matters once the FM-1 stores something worth keeping; today the song lives on the Rhythm card and in the bridge. Turning it on means listing the saved objects in `app.h` (`APP_BACKUP_OBJS`, `APP_BACKUP_MAGIC`).

## Rhythm: stock, Arrhythmia, and back

- **Stock is the safe state.** CircuitBuddy's sample editor and kit follow run on Novation firmware 2.0.1 with the laptop bridge.
- **Arrhythmia** is a patch applied on your laptop to your own copy of Novation's 2.0.1 (build 5706) firmware, for a unit with bootloader 4799. It never ships Novation code. Back up the card first. See [RHYTHM_FIRMWARE_DECISION.md](RHYTHM_FIRMWARE_DECISION.md).
- **Back to stock:** reinstall Novation's official firmware with Novation Components, then copy the card backup back if anything on it changed.
- **Module only:** to disable Buddy Grid without changing firmware, first identify
  its actual file and back it up. In the [full module bundle](ARRHYTHMIA_MODULE_BUNDLE.md)
  it is `modules/06cbgrid.mod` (module pad 6); older single-module cards may use
  `cbuddy.mod` or `02cbgrid.mod`. Removing that Buddy Grid file disables the grid;
  don't remove or replace `02rain.mod` (Rain on module pad 2).

## Arrhythmia 0.3.3 files on the card

- **Install engine files from the current release, not the `v0.3.3` git tag.** The tag still holds Rings 1.2.1. The release replaced it with 1.2.2 on 11 December 2026, and CircuitBuddy pins 1.2.2 (`tools/rehearse_rings.py` refuses 1.2.1). A unit still running 1.2.1 shows its track-8 engine as unknown in the bridge.
- **FM shaped sounds live inside the native project.** Arrhythmia keeps up to seven edited FM sounds per project in the patch slots of tracks 1–7 of the project block ([FM shaped sounds](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/engines-dev.md#fm-shaped-sounds)). CircuitBuddy writes no native project files today. Any future tool that writes `.ncs` projects must keep those bytes.
- **Back up the whole unit before engine or firmware changes** with Arrhythmia's read-only `tools/norbackup.py` ([backup and recovery](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/dev/backup-and-recovery.md)).

## Pack vs. Project vs. Buddy Archive

Every sound and song state lives in one of four places. Knowing which layer an action touches prevents accidental overwrites and lost takes.

| Layer | Where it lives | What it holds | Writes native project settings (`.ncs`)? |
| --- | --- | --- | --- |
| **Rhythm Pack** | MicroSD card (`06_PACK`, or a spare test pack) | Up to 64 native projects, the pack's WAV sample pool, and any pack-level Arrhythmia engine choice (e.g. `303.dse` or Rings). | No. Browsing packs or slots does not load or overwrite a pack until confirmed. |
| **Native Rhythm Project** | `.ncs` inside a pack on the microSD card (e.g. Buddy Backbeat in `06_PACK` project 3; Buddy Grid in project 6) | The 8 native sample-track slot assignments, start/length trims, native track FX/macros, and native 8-track patterns (including Track 7's 1-bar WTS reference pitch and Track 8's native pattern). | **Yes**, when saved from the ordinary Rhythm panel (**Save** twice). |
| **Buddy Archive (`cbSQ`)** | A 1-frame silent WAV in a free Rhythm pack sample slot, with a `cbSQ` RIFF JSON chunk | Full multi-bar Buddy phrases, FM-1 engine slots, kit mappings, and rack/take metadata. | **No.** Uses one free sample slot in the active pack; native `.ncs` project settings are untouched. |
| **Browser draft** | Computer `localStorage` (`CircuitBuddy.Slots.<pack>.<project>`, `.Jacquard.*`, `.drumLayout`) | Working multi-bar draft and simulator kit edits while the PC bridge is connected. | **No.** Computer-local only until exported to a Buddy archive and/or saved on the Rhythm. |

### Supported save routes

1. **Native Rhythm project save (Rhythm hardware):** Leave Buddy Grid (press **Save** after pending edits finish, or hold **Shift + Sample Rec**—note that leaving Buddy Grid alone is *not* Save and does not stop transport). On the ordinary Rhythm panel, press **Save** once to arm and **Save** again to confirm the current slot. Wait for saving to finish before powering off.
2. **Sample / Take WAV save to a pack slot:**
   - **FM-1 Resample:** Press **SAVE** on the Resample screen to write a 48 kHz mono WAV take to a Rhythm pack slot via the bridge (verified by re-read).
   - **Bridge print / crop-save:** **Print phrase to Rhythm track** or crop-save writes a verified 48 kHz mono WAV to a pack slot and updates that track's CCs (slot, start, length) in memory. You must still **save the native Rhythm project** on the Rhythm to persist the track assignment in `.ncs`.
   - **Rhythm Sample Rec (laptop-free):** Select an empty slot in **Sample Rec** (pad **31** off captures the input; pad **31** **RSP** on captures the processed mix) and record directly to the pack, then assign the sample and save the native Rhythm project.
3. **Buddy Archive (`cbSQ` WAV):** In the bridge, stop playback and use **Save full phrase to empty SD sample slot** to write a verified `cbSQ` WAV archive into a free pack slot. Save the native Rhythm project separately so native drum tracks and assignments stay in step. To restore later, follow the same pack and project, stop playback, and use **Load latest SD phrase**.
4. **Browser / Simulator project save:** **Save simulator project** keeps kit and phrase drafts in browser `localStorage` on the laptop; export to a Buddy archive and save the native Rhythm project before disconnecting for standalone use.

*(Note: SD trim writes, bridge-only kit overrides, and `cbSQ` archive saves currently require the PC bridge; direct FM-1 host writes are tracked in [LAPTOP_FREE.md](LAPTOP_FREE.md).)*

## Keeping Rhythm native Track 8 distinct from Buddy tracks

- **Rhythm physical Track 8** is the Rhythm's eighth native hardware sample/synth lane. When an Arrhythmia pack-hosted engine (such as `303.dse` or Rings) is selected for a pack, it is tied to that **pack** and runs directly on **Rhythm physical Track 8** (monophonic, recording into the Rhythm's own Track 8 pattern when you arm native **Rec**).
- **Buddy Tracks (logical Track 1, Track 2, … Track 8)** are CircuitBuddy's logical instrument and phrase slots (for example, Buddy Track 1 for the 16-sound Drum kit lane and Buddy Track 2 for WTS/Bass).
- **Do not conflate them:** Rhythm physical Track 8 is **not** Buddy's logical Track 8. Editing, muting, or reassigning Buddy's logical tracks does not replace a pack-hosted engine on physical Track 8, and a pack-hosted Rhythm engine cannot be selected as a second live Buddy synth slot on the FM-1. On a spare pack, a Buddy drum lane can play overlapping drums while a pack-hosted engine (such as Rings or `303.dse`) continues playing on native Track 8.

## Spare-pack A/B testing

Use a **spare microSD card** (or a dedicated spare test pack on a backed-up card) whenever testing new firmware, Arrhythmia modules, kit mappings, or engine/FX changes—never test unverified writes on your primary show card.

1. **Back up first:** Copy the full primary microSD card to a dated folder (`Backups\Rhythm-YYYY-MM-DD\`) and verify it with `tools/backup_check.py`.
2. **Stage the spare pack ("B"):** On the spare card or spare pack, keep your reference pack/project ("A", such as `06_PACK` project 3 or 6) untouched, and configure the spare pack for the test (for example, a single-project test card for direct FM-1 host waveform reads, or a spare pack with `303.dse` / Rings on physical Track 8 alongside a Buddy drum lane).
3. **Compare and confirm:** Browse without loading first; apply changes only after confirmation. Test cold power-off and reopen on the matching project/archive to confirm that original and neighboring tracks stay intact.
4. **Verify the backup copy:** Run `python tools/backup_check.py` on a laptop copy of the spare card. Remember that native Rhythm sample slots remain **UNVERIFIED** by hash in `backup_check.py` and must be checked by ear on the Rhythm.

## Check a song backup before taking it live

Run this on the dated **copy** on the laptop, never on the card in the Rhythm. It only reads; it does not repair, move or delete anything.

```powershell
python tools/backup_check.py Backups\Rhythm-2026-12-12               # every song on the copy
python tools/backup_check.py Backups\Rhythm-2026-12-12 "Pocket break"  # one project
```

For each project it prints the name, the newest readable revision and the newest **proven complete** revision (the one a load would open, with every take hash-checked), then each take: **OK** (present, hash matches), **CHANGED** (present, content differs) or **MISSING**. Takes are matched by hash inside that song's own folder, so a like-named take in another song never counts. Rhythm sample slots and sample identities are **UNVERIFIED**: they live in the Rhythm pack, and the archive holds no proof of them; check those by ear on the Rhythm. Exit code 0 means every reference is OK, 2 means the archive is complete but native samples are unverified, 1 means something is missing, changed or unreadable. A damaged revision slot returns 1 even if the other revision is intact. If the newest revision fails to open, the report can also name a **Copy-out only revision**: an older revision with the same Rhythm identity, verified takes and valid engine settings. The backup still says **Not ready**; this does not change what the live loader opens.

## Recover a checked song to a separate folder

When the check lists a proven complete or copy-out-only revision, you can copy just that revision to a **new** folder. Try `--dry-run` first: it prints the review and the plan and writes nothing.

```powershell
python tools/backup_recover.py Backups\Rhythm-2026-12-12 "Pocket break" Recovered\Pocket-break --dry-run
python tools/backup_recover.py Backups\Rhythm-2026-12-12 "Pocket break" Recovered\Pocket-break
```

If two sessions both contain **Buddy Backbeat**, use the folder printed beside the song name. The folder is relative to the backup root. For example, these commands select the show copy even when the rehearsal copy has the same title and folder name.

```powershell
python tools/backup_check.py Backups --folder "Show/CircuitBuddy/Buddy-1"
python tools/backup_recover.py Backups --folder "Show/CircuitBuddy/Buddy-1" Recovered/Buddy-Show --dry-run
```

It always prints the same review as `backup_check.py` first. It refuses when the project has no verified revision to copy, when two slots claim the same revision number, when the name matches no project or several, and when the destination already holds files, is inside the backup (or contains it), or its parent folder does not exist. It copies only that revision's `song-N.json` and the takes it uses, checks each by SHA-256 in the backup and again after copying, and confirms the copy loads. It refuses if the selected manifest changes between the review and copying, even if its revision number stays the same. The copy is built in a temporary folder next to the destination and renamed into place only when everything checks out, so a failure leaves no destination. It never writes, moves or deletes anything in the backup.

`recovery-manifest.json` in the new folder lists what was recovered and what was left out: CHANGED and MISSING takes, takes of the newer unfinished revision, and native Rhythm sample references. Those stay **UNVERIFIED** and are never copied or invented; they live in the Rhythm pack. The recovered folder is a safe desktop copy, not proof that the bridge-assisted save on the card is complete; check native samples by ear on the Rhythm.

## Restore a song

1. Copy the dated card backup back onto the microSD card. Back up the current contents first if they matter.
2. On the Rhythm, open the pack and project (Buddy Backbeat is `06_PACK`, project 3; Buddy Grid is project 6).
3. Reconnect the bridge, follow the project, and use **Load latest SD phrase** to bring back the extra tracks.

## Matched versions

Record each working combination here after a bench session, so a second musician installs a set that is known to work together.

| Date | FM-1 package (SHA-256, first 8) | Bridge commit | Rhythm firmware | Arrhythmia / devkit | Checked by |
| --- | --- | --- | --- | --- | --- |
| | | | | | |
