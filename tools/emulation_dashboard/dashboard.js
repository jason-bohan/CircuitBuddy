"use strict";
const el = (id) => document.getElementById(id);
function status(id, value) {
  el(id).textContent = value;
  el(id).dataset.state = value;
}
const labels = { "result.json": "Run report", "fm1.log": "FM-1 trace",
  "rhythm.log": "Rhythm trace", "runner.log": "Runner log" };
const defaults = { fm1: "LCD capture and USB MIDI readback", rhythm: "Application startup and MIDI readiness" };
let busy = false;
let generation = 0;
let captureUrl = "";
function paint(result) {
  const mode = result.status;
  status("state", mode);
  status("pair-state", ["Failed", "Blocked"].includes(mode) ? "Blocked" : mode);
  el("pair-detail").textContent = ["Failed", "Blocked"].includes(mode) ?
    "No verified end-to-end MIDI traffic. Not tested." : "Waits for both firmwares to be ready.";
  el("reason").textContent = result.reason || (mode === "Running" ?
    "Running the native firmware preflight…" : "Run the preflight to see evidence from both devices.");
  el("run-id").textContent = result.id ? "Run " + result.id : "";
  for (const device of ["fm1", "rhythm"]) {
    const data = result[device] || {};
    status(device + "-state", data.status || (mode === "Failed" ? "Not verified" : mode));
    el(device + "-detail").textContent = data.detail || defaults[device];
    el(device + "-hash").textContent = data.hash ? "Build " + data.build + " · SHA-256 " + data.hash : "";
  }
  const prefix = result.id ? "/runs/" + result.id + "/" : "";
  const nextCapture = result.fm1?.capture ? prefix + "lcd.png" : "";
  if (nextCapture !== captureUrl) {
    captureUrl = nextCapture;
    if (nextCapture) el("capture").src = nextCapture;
    else el("capture").removeAttribute("src");
  }
  el("lcd").hidden = !nextCapture;
  const links = Object.keys(labels).filter((key) => result.files?.includes(key));
  el("evidence").replaceChildren(...links.map((key) => {
    const a = document.createElement("a");
    a.textContent = labels[key];
    a.href = prefix + key;
    return a;
  }));
  el("evidence").hidden = !links.length;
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
