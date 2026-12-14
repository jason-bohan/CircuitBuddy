# Organ on the browser and iPhone second screens

The FM-1 Organ page sends the selected registration and Rotor value, using the same five drawbars as the FM-1 panel. The browser and iPhone views use the mint 8′ fundamental, show the registration name and Rotor rate, and label the local engine or selected track. The rate is the knob target, not a measured rotor animation or an audio level.

## Wire behavior

For engine kind 7, the existing ENGINE record appends registration (0–3) and Rotor (0–127) at zero-based payload bytes 15 and 16. Other engines still send 15 bytes; older readers can ignore the tail. The UI uses this artwork only on page 16 with valid Organ data. It falls back to the phrase view before that data arrives or with an older sender. A fresh page/track clears the old registration in the viewer, and the roll page keeps drawing the phrase.

## Verification

- The firmware sender and iPhone decoder replay local and assigned Organ settings on simulated USB and BLE, including a lane change where PAGE arrives before ENGINE.
- The browser replay and native drawing harness verify legacy fallback. The native drawing harness checks the position of all five drawbars for each registration and both ends of the Rotor rate.
- Owner bench: on matched builds, open Organ locally then select an assigned Organ lane. Turn K1 Stops and K2 Rotor while a phrase plays. Compare both displays and confirm a switch between lanes never shows the old registration. Check an older sender continues to show the phrase fallback. No flashing or card writes were performed for this implementation.
