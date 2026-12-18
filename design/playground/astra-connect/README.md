# Direct USB connection rehearsal

**Firmware Bench · host fixture verified · December 18, 2026.** Both working-screen captures come from one Direct USB walkthrough. The Linux FM-1 host executed the firmware against scripted Rhythm replies. Cable detection, dock power and analog audio remain unverified.

## Hold ENV and look for the Rhythm

At step 1, holding ENV for 1.3 seconds puts the FM-1 in USB host mode. The LCD shows the host-mode message over WTS. Both link fields read **Disconnected** and the trace has zero events.

![Firmware Bench at step 1. The FM-1 shows USB host mode and the Bench reports Looking for Rhythm.](looking-for-rhythm.png)

## Reconnect and read the new sample

The fixture first reads `04_Backbeat.ncs` and `37_Backbeat Kick.wav`, then unplugs during a different read. At step 9, the host rejects the interrupted transfer’s late packets and reads `09_Second.ncs` and `52_New.wav`. Both links show **Connected**. The FM-1 reports slot **52** and peak **16383**. The .ncs names identify project files within the fixture pack.

![Firmware Bench at step 9. The FM-1 LCD shows 52_New, the trace lists USB host requests, and both devices show slot 52.](reconnected.png)

**Reproduce the frames.** Start the [local Firmware Bench](../../../docs/EMULATION_DASHBOARD.md#run-on-linux) with a built host. Open **Connection Rehearsal**, select **Direct USB** and **Fixture**, and press **Reset**. Collapse **Walkthrough steps**. Press **Next step** once for the first capture and eight more times for the second. Capture the `#rehearsal-panel` element in a 1240 × 1040 browser viewport at 100% zoom.

**Capture source.** Edge rendered the [Bench UI](../../../tools/emulation_dashboard/index.html) and the [rehearsal runner](../../../tools/emulation_dashboard/rehearsal.py) served the LCD and outgoing MIDI trace. The x86-64 Linux `circuitbuddy_host` used for both frames had SHA-256 `b95b4de1d6e26700082ff0b307f1f067cd2e00dab7270c03fbc77158be88da7b`.
