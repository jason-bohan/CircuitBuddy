import {isBuddy, isRhythm} from "./scan-midi.js";

// Firmware cb_input() reports physical key edges on USB channel 15.
export function bindBuddyPlayMidi({enableAudio, noteOn, noteOff}) {
  const el = id => document.getElementById(id);
  const connect = el("connectMidi"), input = el("midiInput"), output = el("midiOutput");
  const route = el("midiRoute"), channels = el("midiChannel"), status = el("midiStatus");
  let access, source, destination, external = false, channel = 0;
  const held = new Set(), deferredOffs = new Map();
  for (let ch = 1; ch <= 16; ch++) channels.add(new Option(String(ch), ch));

  function send(port, data) {
    if (port?.state !== "connected") return false;
    try { port.send(data); return true; }
    catch { status.value = "Could not send to the selected Rhythm output."; return false; }
  }
  function release(pitch) {
    if (!held.delete(pitch)) return;
    if (!external) { noteOff(pitch); return; }
    const off = [0x80 | channel, pitch, 0];
    if (!send(destination, off)) {
      // Finish only the notes this router started if that output returns.
      if (!deferredOffs.has(destination.id)) deferredOffs.set(destination.id, new Map());
      deferredOffs.get(destination.id).set(channel*128+pitch, off);
    }
  }
  function releaseAll() { for (const pitch of held) release(pitch); }
  function receive(event) {
    if (event.currentTarget !== source || source?.state !== "connected") return;
    const [command, pitch, velocity] = event.data;
    if (event.data.length !== 3 || (command !== 0x9e && command !== 0x8e) ||
        pitch < 29 || pitch > 103 || velocity > 127) return;
    if (command === 0x8e || velocity === 0) { release(pitch); return; }
    release(pitch);
    if (external) {
      if (!send(destination, [0x90 | channel, pitch, velocity])) return;
    } else noteOn(pitch, velocity);
    held.add(pitch);
  }
  function list(select, ports, matches, placeholder) {
    const wanted = select.value;
    select.replaceChildren(new Option(placeholder, ""));
    for (const port of ports.values()) {
      if (matches(port) && port.state === "connected") select.add(new Option(port.name, port.id));
    }
    select.value = wanted;
    if (select.selectedIndex < 0) select.selectedIndex = 0;
  }
  function refresh() {
    if (!access) return;
    list(input, access.inputs, isBuddy, "Choose FM-1 input");
    list(output, access.outputs, isRhythm, "Choose Rhythm output");
    const nextSource = access.inputs.get(input.value);
    const nextExternal = route.value === "rhythm";
    const nextDestination = nextExternal ? access.outputs.get(output.value) : undefined;
    const nextChannel = Number(channels.value)-1;
    if (source !== nextSource || destination !== nextDestination || external !== nextExternal || channel !== nextChannel)
      releaseAll();
    for (const [id, notes] of deferredOffs) {
      const port = access.outputs.get(id);
      for (const [key, off] of notes) if (isRhythm(port) && send(port, off)) notes.delete(key);
      if (!notes.size) deferredOffs.delete(id);
    }
    destination = nextDestination; external = nextExternal; channel = nextChannel;
    if (source !== nextSource) {
      source?.removeEventListener("midimessage", receive);
      source = nextSource;
      if (source) {
        source.addEventListener("midimessage", receive);
        source.open().catch(() => {
          if (source !== nextSource) return;
          input.value = ""; refresh(); status.value = "Could not open the FM-1 input.";
        });
      }
    }
    el("outputLabel").hidden = el("channelLabel").hidden = !external;
    status.value = !source ? "Choose the FM-1 input to play." : !external ? "FM-1 keys play the browser sample." :
      destination ? "FM-1 keys play Rhythm channel " + (channel+1) + "." : "Choose the Rhythm output to play.";
  }
  function disconnect() {
    releaseAll();
    access?.removeEventListener("statechange", refresh);
    source?.removeEventListener("midimessage", receive);
    source = destination = access = undefined;
    input.value = output.value = ""; route.value = "browser"; channels.value = "1";
    el("midiPorts").hidden = true; connect.textContent = "Connect MIDI"; status.value = "";
  }
  connect.onclick = async () => {
    if (access) { disconnect(); return; }
    if (!navigator.requestMIDIAccess) { status.value = "Open this page in a browser with Web MIDI support."; return; }
    connect.disabled = true;
    try {
      const [, midi] = await Promise.all([enableAudio(), navigator.requestMIDIAccess({sysex:false})]);
      access = midi; connect.textContent = "Disconnect MIDI"; el("midiPorts").hidden = false;
      access.addEventListener("statechange", refresh); refresh();
    } catch { disconnect(); status.value = "MIDI connection unavailable. Check the browser’s MIDI permission and try again."; }
    finally { connect.disabled = false; }
  };
  for (const select of [input, output, route, channels]) select.onchange = refresh;
  window.addEventListener("blur", releaseAll);
  document.addEventListener("visibilitychange", () => { if (document.hidden) releaseAll(); });
  window.addEventListener("pagehide", disconnect);
}
