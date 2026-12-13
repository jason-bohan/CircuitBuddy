import assert from "node:assert/strict";
import {createDisplayDemo, demoSong} from "../design/extended-pin/state.mjs";

const rig = createDisplayDemo();
const view = () => rig.view();
assert.equal(view().local.screen, "Kick Trim");
assert.equal(view().monitor.monitored.id, "bass");
rig.edit("organ");
rig.publish();
assert.equal(view().local.screen, "Organ");
assert.equal(view().monitor.monitored.id, "bass");
rig.toggleVisualizer();
assert.equal(view().local.screen, "Visualizer");
assert.equal(view().monitor.monitored.id, "bass");
rig.connect(false);
rig.advance();
rig.publish();
assert.equal(view().local.step, 1);
assert.equal(view().monitor.step, 0);
assert.equal(view().monitor.connected, false);
rig.chooseMonitor("organ");
assert.equal(view().monitor.monitored.id, "bass");
rig.connect(true);
assert.equal(view().monitor.fresh, false, "Reconnection alone does not make a cached roll current");
rig.publish();
assert.equal(view().monitor.fresh, true);
assert.equal(view().monitor.step, 1);
assert.equal(view().local.screen, "Visualizer");
rig.toggleVisualizer();
assert.equal(view().local.screen, "Organ");
rig.chooseMonitor("kick");
assert.equal(view().monitor.monitored.id, "kick");
assert.equal(view().local.selected.id, "organ");
rig.chooseMonitor(null);
assert.equal(view().monitor.monitored.id, "organ");
rig.chooseMonitor("bass");
rig.load({...demoSong, id: "other-take"});
rig.publish();
assert.equal(view().monitor.monitored, undefined, "Do not re-pin to a reused track ID in another song");
rig.togglePlay();
rig.advance();
rig.publish();
assert.equal(view().local.step, 0);
assert.equal(view().monitor.playing, false);

// Exercise the UI wiring with a small stand-in for the prototype's DOM.
const elements = new Map();
let tick;
const setIntervalBefore = globalThis.setInterval;
globalThis.setInterval = fn => { tick = fn; };
globalThis.document = {getElementById(id) {
  if (!elements.has(id)) elements.set(id, {setAttribute(){}});
  return elements.get(id);
}};
try {
  await import("../design/extended-pin/ui.mjs");
  assert.equal(elements.get("monitor-name").textContent, "Bass");
  assert.match(elements.get("roll").innerHTML, /BAR 2/);
  elements.get("visualizer").onclick();
  assert.equal(elements.get("screen-title").textContent, "Visualizer");
  assert.equal(elements.get("monitor-name").textContent, "Bass");
  elements.get("connection").onclick();
  const frozen = elements.get("roll").innerHTML;
  for (let i=0;i<4;i++) tick();
  assert.equal(elements.get("roll").innerHTML, frozen);
  assert.equal(elements.get("link").textContent, "Offline · frozen");
  assert.equal(elements.get("local-transport").textContent, "Playing · 1.2");
  elements.get("connection").onclick();
  assert.notEqual(elements.get("roll").innerHTML, frozen);
  elements.get("visualizer").onclick();
  assert.equal(elements.get("screen-title").textContent, "Kick Trim");
} finally {
  globalThis.setInterval = setIntervalBefore;
  delete globalThis.document;
}
console.log("Extended pin, independent local Visualizer, stale monitor, and view-only controls passed.");
