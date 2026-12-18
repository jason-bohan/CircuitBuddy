"use strict";
const el = (id) => document.getElementById(id);
function status(id, value) {
  el(id).textContent = value;
  el(id).dataset.state = value;
}
const labels = { "result.json": "Run report", "fm1.log": "FM-1 trace",
  "rhythm.log": "Rhythm trace", "version-capture.json": "Rhythm USB MIDI capture", "runner.log": "Runner log" };
const defaults = { fm1: "LCD capture and USB MIDI readback", rhythm: "Application startup and MIDI readiness" };
let busy = false;
let generation = 0;
let captureUrl = "";
let evidenceKey = null;
function paint(result) {
  const mode = result.status;
  status("state", mode);
  const paired = result.pair?.status === "Blocked" ? "Blocked" : "Not run";
  status("pair-state", paired);
  el("pair-detail").textContent = result.pair?.detail || "This preflight does not run the paired workflow.";
  el("reason").textContent = result.reason || (mode === "Running" ?
    "Running the native firmware preflight…" : "Run the preflight to see evidence from both devices.");
  el("run-id").textContent = result.id ? "Run " + result.id : "";
  for (const device of ["fm1", "rhythm"]) {
    const data = result[device] || {};
    const mark = data.evidence === "recorded_usb_capture" && data.status === "Passed" ?
      "Recorded proof" : data.status || (["Idle", "Running"].includes(mode) ? mode : "Not verified");
    status(device + "-state", mark);
    el(device + "-detail").textContent = data.detail || defaults[device];
    el(device + "-hash").textContent = data.build ? "Build " + data.build +
      (data.hash ? " · SHA-256 " + data.hash : "") : "";
    el(device + "-details").hidden = !data.build && !data.capture;
  }
  const prefix = result.id ? "/runs/" + result.id + "/" : "";
  const nextCapture = result.fm1?.capture ? prefix + "lcd.png" : "";
  if (nextCapture !== captureUrl) {
    captureUrl = nextCapture;
    if (nextCapture) el("capture").src = nextCapture;
    else el("capture").removeAttribute("src");
  }
  el("lcd").hidden = !nextCapture;
  const links = prefix ? Object.keys(labels).filter((key) => result.files?.includes(key)) : [];
  const keyset = JSON.stringify([prefix, links]);
  if (evidenceKey !== keyset) {
    evidenceKey = keyset;
    el("evidence").replaceChildren(...links.map((key) => {
      const a = document.createElement("a");
      a.textContent = labels[key];
      a.href = prefix + key;
      return a;
    }));
  }
  el("evidence-details").hidden = !links.length;
  el("run").disabled = mode === "Running";
}
async function refresh(start = false) {
  if (busy && !start) return;
  const current = ++generation;
  busy = true;
  if (start) el("run").disabled = true;
  try {
    let response = await fetch("/api/run", {method: start ? "POST" : "GET", cache: "no-store"});
    if (response.status === 409) response = await fetch("/api/run", {cache: "no-store"});
    if (!response.ok) throw new Error("Dashboard request failed");
    const result = await response.json();
    if (current === generation) paint(result);
  } catch {
    if (current === generation) paint({status: "Unavailable", reason: "Dashboard disconnected. Reopen the local launcher."});
  } finally { if (current === generation) busy = false; }
}
el("run").addEventListener("click", () => refresh(true));
refresh();
setInterval(refresh, 350);

const liveControls = Array.from(document.querySelectorAll("[data-fm1]"));
let liveRequest = false;
let liveFrameId = "";
let liveError = "";
let liveGeneration = 0;
let liveQueue = Promise.resolve();
function paintLive(data) {
  const active = data.state === "Live";
  const starting = data.state === "Starting";
  el("live-status").textContent = liveError || (active ? "Live · FM-1 firmware 82304C25" :
    starting ? "Booting the firmware…" : "Stopped. The live session is separate from Run tests.");
  el("live-status").dataset.state = data.state || "Unavailable";
  el("live-start").disabled = active || starting;
  el("live-stop").disabled = !active && !starting;
  for (const control of liveControls) {
    control.disabled = !active;
    if (control.dataset.led !== undefined) {
      control.dataset.lit = String(active && (data.leds?.[Number(control.dataset.led)] || 0) > .02);
    }
  }
  el("live-lcd").hidden = !active;
  el("live-placeholder").hidden = active;
  if (active) {
    const frameId = data.generation + "-" + data.revision;
    if (frameId !== liveFrameId) {
      liveFrameId = frameId;
      el("live-frame").src = "/api/fm1/lcd.png?v=" + frameId;
    }
    const lights = (data.leds || []).flatMap((brightness, i) => brightness > .02 ? [i] : []);
    el("live-leds").textContent = lights.length ? "Active LED IDs: " + lights.join(", ") : "No LEDs detected";
    el("live-leds").dataset.ids = lights.join(",");
  } else {
    liveFrameId = "";
    el("live-frame").removeAttribute("src");
    el("live-leds").textContent = "";
    delete el("live-leds").dataset.ids;
  }
}
async function updateLive(action) {
  if (liveRequest && !action) return;
  const generation = ++liveGeneration;
  liveRequest = true;
  try {
    if (action) liveError = "";
    if (action === "start") paintLive({state: "Starting"});
    if (action === "stop") paintLive({state: "Stopped"});
    if (action) {
      const result = await fetch("/api/fm1/" + action, {method: "POST", cache: "no-store"});
      if (!result.ok) {
        const detail = await result.json();
        if (generation === liveGeneration) {
          liveError = detail.error;
          paintLive({state: "Unavailable"});
        }
        return;
      }
    }
    const response = await fetch("/api/fm1/status", {cache: "no-store"});
    const state = await response.json();
    if (generation !== liveGeneration) return;
    if (!response.ok) liveError = state.error;
    else if (state.state === "Live") liveError = "";
    paintLive(state);
  } catch {
    if (generation === liveGeneration) {
      liveError = "Live panel disconnected. Reopen the local launcher.";
      paintLive({state: "Unavailable"});
    }
  } finally {
    if (generation === liveGeneration) liveRequest = false;
  }
}
function queueLive(action) {
  // Serialize visible gestures so repeated clicks cannot reorder device input.
  liveQueue = liveQueue.then(() => updateLive(action));
}
el("live-start").addEventListener("click", () => queueLive("start"));
el("live-stop").addEventListener("click", () => queueLive("stop"));
for (const control of liveControls) control.addEventListener("click", () => queueLive(control.dataset.fm1));
updateLive();
setInterval(updateLive, 400);
