// SPDX-License-Identifier: MPL-2.0
// Proves Visual Mixer can be pinned/shown on Extended (web/second-screen.html + web/second-screen.js)
// with 8 named strips + master, faders, mute/solo, sends, and blank unavailable meters,
// stays visible while FM-1 edits Kick Trim or shows Visualizer without dropping FM-1 state
// or touching the Rhythm audio path, and recovers cleanly across disconnect/reconnect.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createDisplayDemo} from "../../design/extended-pin/state.mjs";
import {mixerFeed, MIXER_CHANNEL} from "../../web/mixer-feed.js";
import {liveMixer} from "../../web/mixer-live.js";
import {createMixer, editMixer, channelStatus, mixerSource} from "../../web/mixer.js";

// 1. Static & markup checks: Extended embeds mixer.html, and neither Extended nor Visual Mixer
//    replaces or imports the Rhythm audio path (web/audio.js / web/rhythm-mixer.js).
{
  const secondHtml = readFileSync(new URL("../../web/second-screen.html", import.meta.url), "utf8");
  const secondJs = readFileSync(new URL("../../web/second-screen.js", import.meta.url), "utf8");
  const mixerHtml = readFileSync(new URL("../../web/mixer.html", import.meta.url), "utf8");
  const mixerJs = readFileSync(new URL("../../web/mixer.js", import.meta.url), "utf8");
  const mixerLiveJs = readFileSync(new URL("../../web/mixer-live.js", import.meta.url), "utf8");

  assert(secondHtml.includes('id="mixer"'), "second-screen.html exposes Mixer toggle button");
  assert(secondHtml.includes('id="mixerFrame"'), "second-screen.html embeds #mixerFrame");
  assert(secondHtml.includes('src="mixer.html?view=embedded"'), "second-screen.html embeds mixer.html?view=embedded");
  assert(mixerHtml.includes('id="lanes"') && mixerHtml.includes('id="master"'), "mixer.html has lanes and master");
  assert(mixerHtml.includes('id="line-in-meter" data-blank="true"'), "unavailable line-in meter starts blank");

  for (const [name, src] of [
    ["second-screen.js", secondJs],
    ["mixer.js", mixerJs],
    ["mixer-live.js", mixerLiveJs],
  ]) {
    assert(!/rhythm-mixer\.js|audio\.js|RhythmMixer|AudioRig/.test(src),
      `${name} must not move or replace the Rhythm audio path`);
  }
}

// 2. Standalone Visual Mixer preview: 8 named strips + master, faders, mute/solo, sends, blank meters.
{
  let mix = createMixer();
  assert.equal(mix.channels.length, 8);
  assert.deepEqual(mix.channels.map(c => c.name), ["Kick", "Snare", "Hats", "Perc", "Bass", "WTS", "Organ", "FM"]);
  assert.equal(mix.master.name, "Main");
  mix = editMixer(mix, 0, "level", -10);
  mix = editMixer(mix, 1, "send", 45);
  mix = editMixer(mix, 2, "solo");
  mix = editMixer(mix, 3, "mute");
  assert.equal(mix.channels[0].level, -10);
  assert.equal(mix.channels[1].send, 45);
  assert.equal(channelStatus(mix, 2).label, "Solo");
  assert.equal(channelStatus(mix, 3).label, "Muted");
}

// 3. Extended Second Screen pinning + Kick Trim + Disconnect/Reconnect recovery.
{
  const nodes = new Map(), labels = [], attrs = new Map();
  const canvas = new Proxy({
    fillText(value) { labels.push(value); },
    measureText(value) { return {width: value.length * 8}; }
  }, {get(target, key) { return target[key] ?? (() => {}); }});

  globalThis.document = {
    fonts: {ready: Promise.resolve()},
    getElementById(id) {
      if (!nodes.has(id)) {
        const nodeAttrs = new Map();
        attrs.set(id, nodeAttrs);
        nodes.set(id, {
          hidden: false,
          disabled: false,
          textContent: "",
          clientWidth: 844,
          clientHeight: 390,
          dataset: {},
          getContext: () => canvas,
          addEventListener(type, handler) { this[type] = handler; },
          setAttribute(k, v) { nodeAttrs.set(k, String(v)); },
          getAttribute(k) { return nodeAttrs.get(k); },
        });
      }
      return nodes.get(id);
    }
  };
  globalThis.requestAnimationFrame = cb => cb();
  globalThis.devicePixelRatio = 1;
  globalThis.addEventListener = () => {};
  globalThis.matchMedia = () => ({matches: false, addEventListener() {}});
  globalThis.ResizeObserver = class { observe() {} };
  const timers = new Map();
  let timerId = 0, clock = 0;
  Object.defineProperty(globalThis, "performance", {value: {now: () => clock}, configurable: true});
  globalThis.setInterval = cb => { timers.set(++timerId, cb); return timerId; };
  globalThis.clearInterval = id => timers.delete(id);

  const input = {name: "FM-1", state: "connected"};
  const output = {name: "FM-1", state: "connected", send() {}};
  Object.defineProperty(globalThis, "navigator", {
    value: {requestMIDIAccess: async () => ({inputs: [input], outputs: [output]})},
    configurable: true,
  });

  await import("../../web/second-screen.js");
  const screen = nodes.get("screen");
  const mixerFrame = nodes.get("mixerFrame");
  const mixerBtn = nodes.get("mixer");
  const songBtn = nodes.get("song");
  const connectBtn = nodes.get("connect");

  assert.equal(mixerFrame.hidden, true, "Mixer starts hidden");
  assert.equal(screen.hidden, false, "Second-screen canvas starts visible");
  assert.equal(mixerBtn.getAttribute("aria-pressed"), "false");

  // Connect FM-1 and establish Kick Trim page (page 8, track 1).
  await connectBtn.click();
  const send = (cmd, ...payload) => input.onmidimessage({data: [240, 125, 70, 83, cmd, ...payload, 247]});
  const u14 = v => [v & 127, v >> 7];
  send(0x10, 1, 0);
  send(0x11, 8, 1, 1, 1, 0);
  send(0x12, 0, ...Buffer.from("Kick"));
  send(0x20, ...u14(0), ...u14(8192), ...u14(0), ...u14(4096), 0, ...u14(240));
  assert(labels.includes("Kick"), "FM-1 Kick Trim renders before pinning Mixer");

  // Pin Visual Mixer on Extended.
  mixerBtn.click();
  assert.equal(mixerFrame.hidden, false, "Mixer is visible when pinned");
  assert.equal(screen.hidden, true, "Second-screen canvas hides while Mixer is pinned");
  assert.equal(mixerBtn.getAttribute("aria-pressed"), "true");
  assert.equal(songBtn.getAttribute("aria-pressed"), "false");
  assert.notEqual(mixerFrame.inert, true, "Pinned Mixer stays interactive");

  // Edit Kick Trim on FM-1 while Visual Mixer is pinned on Extended.
  labels.length = 0;
  send(0x20, ...u14(0), ...u14(11000), ...u14(0), ...u14(4096), 0, ...u14(240));
  send(0x13, 7, 40, ...u14(60), 8, 95, ...u14(161));
  assert.equal(mixerFrame.hidden, false, "Editing Kick Trim keeps Mixer visible on Extended");
  assert.equal(labels.length, 0, "Hidden canvas skips drawing while Mixer is pinned");

  // Disconnect and reconnect FM-1: pinned Mixer state must survive and recover cleanly.
  input.state = "disconnected";
  input.onstatechange();
  assert.equal(connectBtn.hidden, false, "Disconnect surfaces Connect FM-1");
  assert.equal(mixerFrame.hidden, false, "Pinned Mixer stays visible across disconnect");
  assert.equal(mixerBtn.getAttribute("aria-pressed"), "true");

  input.state = "connected";
  await connectBtn.click();
  send(0x10, 1, 0);
  send(0x11, 8, 1, 1, 1, 0);
  send(0x12, 0, ...Buffer.from("Kick Reconnected"));
  send(0x20, ...u14(0), ...u14(11000), ...u14(0), ...u14(4096), 0, ...u14(240));
  assert.equal(mixerFrame.hidden, false, "Pinned Mixer stays visible after reconnect");

  // Unpinning Mixer immediately reveals the updated Kick Trim state on Extended.
  mixerBtn.click();
  assert.equal(mixerFrame.hidden, true);
  assert.equal(screen.hidden, false);
  assert(labels.includes("Kick Reconnected"), "FM-1 Kick Trim state was preserved while Mixer was pinned");
}

// 4. Visualizer + Kick Trim + Mixer pin in Extended Pin state model (design/extended-pin/state.mjs).
{
  const rig = createDisplayDemo();
  assert.equal(rig.chooseSurface("mixer"), true);
  assert.equal(rig.trimKick(175), true);
  rig.toggleVisualizer();
  rig.publish();
  let v = rig.view();
  assert.equal(v.local.screen, "Visualizer", "FM-1 shows Visualizer");
  assert.equal(v.monitor.surface, "mixer", "Visual Mixer stays visible on Extended during Visualizer");
  assert.equal(v.local.trimOut, 175, "Kick Trim state is preserved");
  rig.toggleVisualizer();
  v = rig.view();
  assert.equal(v.local.screen, "Kick Trim");
  assert.equal(v.local.trimOut, 175);
}

// 5. Live Mixer state over BroadcastChannel: unavailable meters stay blank, and disconnect/reconnect recovers.
{
  let t = 0;
  const feed = mixerFeed({channel: null, now: () => t});
  feed.rack([1, 2, 1, 2, 1, 2, 0, 0, 0, 4, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 8, 1, 1]);
  feed.mask(0b10000001);
  // Buddy Mixer open on FM-1: master meter is live, per-slot meters & mute/solo/sends stay blank/disabled.
  feed.message([240, 125, 67, 66, 107, 7, 1, 3, 4, 82, 90, 5, 7, 247]);
  const openView = liveMixer(feed.snapshot());
  assert(openView.channels.every(c => c.meter === null), "per-slot meters stay blank");
  assert(openView.channels.every(c => !c.controls.mute && !c.controls.solo && !c.controls.send),
    "unavailable mute/solo/sends stay disabled");
  assert.deepEqual(openView.master.meter, [5, 7]);
  assert.equal(openView.lineIn.meter, null, "unavailable line-in meter stays blank");

  // Switching FM-1 off Buddy Mixer (e.g. to Kick Trim or Visualizer) blanks the master meter while keeping strips.
  feed.message([240, 125, 67, 66, 107, 4, 0, 247]);
  const offMixerView = liveMixer(feed.snapshot());
  assert.equal(offMixerView.master.meter, null, "master meter blanks when Buddy Mixer is closed");
  assert.equal(offMixerView.channels[3].level, 82, "slot trims remain visible while FM-1 edits Kick Trim");

  // Bridge disconnect and reconnect through mixerSource.
  const src = mixerSource({now: () => t});
  assert(src.receive(feed.snapshot()));
  assert.equal(src.live().connected, true);
  src.receive({...feed.snapshot(), connected: false});
  const offline = src.live();
  assert.equal(offline.connected, false);
  assert.equal(offline.master.meter, null);
  assert(offline.channels.every(c => c.level === null && c.meter === null));

  const reconnected = mixerFeed({channel: null, now: () => t});
  reconnected.rack([1, 2, 1, 2, 1, 2, 0, 0, 0, 4, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 8, 1, 1]);
  reconnected.message([240, 125, 67, 66, 107, 7, 1, 3, 4, 77, 88, 2, 4, 247]);
  src.receive(reconnected.snapshot());
  const recovered = src.live();
  assert.equal(recovered.connected, true);
  assert.equal(recovered.channels[3].level, 77);
  assert.deepEqual(recovered.master.meter, [2, 4]);
}

console.log(`Visual Mixer on Extended passed (${MIXER_CHANNEL}): Kick Trim, Visualizer, blank meters, disconnect/reconnect, Rhythm audio untouched.`);
