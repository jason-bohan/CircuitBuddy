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

const evidenceLabels = {
  fixture: "fixture",
  live_emulators: "live emulators",
  physical_hardware: "physical hardware",
};
function setEvidence(node, value) {
  const key = value || "fixture";
  node.dataset.evidence = key;
  node.textContent = evidenceLabels[key] || key.replaceAll("_", " ");
}
function setCheckState(id, value) {
  const node = el(id);
  const text = value || "unverified";
  node.textContent = text;
  node.dataset.state = text;
}
const modeButtons = Array.from(document.querySelectorAll("[data-rehearsal-mode]"));
const runnerButtons = Array.from(document.querySelectorAll("[data-rehearsal-runner]"));
const rehearsalActionButtons = [el("rehearsal-next"), el("rehearsal-repeat"), el("rehearsal-reset"), ...modeButtons, ...runnerButtons];
let rehearsalLcdUrl = "";
let rehearsalBusy = false;
let rehearsalState = null;

function setRehearsalBusy(flag) {
  rehearsalBusy = flag;
  for (const btn of rehearsalActionButtons) btn.disabled = flag || !rehearsalState;
  const repeat = el("rehearsal-repeat");
  if (!rehearsalState) {
    repeat.textContent = "Reconnect to Bench";
    repeat.disabled = flag;
    return;
  }
  const step = rehearsalState.current_step;
  const recovery = rehearsalState.runner_mode === "live_emulators" && step && rehearsalState.can_advance === false
    && ["Waiting", "Wrong device", "Disconnected", "Blocked", "Failed", "Unavailable"].includes(step.status);
  repeat.textContent = recovery ? "Retry step" : "Repeat";
  repeat.disabled = flag || !step;
  el("rehearsal-next").disabled = flag || rehearsalState.can_advance === false;
}

function paintRehearsal(data) {
  for (const btn of modeButtons) {
    const active = btn.dataset.rehearsalMode === data.mode;
    btn.setAttribute("aria-pressed", String(active));
  }
  for (const btn of runnerButtons) {
    const active = btn.dataset.rehearsalRunner === (data.runner_mode || "fixture");
    btn.setAttribute("aria-pressed", String(active));
    if (btn.dataset.rehearsalRunner === "live_emulators" && data.live_emulators_available === false) {
      btn.title = "Renode 7474 stage or circuitbuddy_host unavailable";
    } else {
      btn.title = "";
    }
  }
  setEvidence(el("rehearsal-evidence"), data.evidence);
  const total = data.total_steps || (data.steps ? data.steps.length : 0);
  const idx = typeof data.current_index === "number" ? Math.min(data.current_index + 1, total) : 0;
  el("rehearsal-counter").textContent = total ? `Step ${idx} / ${total}` : "Step 0 / 0";
  el("rehearsal-audio-note").textContent = data.audio_note || "";

  const phys = data.physical_checks || {};
  setCheckState("phys-cable", phys.cable);
  setCheckState("phys-dock", phys.dock_power);
  setCheckState("phys-audio", phys.audio);

  const step = data.current_step || {};
  el("rehearsal-phase").textContent = (step.phase_title || step.phase || "Rehearsal").toUpperCase();
  el("rehearsal-step-title").textContent = step.title || "Ready to start";
  el("rehearsal-step-desc").textContent = step.description || "";
  status("rehearsal-step-status", step.status || "Pending");
  setEvidence(el("rehearsal-step-evidence"), step.evidence || data.evidence);
  const bridgeNote = step.bridge_note || (step.requires_pc_bridge ? "This step still requires PC bridge." : "");
  el("rehearsal-bridge-note").textContent = bridgeNote;
  el("rehearsal-bridge-note").hidden = !bridgeNote;

  const lcd = data.lcd || {};
  setEvidence(el("rehearsal-fm1-evidence"), step.evidence || data.evidence);
  const nextLcd = lcd.image_url || "";
  if (nextLcd !== rehearsalLcdUrl) {
    rehearsalLcdUrl = nextLcd;
    if (nextLcd) el("rehearsal-lcd-img").src = nextLcd;
    else el("rehearsal-lcd-img").removeAttribute("src");
  }
  el("rehearsal-lcd-figure").hidden = !nextLcd;
  el("rehearsal-lcd-placeholder").hidden = Boolean(nextLcd);
  el("rehearsal-lcd-caption").textContent = lcd.revision ? `LCD rev ${lcd.revision} · ${lcd.status_text || ""}` : "";
  el("rehearsal-fm1-status").textContent = lcd.status_text || "—";
  el("rehearsal-fm1-link").textContent = linkLabel(lcd.connected);
  el("rehearsal-fm1-pack").textContent = lcd.pack_name || "—";
  el("rehearsal-fm1-sample").textContent = lcd.sample_name || "—";
  el("rehearsal-fm1-slot").textContent = lcd.sample_name && lcd.slot != null ? `Slot ${lcd.slot} · Peak ${lcd.peak ?? "—"}` : "—";

  const rhythm = data.rhythm || {};
  setEvidence(el("rehearsal-rhythm-evidence"), step.evidence || data.evidence);
  el("rehearsal-rhythm-link").textContent = linkLabel(rhythm.connected);
  el("rehearsal-rhythm-mode").textContent = rhythm.mode_note || data.mode_label || "—";
  el("rehearsal-rhythm-pack").textContent = rhythm.pack_name || "—";
  el("rehearsal-rhythm-sample").textContent = rhythm.sample_name || "—";
  el("rehearsal-rhythm-slot").textContent = rhythm.sample_name && rhythm.slot != null ? `Slot ${rhythm.slot}` : "—";

  const trace = data.midi_trace || [];
  el("rehearsal-trace-count").textContent = `${trace.length} event${trace.length === 1 ? "" : "s"}`;
  const traceItems = trace.map((entry) => {
    const li = document.createElement("li");
    if (step.id && entry.step_id === step.id) li.className = "current-trace";
    const head = document.createElement("div");
    head.className = "trace-head";
    const dir = document.createElement("span");
    dir.textContent = `#${entry.seq} · ${entry.direction || ""}`;
    const chan = document.createElement("span");
    chan.textContent = `${entry.channel || ""} (${entry.step_id || ""})`;
    head.append(dir, chan);
    const hex = document.createElement("code");
    hex.className = "trace-hex";
    hex.textContent = entry.hex || "";
    const sum = document.createElement("span");
    sum.className = "trace-summary";
    sum.textContent = entry.summary || "";
    li.append(head, hex, sum);
    return li;
  });
  el("rehearsal-trace").replaceChildren(...traceItems);

  const steps = data.steps || [];
  const stepItems = steps.map((item, i) => {
    const li = document.createElement("li");
    if (i === data.current_index) li.className = "is-current";
    const head = document.createElement("div");
    head.className = "walkthrough-step-head";
    const title = document.createElement("span");
    title.className = "walkthrough-step-title";
    title.textContent = `${i + 1}. ${item.title}`;
    const badges = document.createElement("div");
    badges.className = "rehearsal-badges";
    const st = document.createElement("strong");
    st.textContent = item.status || "Pending";
    st.dataset.state = item.status || "Pending";
    const ev = document.createElement("span");
    ev.className = "evidence-badge";
    setEvidence(ev, item.evidence || data.evidence);
    badges.append(st, ev);
    head.append(title, badges);
    const meta = document.createElement("div");
    meta.className = "walkthrough-step-meta";
    meta.textContent = `${item.phase_title || item.phase || ""}${item.requires_pc_bridge ? " · Requires PC bridge" : ""}`;
    li.append(head, meta);
    return li;
  });
  el("rehearsal-steps").replaceChildren(...stepItems);
}

function linkLabel(connected) {
  if (connected === true) return "Connected";
  if (connected === false) return "Disconnected";
  return "Unknown";
}

async function queueRehearsal(path, method = "GET") {
  if (rehearsalBusy) return;
  setRehearsalBusy(true);
  el("rehearsal-status").textContent = "Waiting for the Firmware Bench…";
  try {
    const response = await fetch(path, {method, cache: "no-store"});
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not read the rehearsal state.");
    paintRehearsal(payload);
    rehearsalState = payload;
    el("rehearsal-panel").dataset.offline = "false";
    const step = payload.current_step;
    el("rehearsal-status").textContent = step ? `${step.title} · ${step.status}` : "Choose a setup, then press Next step.";
  } catch (error) {
    rehearsalState = null;
    rehearsalLcdUrl = "";
    el("rehearsal-lcd-img").removeAttribute("src");
    el("rehearsal-panel").dataset.offline = "true";
    el("rehearsal-status").textContent = "Rehearsal state unavailable. Check the local Bench is running, then reconnect. " + error.message;
  } finally {
    setRehearsalBusy(false);
  }
}

el("rehearsal-next").addEventListener("click", () => queueRehearsal("/api/rehearsal/next_step", "POST"));
el("rehearsal-repeat").addEventListener("click", () => rehearsalState
  ? queueRehearsal("/api/rehearsal/repeat", "POST") : queueRehearsal("/api/rehearsal"));
el("rehearsal-reset").addEventListener("click", () => queueRehearsal("/api/rehearsal/reset", "POST"));
for (const btn of modeButtons) {
  btn.addEventListener("click", () => queueRehearsal("/api/rehearsal/mode/" + btn.dataset.rehearsalMode, "POST"));
}
for (const btn of runnerButtons) {
  btn.addEventListener("click", () => queueRehearsal("/api/rehearsal/runner/" + btn.dataset.rehearsalRunner, "POST"));
}
queueRehearsal("/api/rehearsal", "GET");

const packsControls = Array.from(document.querySelectorAll("[data-packs-action]"));
let packsSessionId = "";
function paintPacks(run) {
  const status = run.status;
  const busy = status === "Running";
  el("packs-open").disabled = busy;
  el("packs-open").textContent = run.session_open ? "Restart pair" : "Open Packs";
  packsSessionId = run.session_id || "";
  for (const button of packsControls) {
    const act = button.dataset.packsAction;
    let disabled = busy || !run.session_open;
    if (!disabled && act === "prev_page") disabled = (run.page || 0) <= 0;
    if (!disabled && act === "next_page") disabled = ((run.page || 0) + 1) * 4 >= (run.total_packs || 0);
    button.disabled = disabled;
  }
  el("packs-transport").hidden = !run.session_open;
  el("packs-transport").textContent = `Last Rhythm report: ${run.transport_state || "Unknown"} · Control via ${run.transport_source || "external MIDI"}`;
  const proj = run.saved_project;
  el("packs-project").hidden = !proj;
  const pb = run.playback;
  const projLabel = pb && pb.verified ? "verified" : "active unverified";
  el("packs-project").textContent = proj ? `Saved project (${projLabel}): Pack ${proj.pack + 1}, Slot ${proj.slot + 1} · ${proj.name} (${proj.size} bytes)` : "";
  el("packs-playback").hidden = !pb;
  el("packs-playback").textContent = pb ? `Transport: ${pb.transport_passes}/${pb.passes} passes · note-ons ${pb.note_ons_per_pass.join("/")} · clocks ${pb.clocks_per_pass.join("/")} · ${pb.verified ? "pattern verified" : "unverified"}` : "";
  el("packs-result").textContent = run.detail ? status + " · " + run.detail : status;
  const frame = el("packs-frame");
  if (run.capture) {
    const path = "/api/packs/lcd/" + run.id + ".png";
    if (frame.getAttribute("src") !== path) frame.src = path;
  } else frame.removeAttribute("src");
  el("packs-figure").hidden = !run.capture;

  const packs = run.packs || [];
  el("packs-directory").replaceChildren(...packs.map(pack => {
    const item = document.createElement("li");
    item.textContent = `Pad ${pack.slot + 1} · ${pack.name}` + (pack.slot === run.active_slot ? " · active" : "");
    return item;
  }));
  el("packs-directory").hidden = !packs.length;
  const trace = run.trace || [];
  el("packs-exchange").hidden = !trace.length;
  el("packs-trace").textContent = trace.map(event => event.source + "  " + event.data).join("\n");
}

async function updatePacks(action = "") {
  const path = action === "open" ? "open" : action ? packsSessionId + "/" + action : "status";
  el("packs-open").disabled = true;
  for (const button of packsControls) button.disabled = true;
  try {
    let response = await fetch("/api/packs/" + path,
      {method: action ? "POST" : "GET", cache: "no-store"});
    if (response.status === 409) response = await fetch("/api/packs/status", {cache: "no-store"});
    if (!response.ok) throw new Error("The paired runner is unavailable.");
    const run = await response.json();
    paintPacks(run);
    if (run.status === "Running") setTimeout(updatePacks, 700);
  } catch {
    paintPacks({status: "Unavailable", detail: "Check the local Firmware Bench connection."});
  }
}
el("packs-open").addEventListener("click", () => updatePacks("open"));
for (const button of packsControls) {
  button.addEventListener("click", () => updatePacks(button.dataset.packsAction));
}
updatePacks();
