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
