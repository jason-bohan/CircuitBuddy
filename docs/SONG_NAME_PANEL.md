# FM-1 song naming

![FM-1 keyboard map with G held](song-name-keyboard-panel.png)

Hold HOME and tap SAVE, then release HOME. The editor opens on the [4 × 8 keyboard map](SONG_NAME_KEYBOARD_PANEL.md).
A plain SAVE still performs the current page's usual action. Finish recording
or dismiss other overlays first. The editor refuses entry during any observed
armed, waiting-for-input or active recording (including another track).
If the Rhythm or bridge reports a new recording while naming, the editor
cancels the open edit and leaves the last confirmed RAM-only proposal intact;
it neither changes the recording nor sends a Stop or SAVE. The normal REC/PLAY
controls return after held naming inputs are released. This cannot detect
native recording states the Rhythm has not reported.

A confirmed Buddy Parts, Knobs or take SAVE is allowed to finish before
naming can open. While naming is open (or its controls remain held), a
Rhythm Buddy Grid Save/exit request will not start a separate Parts write
behind the editor. The pending name is unchanged. Finish or cancel naming,
then make a new explicit SAVE request; a refused request is never replayed.
This does not intercept the Rhythm's stock native project SAVE.

| Control | Action |
| --- | --- |
| SELECT | Browse characters, wrapping at either end |
| SEL | Insert the highlighted character at the caret |
| K1 | Move the caret |
| K2 | Switch between ABC, abc, digits and symbols. The open box is a space |
| K3 | Choose Save, Rename, Save As or Duplicate |
| K4 | Turn left for the character strip and right for the keyboard map |
| SEQ | Delete the character before the caret |
| HOME | Cancel and leave the last confirmed draft intact |
| SAVE | Confirm a valid name and return to the underlying page |

Both views share the same name, cursor, bank and action. The map is available even without a Rhythm connected. On a direct FM-1 USB hub, hold **Mixer** and tap **Save** on the updated
Rhythm Buddy Grid. Wait for **CR LIVE** before typing. Release all pads and
tap Rhythm **Save** once to leave typing. Confirm or cancel on the FM-1.
[Keyboard instructions and bench checks](SONG_NAME_KEYBOARD_PANEL.md) cover
the one-way link and recovery.

**Name ready - RAM only** means the FM-1 has a pending name and action.
Reopen the editor to edit that title. Powering off loses it. This step does
not write to the card, rename a stored song or allocate an ID.

The counter measures UTF-8 bytes. The limit is 64. Unsupported characters
display as one question mark per scalar and survive editing. Empty names
and leading or trailing whitespace block confirmation. A copy needs a
different title from the source draft.

## Integration

The panel and the Rhythm keyboard (#1013) must serialize edits through
the same `song_edit` and epoch in `song-name-session.h`. Call `app_redraw()`
after external edits. HOME wins over other panel controls. Bank, selection
and cursor changes precede SEQ, SEL or SAVE, in that priority order.
The app continues polling USB and processing key releases while naming. Local FM-1 touch keys release through the ordinary musical routes on entry; new presses stay silent while naming and are quarantined through physical release after Confirm or HOME. A fresh touch then plays normally. Rhythm pads belong to the typing session only after the separate Buddy Grid gesture.

The session consumes each confirmation once into `song_draft`. Save and
Rename retain the ID. Save As and Duplicate request a new ID. The storage
owner (#1014) must bind the draft to a verified song, check the full name
index again and verify the write before reporting a saved song.

On an observed computer USB session replacement, bridge project change or
explicit reload, direct Rhythm link loss, changed pack, queued project or
new applied-project edge (including an observed same-slot load), retire the
naming epoch and its held-pad receipt once. Clear the old unbound RAM-only
proposal and consume held panel controls through release; reopen to enter a
name in the new context. No saved title is modified. Repeated unchanged
bridge status and unchanged applied beacons do not cancel typing; HOME
cancellation without a context boundary still preserves the last confirmed
draft. This is deliberately not proof of a project change the device did
not report or of full physical pad ownership.

## Owner bench

1. Set a distinctive scan value, open the editor and turn K2. Hold HOME
   to cancel. Verify the original scan and song remain unchanged.
2. Enter a name, confirm and reopen. Select Duplicate. Verify the unchanged
   title blocks SAVE. Change a character and confirm the RAM-only notice.
3. Move through a full name with K1 and check both scroll markers. Verify
   that SEQ deletes one character and the next plain SAVE after exiting
   still belongs to the underlying page.
4. While stopped, hold an FM-1 synth key and open naming. Its gate releases.
   Hold a different FM-1 key, confirm or cancel while both are still down,
   and verify neither generates a new attack until released and pressed
   again. This does not verify the separate Rhythm pad-input mode.
5. On a paired, stopped setup, open naming after a known project is loaded.
   Keep the editor open while reselecting that project or switching to a
   different project; on a received load edge the editor must close and the
   old RAM-only draft must not carry into the new name. Unplug the Rhythm
   while editing and verify the same retirement, with no project save.

6. Arm a Buddy synth take, including REC + PLAY input-trigger mode, and
   try HOME + SAVE. Verify **Finish recording to name**, the take stays
   armed, and plain REC can finish it. Start a name edit while idle and
   arm from the Rhythm; verify the editor closes, the last confirmed RAM
   title survives, and recording continues normally. Repeat with a drum
   or WTS recording whose state is reported to the FM-1.

7. On a disposable backed-up pack, open naming and enter an unconfirmed
   title. Press the Rhythm Buddy Grid Save/exit button. Verify the name
   remains editable, no CB Parts write is started, and HOME does not
   replay it. Make a fresh explicit SAVE after exiting naming. While the
   confirmed Parts/Knobs/take SAVE is in flight, HOME + SAVE must refuse
   naming until the original transaction finishes.
