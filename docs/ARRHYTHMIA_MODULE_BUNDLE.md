# CircuitBuddy + Arrhythmia module bundle

This offline ZIP includes all 11 stock modules for **Arrhythmia 0.3.3,
build 7474**, plus Buddy Grid. Rain remains on **pad 2**. Buddy Grid is
**pad 6** (its bytes are unchanged; only the card filename differs).
This does not add a second synth engine or change the CircuitBuddy
track picker.

## Produce the ZIP on a computer

Use a local Arrhythmia Git clone that contains commit
[9f4a5e2](https://github.com/llcoolkm/arrhythmia/tree/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30).
No network is needed once the objects are available. From the
CircuitBuddy checkout, use an output filename that does not yet exist:

~~~sh
python tools/package_arrhythmia_modules.py --arrhythmia /path/to/arrhythmia --output CircuitBuddy-Arrhythmia-Modules.zip
~~~

The tool reads the 11 stock binaries and hashes from the pinned upstream
Git commit and Buddy Grid from this checkout's **committed HEAD**.
Uncommitted firmware changes are not packaged. The archive contents and
metadata are deterministic for those two commits. It includes source
links, MIT and MPL-2.0 notices, and SHA-256 sums. It contains no Novation
firmware, .dse engines, samples, or projects. It writes no device data
and does not install anything.

## Check a card backup offline

Point the checker at the backup directory that contains `modules/` or
`MODULES/`. It reads the copy and compares it with the same pinned binaries
used by the ZIP builder.

~~~sh
python tools/package_arrhythmia_modules.py --arrhythmia /path/to/arrhythmia --check-card /path/to/card-backup
~~~

Each line gives the expected pad, filename and whether its contents match.
For example, a legacy `02cbgrid.mod` is flagged on Rain's pad even if
`06cbgrid.mod` also exists. A matching set with no placement warnings
exits with status 0. Missing or changed files, competing pad numbers,
uncertain short names or more than 32 eligible modules give status 1.
Extra modules on free pads are allowed. The physical picker and host
firmware version still need a bench check.

The four rows underneath show the predicted pad layout, starting at the
top left. A dash means an empty pad. For example, if both
`02cbgrid.mod` and `02rain.mod` are present, Buddy Grid sorts first and
takes pad 2. Rain moves to the first free pad after the numbered modules
are placed. Files beyond the picker's 32-entry limit are listed separately.
If the backup does not preserve an unambiguous short name, the checker
withholds the preview. The ordering follows the pinned
[Arrhythmia picker implementation](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/patches/src/devkit_abi3.c#L2093-L2124).

## Owner bench check

1. Back up the Rhythm card. Extract the ZIP on the computer first and
   inspect the card's existing module names. If there is a legacy
   **02cbgrid.mod**, back it up off the card so it cannot collide with
   **02rain.mod**. If a custom module already uses a bundle slot or
   filename, resolve that conflict before copying; don't overwrite it.
2. Use the [Arrhythmia module guide](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/docs/user/modules.md)
   to add the files under the card's modules folder. No reflash is
   required on the matching Arrhythmia build.
3. Open the picker with **Shift + Sample Rec**. Check Rain on pad 2,
   Buddy Grid on pad 6, and the other stock modules on their original
   pads. Check one module at a time. Physical verification is still
   the owner's bench step.
