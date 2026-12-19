# Track 2 Bass: native input order and capture timestamps

[Browser replay](TRACK_TWO_CAPTURE_CLOCK.md) showed why a valid capture seal
can't prove musical timing. The [native replay](../tests/store/test_track_two_capture_order.py)
queues a top-row digital key update and Rhythm-like MIDI input before the same native
input pass. With either injection order, the fourth Clock after Start can
share a pass with a key press and yield the same un-timed key edge. A release
sharing the loop seam with Clock and Stop can still be in a successful seal.
With 32 packets ahead of Clock, the key is captured a pass before the clock
counter advances. The replay uses the app's existing key and real-time MIDI
paths, with a simulator-only command interface. It does not measure physical
touch detection or USB delay.

The app currently samples touch and sends key edges before draining up to
32 MIDI packets per poll. A processed pulse counter would be one tick behind
in the queued-boundary case. Reversing the processing order is not evidence
that the clock landed first. Keep immediate key audition independent of
whether the recording can place the edge.

## What the pinned platform exposes

CircuitBuddy pins fm1-base to `09dedbee331636b31aa69667a49cae2352c7c752`.

- `plat_midi_in_t24()` can return the FM-1-local receipt timestamp for USB
  device and TRS MIDI with `midi_stamp = true`. CircuitBuddy's checked-in
  configuration does not request it. The ordinary host simulator reports
  the time the packet is read, not its earlier arrival.
- The separate raw USB-host receive API returns the packet without a
  timestamp. The app takes ordinary MIDI before packets on this raw path.
  A port label is not proof that the event came from the armed Rhythm.
- The touch-facing `touch_ev_t` contains type, key and velocity but no
  acquisition timestamp; `touch_poll()` turns events into a snapshot.
  The lower sensor receives timed samples, but the public edge API does
  not return comparable timing. No common acquisition clock for both
  paths has been demonstrated.

Before changing the capture wire format, prove which Rhythm stream supplies
Start and Clock and how its acquisition timing can be compared with touch in
each supported path. Never add a second generic clock feed: the existing
stream already drives other FM-1 functions. If possible orderings disagree
on a step, gate, or whether the edge falls before Stop, keep the prior draft
even if the edge count seals. A reload or reconnect must also retire the
pass. Firmware behavior and live Record are unchanged by this rehearsal.
