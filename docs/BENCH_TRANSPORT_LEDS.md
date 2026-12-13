# Play lights on FM-1 and Rhythm

**Target:** With the two instruments paired through CircuitBuddy, Play on either
device starts or stops the shared transport. Both Play buttons show steady light
while playing and are completely dark when stopped, even if MIDI Clock is still
present. Recording can have its own indication, but arming must not blink Play.
This is an acceptance target, not a description of a shipped fix.

## What we verified

- CircuitBuddy `5b68905`: the native FM-1 simulator reported empty button and key
  LED masks at startup, while a key was held, and after switching to FX. The
  app never calls the SDK's panel-light functions. A page change or an LCD
  backlight adjustment cannot correct these LED masks.
- The Rhythm module already gets native start, stop and tick callbacks. It
  paints Play's green channel (179) brighter while running, dimmer while
  stopped, and uses a separate channel (188) for the arm pulse. In
  [Arrhythmia's picker v2 host](https://github.com/llcoolkm/arrhythmia/blob/829622d26497b08e6f00737d00cb4ef913d80a11/patches/src/devkit_abi3.c#L914-L925),
  the host overwrites all three Play channels **after** the module frame and
  blinks green when a module with a clock callback is stopped. This explains
  why changing channel 179 in the module alone will not stop the blink on that
  host profile. The exact installed host build is not yet confirmed.
- The [NCC clock handler](https://github.com/fenderberg/fm1-nc-companion/blob/e53faf201a866e212cf742c918aa721cbf3c6561/firmware/src/midi_clock.c)
  separates Start/Continue/Stop from Clock. Clock can measure tempo without
  setting playback running. The [NCC live LED function](https://github.com/fenderberg/fm1-nc-companion/blob/e53faf201a866e212cf742c918aa721cbf3c6561/firmware/src/live_ui.c#L715-L740)
  does not set Play. Borrow the transport distinction, not its LED map or
  Circuit Tracks wiring.

## Implementation and verification

Use Rhythm's confirmed transport state, not the latest Play request, a moving
playhead, receipt of clock pulses, or the current editor/recording mode.
Preserve the existing Play audition and key-chord behaviors where Play is not
a transport command. Start/Continue confirms on, Stop confirms off, idle
clock leaves off unchanged, and losing the bridge clears a stale FM-1 light.
Check that returning to a running Rhythm gets fresh state without needing a
second Play press. For Rhythm, use the transport callback and the host's
[Play channel map](https://github.com/llcoolkm/arrhythmia/blob/829622d26497b08e6f00737d00cb4ef913d80a11/docs/led-map.json#L297).
The stopped blink needs a supported host opt-out or a narrowly scoped host
change that leaves other modules unchanged. Keep the clock callback and
physical Play routing; do not disable picker v2 or remove the separate Record
indicator.

1. Simulator: check startup, clock-only, start, continued ticks, stop with
   continuing clock, recording armed while stopped, disconnect and reconnect.
   Test both a Rhythm-initiated cycle and an FM-1 command followed by Rhythm
   confirmation. A missing confirmation must not turn on the light.
2. Owner bench on matched builds: in Buddy Grid, with Record off and the bridge
   connected, start and stop first from Rhythm, then from the FM-1 transport
   view. Watch both lights and the audible pattern. Wait several seconds after
   each stop; neither Play light may blink. Repeat while armed but not running
   and after switching FM-1 pages during playback.
3. If only Rhythm still blinks, compare the same stopped state in the module and
   after leaving it. Report the Arrhythmia build, module version, and which
   light blinks with Record off versus armed. That distinguishes host behavior
   from the module's LED output; the simulator does not prove the wiring.

Firmware hooks in `firmware/app.c` and the Rhythm module/bridge wiring overlap
active claims. Coordinate those scopes before editing. This review did not
flash a device, install firmware, or write a card.
