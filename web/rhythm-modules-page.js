// SPDX-License-Identifier: MPL-2.0
import {chooseRhythmPair, readModuleMap} from "./rhythm-modules.js";

const connect = document.getElementById("moduleConnect");
const refresh = document.getElementById("moduleRefresh");
const status = document.getElementById("moduleStatus");
const grid = document.getElementById("moduleGrid");
const pads = Array.from({length: 32}, (_, i) => {
  const tile = document.createElement("li");
  tile.className = "pad";
  const number = document.createElement("span");
  number.className = "pad-index";
  number.textContent = String(i + 1).padStart(2, "0");
  const name = document.createElement("span");
  name.className = "pad-name";
  tile.append(number, name);
  grid.append(tile);
  return {tile, name};
});
const messages = {
  disconnected: "Circuit Rhythm MIDI input and output are not connected.",
  connecting: "Waiting for MIDI access…",
  ambiguous: "More than one Rhythm port or mismatched ports. Connect just one Rhythm directly by USB.",
  unsupported: "This map requires Arrhythmia firmware build 7474.",
  "open-picker": "Open the module picker on the Rhythm (Shift + Sample Rec).",
  reading: "Waiting for the picker to finish loading…",
  checking: "Checking the current picker…",
  "no-card": "The Rhythm reports no card.",
  "no-folder": "The Rhythm reports no modules folder.",
  empty: "The verified picker has no modules.",
  "read-error": "Could not confirm the picker listing. Check the connection and retry.",
  changed: "The picker changed during the read. Checking again…",
  busy: "Waiting for the bridge's current file operation to finish.",
};
let access, timer, controller, activePair, pendingAccess;
function render(result) {
  const known = result.state === "ready" || result.state === "empty";
  const list = result.pads || [];
  status.dataset.state = result.state;
  status.textContent = result.state === "ready" ?
    `${list.filter(Boolean).length} confirmed modules · physical pad order` :
    result.message || messages[result.state];
  for (let i = 0; i < pads.length; i++) {
    const {tile, name} = pads[i], value = list[i];
    tile.dataset.filled = known ? String(Boolean(value)) : "unknown";
    name.textContent = known ? value || "—" : "Unknown";
  }
}
function cancel() {
  clearTimeout(timer);
  controller?.abort();
  controller = null;
}
function samePair(a, b) {
  return a?.state === b.state && a?.input === b.input && a?.output === b.output;
}
async function scan() {
  if (!access) return;
  cancel();
  const pair = chooseRhythmPair(access);
  activePair = pair;
  if (pair.state !== "connected") {
    render(pair);
    refresh.disabled = false;
    timer = setTimeout(scan, 1000);
    return;
  }
  const op = new AbortController();
  controller = op;
  refresh.disabled = true;
  render({state: "checking"});
  const read = () => readModuleMap(access, {signal: op.signal});
  // Do not interleave with a bridge card session even though these picker
  // queries are observational. Never queue a delayed read after cancellation.
  let result;
  try {
    result = navigator.locks ?
      await navigator.locks.request("circuitbuddy-rhythm-files", {ifAvailable: true},
        lock => lock && !op.signal.aborted ? read() : {state: "busy"}) : await read();
  } catch { result = {state: "read-error"}; }
  if (controller !== op || op.signal.aborted || !access) return;
  const current = chooseRhythmPair(access);
  if (!samePair(pair, current)) result = {state: current.state === "connected" ? "changed" : current.state};
  render(result);
  refresh.disabled = false;
  // A positively identified older build cannot become 7474 without a reconnect.
  if (result.state !== "unsupported") timer = setTimeout(scan, result.state === "ready" ? 2500 : 1000);
}
function changed() {
  if (access && !samePair(activePair, chooseRhythmPair(access))) scan();
}
function disconnect() {
  pendingAccess = null;
  cancel();
  if (access) access.removeEventListener("statechange", changed);
  access = null;
  activePair = null;
  connect.textContent = "Observe Rhythm";
  refresh.disabled = true;
  render({state: "disconnected", message: "Not observing the Rhythm."});
}
connect.addEventListener("click", async () => {
  if (pendingAccess || access) { disconnect(); return; }
  if (!navigator.requestMIDIAccess) {
    render({state: "disconnected", message: "Open the local page in a Web MIDI browser, such as Chrome or Edge."});
    return;
  }
  // Web MIDI cannot dismiss a permission prompt on cancel or pagehide.
  const request = pendingAccess = Symbol();
  connect.textContent = "Cancel";
  render({state: "connecting"});
  try {
    const granted = await navigator.requestMIDIAccess({sysex: true});
    if (pendingAccess !== request) return;
    access = granted;
    access.addEventListener("statechange", changed);
    connect.textContent = "Disconnect";
    refresh.disabled = false;
    scan();
  } catch {
    if (pendingAccess !== request) return;
    disconnect();
    render({state: "disconnected", message: "MIDI access was not granted. Allow SysEx MIDI and try again."});
  } finally {
    if (pendingAccess === request) pendingAccess = null;
  }
});
refresh.addEventListener("click", scan);
window.addEventListener("pagehide", disconnect);
render({state: "disconnected", message: "Not observing the Rhythm."});
