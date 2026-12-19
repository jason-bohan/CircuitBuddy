# Extended Pin interaction prototype

From the repository root, start `python -m http.server 8717 --bind 127.0.0.1` and open [the prototype](http://127.0.0.1:8717/design/extended-pin/). This uses simulated musical data and a software clock; it does not use MIDI, play audio, or write projects.

1. Bass is pinned on the large screen. Switch the FM-1 panel between Kick Trim and Organ; the large roll stays on Bass.
2. Select Kick Trim and change its out marker. Turn on Visualizer. The 240 × 240 drawing shows beat, bar and step from the software clock, not a simulated audio level. Disconnect the monitor: the large roll freezes and is marked offline, while the local beat keeps advancing. Pause stops the timing animation and labels the panel Paused.
3. Reconnect to get a fresh view. Back to edit restores the last local page and the same trim value. Changing or clearing the pin changes only the large view.

4. Select **Mixer** to pin the eight-strip demo while editing Kick Trim or watching Visualizer. Change a fader, switch to Piano roll and back, then disconnect and reconnect: the fader stays put, and the offline mixer cannot be edited. The master stays visible while you scroll the channel strips. Settings are simulated; there is no meter feed or device routing.

Run `node tests/second_screen/extended-pin.mjs` for the state and UI-wiring checks. This does not establish that device firmware can deliver a pinned track's live data while another page has focus.
