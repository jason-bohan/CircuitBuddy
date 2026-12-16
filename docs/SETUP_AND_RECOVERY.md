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
