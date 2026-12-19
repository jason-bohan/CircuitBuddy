# Track 2 Bass: establishing the recording clock

The [offline rehearsal](../tests/engines/track-two-capture-clock.mjs) sends the real
bridge capture route a fake FM-1's tagged key edges and matching Finish count.
The v1 edge order and count can be exact without telling us where a note was
played against the Rhythm clock. Its time is when the browser handled the
packet, not when the player pressed or released the key.

With the same observed timeline, plausible simulated deliveries put the same
note on different steps near the start or the loop seam. The test also varies
the clock interval and isolates a release that changes only the gate. A key
release already in transit can arrive after Finish was requested and still
count toward a valid seal. A same-number project reload before the seal retires
the old capture. The fixture doesn't measure either instrument's USB delay.

Before live Record can replace a draft, the integration needs to:

1. Acquire the verified lane while stopped, then bind the pass to a fresh,
   observed Start and first clock pulse from the same Rhythm session.
2. Establish each edge's musical position on that clock, including note-offs.
   Prefer a transport-relative timestamp from a verified common clock. Only
   consider a fallback if a measured timing bound makes all plausible inputs
   produce the same pattern and gates, including after a tempo change.
3. Resolve the pass end independently of the Finish reply. A final packet may
   be late without having occurred after the stop. Do not guess timing from
   its arrival, round ambiguous edges into a step, or silently drop them.
4. Require the native seal and confirm the same port, project generation,
   and assignment revision at commit. If any check fails, keep the old Bass
   draft and its automation, and leave the WTS work alone.

This is an offline check, not a live Record implementation, firmware change,
or hardware test.
