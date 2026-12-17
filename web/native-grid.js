import {bindHeldButton} from "./rhythm-gestures.js";

// The stock pack picker belongs to the host. Inside Buddy Grid the same panel
// layout sends edges to the Thumb image and displays its framebuffer.
export function nativeGrid({pack, project, openPacks, openEffects, openTrackTwoPicker, closeTrackTwoPicker, transport, unlock, receive, saveProject, reloadProject}) {
  const original = document.querySelector(".rhythm-case");
  const panel = original.cloneNode(true);
  const find = id => panel.querySelector("#" + id);
  const buttons = new Map();
  const numbers = [...find("bank").children];
  const pads = [...find("grid").children];
  numbers.forEach((button, index) => buttons.set(button, [2, index]));
  pads.forEach((button, index) => buttons.set(button, [1, index]));
  for (const [name, index] of Object.entries({sampleKey:8, seqView:9, patternsKey:13, recordOrgan:16, play:17, first:19, second:20, panelSave:25})) {
    buttons.set(find(name), [2, index]);
  }
  const sample = find("sampleKey"), note = find("seqView"), trackTwo = numbers[1];
  const play = find("play"), projects = find("projects"), shift = find("shiftKey");
  const sampleRec = find("sampleRecKey");
  const hostSampleRec = original.querySelector("#sampleRecKey");
  const record = find("recordOrgan"), fx = find("fxView");
  record.setAttribute("aria-label","Record");
  const info = document.createElement("output");
  const recall = document.createElement("button");
  recall.type = "button";
  recall.hidden = true;
  info.style.cssText = "display:block;margin:.6em 0;font:14px monospace";
  panel.append(info);
  for (const node of panel.querySelectorAll("[id]")) node.removeAttribute("id");
  panel.id = "nativeGrid";
  panel.setAttribute("aria-label", "Buddy Grid module");
  panel.querySelectorAll("input, button").forEach(node => {
    node.disabled = !buttons.has(node) && node !== projects && node !== shift && node !== sampleRec;
  });
  panel.append(recall);
  let shiftHeld = false;
  function setShift(active) { shiftHeld = active; shift.setAttribute("aria-pressed", String(active)); }
  bindHeldButton(shift, {press:()=>setShift(true), release:()=>setShift(false)});
  projects.title = "Shift + Projects opens Packs";
  projects.onclick = e => {
    openPacks(shiftHeld || e.shiftKey ? "packs" : "projects");
    setShift(false);
  };
  fx.onclick = e => openEffects(shiftHeld || e.shiftKey);
  numbers.forEach((button,i) => button.setAttribute("aria-label", "Number " + (i+1)));
  pads.forEach((button,i) => button.setAttribute("aria-label", "Row " + (1+Math.floor(i/8)) + " pad " + (1+i%8)));
  original.before(panel);
  original.hidden = true;
  const endpoint = "/api/simulator/native-grid?" + new URLSearchParams({pack, project});
  let token = "", generation = 0, chain = Promise.resolve(), waiting = 0;
  let description = "Drum Kit", failed = false, exited = false;
  let buddyPlaySlot = false;
  let sampleHeld = false, trackTwoHold = null, cancelNumberTwo;
  function clearTrackTwoHold() {
    if (trackTwoHold) clearTimeout(trackTwoHold.timer);
    trackTwoHold = null;
  }
  function cancelTrackTwoHold() {
    clearTrackTwoHold();
    cancelNumberTwo?.();
  }
  function maybeOpenTrackTwo(hold) {
    if (trackTwoHold !== hold || !hold.elapsed || !hold.confirmed || !token ||
        failed || exited || panel.hidden || document.hidden || record.getAttribute("aria-pressed")==="true") return;
    clearTrackTwoHold();
    openTrackTwoPicker();
  }
  window.addEventListener("blur", cancelTrackTwoHold);
  document.addEventListener("visibilitychange", () => { if (document.hidden) cancelTrackTwoHold(); });
  let returnedToHost = false, pickerOpen = false;
  function showPanel() {
    original.hidden = !returnedToHost && !pickerOpen;
    panel.hidden = !original.hidden;
  }
  sampleRec.title = "Sample Rec edits a Buddy Play take; Shift + Sample Rec leaves Buddy Grid";
  sampleRec.onclick = e => {
    if (shiftHeld || e.shiftKey) {
      setShift(false);
      cancelTrackTwoHold();
      closeTrackTwoPicker();
      // The host owns the modifier chord; Projects is the guest's non-saving exit.
      command({kind:"panel", group:2, index:26, value:1});
    } else if (!hostSampleRec.disabled) {
      hostSampleRec.click();
    }
  };
  async function finishSave() {
    const current = generation;
    recall.hidden = true;
    info.textContent = "Saving " + project + "…";
    const revision = await saveProject();
    if (current !== generation) return;
    if (revision) {
      info.textContent = "Saved " + project + " · revision " + revision;
      recall.textContent = "Reload " + project;
      recall.onclick = reloadProject;
    } else {
      info.textContent = "Save incomplete · " + document.getElementById("status").textContent;
      recall.textContent = "Retry Save";
      recall.onclick = finishSave;
    }
    recall.hidden = false;
  }
  async function request(command, keepalive=false) {
    const res = await fetch(endpoint, {method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify(command), keepalive});
    const data = await res.json();
    if (!res.ok) throw Error(data.error || "Module request failed");
    return data;
  }
  function fail(error) {
    failed = true;
    cancelTrackTwoHold();
    closeTrackTwoPicker();
    fx.disabled = true;
    for (const button of buttons.keys()) button.disabled = true;
    info.textContent = "Buddy Grid unavailable · " + (error.message || "Could not load the saved project");
  }
  function paint(state) {
    panel.dataset.frame = state.frame;
    panel.dataset.image = state.image;
    panel.dataset.pulse = state.pulse;
    panel.dataset.running = state.running;
    play.setAttribute("aria-label", state.running ? "Stop" : "Play");
    play.textContent = state.running ? "■" : "▶";
    numbers.forEach((button,i) => {
      const level = state.numbers[i];
      button.style.color = "rgb("+[level,level,level].join(",")+")";
      button.setAttribute("aria-pressed", String(level > 127));
    });
    pads.forEach((button,i) => {
      const rgb = state.pads[i];
      button.style.background = "rgb("+rgb.join(",")+")";
      button.style.outline = "none";
      button.style.boxShadow = "none";
      button.setAttribute("aria-pressed", String(rgb.some(Boolean)));
    });
    for (const message of state.midi) {
      if ((message & 0xffff) === 0x77af) buddyPlaySlot = (message >>> 16) === 15;
    }
    record.disabled = !buddyPlaySlot;
    const selected = receive(state);
    if (selected) description = selected;
    info.textContent = pack + " · " + project + " · " + description;
    if (state.exited) {
      exited = true;
      cancelTrackTwoHold();
      closeTrackTwoPicker();
      fx.disabled = true;
      for (const button of buttons.keys()) button.disabled = button !== play;
      if (state.midi.includes(0x014baf)) {
        finishSave();
      } else {
        close();
        returnedToHost = true;
        showPanel();
        original.querySelector("#sampleKey").focus();
      }
    }
  }
  function command(cmd, onResponse) {
    if (!token || failed || exited) return;
    const current = generation, session = token;
    waiting++;
    chain = chain.then(async () => {
      if (current !== generation || failed || exited) return;
      const state = await request({...cmd, session});
      if (current === generation) {
        paint(state);
        if (current === generation && !exited) onResponse?.(state);
      }
    }).catch(error => { if (current === generation) fail(error); }).finally(() => waiting--);
  }
  for (const [button, [group,index]] of buttons) {
    button.disabled = true;
    let sentTrackTwoDown = false;
    const cancel = bindHeldButton(button, {
      press() {
        if (!token || failed || exited) return;
        clearTrackTwoHold();
        if (button === trackTwo && record.getAttribute("aria-pressed")==="true") return;
        if (button === sample || button === note) closeTrackTwoPicker();
        if (button === sample) sampleHeld = true;
        let hold = null;
        if (button === trackTwo && !sampleHeld && !panel.hidden) {
          hold = trackTwoHold = {elapsed:false, confirmed:false};
          hold.timer = setTimeout(() => { hold.elapsed = true; maybeOpenTrackTwo(hold); }, 500);
        }
        if (button === trackTwo) sentTrackTwoDown = true;
        unlock();
        command({kind:"panel", group, index, value:group === 1 ? 446 : 1}, hold && (state => {
          // Only this Number 2 down response can establish Sample focus.
          // Note paging emits a different 0x5d value; held pads can suppress both messages.
          if (trackTwoHold !== hold || !state.midi.includes(0x015daf) || !state.midi.includes(0x0977af)) return;
          hold.confirmed = true;
          maybeOpenTrackTwo(hold);
        }));
        if (button === play) transport();
      },
      release(cancelled) {
        if (button === sample) sampleHeld = false;
        if (button === trackTwo) {
          clearTrackTwoHold();
          if (cancelled) closeTrackTwoPicker();
          if (!sentTrackTwoDown) return;
          sentTrackTwoDown = false;
        }
        command({kind:"panel", group, index, value:0});
      }
    });
    if (button === trackTwo) cancelNumberTwo = cancel;
  }
  const poll = setInterval(() => {
    if (token && !waiting && !document.hidden) command({kind:"frame"});
  }, 200);
  function close() {
    generation++;
    const session = token;
    token = "";
    cancelTrackTwoHold();
    sampleHeld = false;
    closeTrackTwoPicker();
    if (session) request({kind:"close", session}, true).catch(()=>{});
  }
  window.addEventListener("pagehide", () => {clearInterval(poll); close();}, {once:true});
  info.textContent = "Loading Buddy Grid…";
  return {
    command,
    ownsSelection() { return !exited; },
    cancelTrackTwoHold,
    selectSlot(slot) {
      if (!token || failed || panel.hidden) return "Buddy Grid is not ready.";
      if (record.getAttribute("aria-pressed")==="true") return "Finish recording before changing Buddy slots.";
      if (!Number.isInteger(slot) || slot < 0 || slot >= numbers.length) return "Choose a valid Buddy slot.";
      cancelTrackTwoHold();
      // Queue the same input edges as the simulated panel. Only the guest's
      // selection reply changes the shared engine and hardware-style LEDs.
      for (const [index,value] of [[8,1],[8,0],[slot,1],[slot,0]]) {
        command({kind:"panel",group:2,index,value});
      }
      return null;
    },
    fail,
    recording(active) {
      record.setAttribute("aria-pressed", String(active));
      if (active && trackTwoHold) cancelTrackTwoHold();
    },
    hostTransport(running) {
      if (!exited) return;
      panel.dataset.running = running;
      play.setAttribute("aria-label", running ? "Stop" : "Play");
      play.textContent = running ? "■" : "▶";
    },
    picker(active) {
      if (active && !pickerOpen) {
        pickerOpen = true;
        cancelTrackTwoHold();
        closeTrackTwoPicker();
      }
      pickerOpen = active;
      showPanel();
    },
    async open(revision) {
      close();
      const current = generation;
      failed = false;
      exited = false;
      returnedToHost = false;
      showPanel();
      buddyPlaySlot = false;
      recall.hidden = true;
      try {
        const state = await request({kind:"open", revision});
        if (current !== generation) {request({kind:"close",session:state.session}).catch(()=>{}); return;}
        token = state.session;
        fx.disabled = false;
        description = "Drum Kit";
        paint(state);
        for (const button of buttons.keys()) button.disabled = button === record && !buddyPlaySlot;
      } catch(error) { if (current === generation) fail(error); throw error; }
    }
  };
}
