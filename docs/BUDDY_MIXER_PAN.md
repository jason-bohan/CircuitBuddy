# Pan an assigned WTS track from the Rhythm

This is the physical **Buddy Mixer** on an FM-1 paired with a Circuit Rhythm
running the matching Buddy Grid module and laptop bridge. It is not the
browser mixer's Shift gesture, stock Rhythm Mixer or master Grid FX.

1. In a disposable song, assign WTS to slots **3** and **4**. Give them
   different notes. Listen from the Rhythm stereo output with the FM-1 stereo
   return connected; use headphones or two speakers.
2. Tap **Mixer** on the Rhythm (or tap **GLO** on the FM-1). Wait for **Buddy
   Mixer** on the FM-1. A plain turn of Macro 3 still changes slot 3 level.
3. Hold **Mixer** and turn **Macro 3** left or right, then release Mixer. The
   WTS strip shows **L**, **C** (center), or **R**; the overlay stays open.
   Only that lane's balance changes. Its level, the other lane, the selected
   editor, transport and held notes stay unchanged.
4. Use a plain turn again to change level, or a plain Mixer tap to close.
   A hold-and-turn while closed does nothing; open the mixer first.

Only **assigned WTS on slots 3–8** has a pan readout. This balances the lane's
stereo signal **after** its own chorus; it does not turn off or rebalance the
shared FM-1 output chorus. WTS in slot 2, other engines, stock Rhythm drums
and Rhythm Formant are not panned by this gesture. There are no new sends,
mutes or Rhythm stock writes. **K2** still trims the complete FM-1 return.
Pan is a session control: it survives closing/reopening, resets on a project
change or lane reassignment, and is not part of the SD archive.

The current Arrhythmia host withholds **Shift** from its modules. This uses
**hold Mixer + turn** instead and does not change the host. **Mixer + Note**
and **Mixer + number** keep their existing jobs. A held number while browsing
engines and the custom kit layout retain their own knob behavior.

## Verification

- The compiled Rhythm module emulator verifies signed left/right turns, no
  extra Mixer toggle on release, and the old level and shortcut gestures.
  [Module test](../tests/rhythm/test_rhythm_grid_native.py)
- The actual bridge, with simulated MIDI ports, accepts those packets only
  while Buddy Mixer is open and the addressed WTS lane is assigned. It does not
  send a stock Rhythm CC or fall through to a level or editor action.
  [Bridge test](../tests/rhythm/rhythm-mixer-native.mjs)
- Native FM-1 WAV tests verify dry center and stereo endpoints, one lane's
  chorus and pan, and an unaffected second lane. They exercise the mixer
  state with the same routed messages. [Native test](../tests/firmware/test_master_mixer.py)
- **Owner bench:** try steps 1–4 with matching builds. Confirm both sides of
  the stereo return are audible before testing, then pan the two WTS lanes
  in opposite directions and check that unshifted levels, Mixer+Note and
  Mixer+number still work. Physical audio and controls are not software proof.
