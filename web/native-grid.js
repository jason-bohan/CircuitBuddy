import {bindHeldButton} from "./rhythm-gestures.js";

// The stock pack picker belongs to the host. Inside Buddy Grid the same panel
// layout sends edges to the Thumb image and displays its framebuffer.
export function nativeGrid({pack, project, openPacks, openEffects, openGridFx, notify, applyStart, openTrackTwoPicker, closeTrackTwoPicker, resetTrackTwo, toggleBassRecord, transport, unlock, receive, saveProject, reloadProject}) {
  const original = document.querySelector(".rhythm-case");
  const panel = original.cloneNode(true);
  const find = id => panel.querySelector("#" + id);
  const buttons = new Map();
  const numbers = [...find("bank").children];
  const pads = [...find("grid").children];
  numbers.forEach((button, index) => buttons.set(button, [2, index]));
  pads.forEach((button, index) => buttons.set(button, [1, index]));
  for (const [name, index] of Object.entries({sampleKey:8, seqView:9, patternsKey:13, mixerKey:14, recordOrgan:16, play:17, first:19, second:20, panelSave:25})) {
    buttons.set(find(name), [2, index]);
  }
  const sample = find("sampleKey"), note = find("seqView"), mixer = find("mixerKey"), trackTwo = numbers[1];
  const startDial = find("macros").querySelectorAll(".dial:not(.global-knob)")[1];
  const startInput = startDial.querySelector("input"), startPointer = startDial.querySelector("i");
  startDial.querySelector("span").textContent = "2 Start";
  startInput.setAttribute("aria-label", "Start");
  startInput.min = 0; startInput.max = 127;
  const lengthDial = find("macros").querySelectorAll(".dial:not(.global-knob)")[3];
  const lengthInput = lengthDial.querySelector("input"), lengthPointer = lengthDial.querySelector("i");
  lengthDial.querySelector("span").textContent = "4 Length";
  lengthInput.setAttribute("aria-label", "Length");
  lengthInput.min = 0; lengthInput.max = 127; lengthInput.step = 1;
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
    const supported = buttons.has(node) || node === projects || node === shift || node === sampleRec;
    node.disabled = !supported;
    if (!supported && node !== fx) {
      node.dataset.unimplemented = "true";
      node.title = "Not implemented in Buddy Grid";
      if (node.tagName === "INPUT" && node !== startInput) {
        node.setAttribute("aria-valuetext", "Not implemented in Buddy Grid");
      }
    }
  });
  panel.append(recall);
  let shiftHeld = false;
  function setShift(active) {
    if (shiftHeld !== active) {startEpoch++; lengthEpoch++;}
    shiftHeld = active; shift.setAttribute("aria-pressed", String(active)); paintStart(); paintLength();
  }
  bindHeldButton(shift, {press:()=>setShift(true), release:()=>setShift(false)});
  projects.title = "Shift + Projects opens Packs";
  projects.onclick = e => {
    openPacks(shiftHeld || e.shiftKey ? "packs" : "projects");
    setShift(false);
  };
  fx.onclick = e => {
    const shifted = shiftHeld || e.shiftKey;
    afterPanelInput(() => openEffects(shifted));
  };
  numbers.forEach((button,i) => button.setAttribute("aria-label", "Number " + (i+1)));
  pads.forEach((button,i) => button.setAttribute("aria-label", "Row " + (1+Math.floor(i/8)) + " pad " + (1+i%8)));
  original.before(panel);
  original.hidden = true;
  const endpoint = "/api/simulator/native-grid?" + new URLSearchParams({pack, project});
  let token = "", generation = 0, chain = Promise.resolve(), waiting = 0;
  let description = "Drum Kit", failed = false, exited = false;
  let buddyPlaySlot = false, trackTwoEngine = "WTS";
  const canRecord = () => buddyPlaySlot || (guestSlot === 9 && trackTwoEngine === "Bass");
  let sampleHeld = false, trackTwoHold = null, cancelNumberTwo;
  let startRoute = null, startEpoch = 0, guestSlot = null, startSample = false;
  let guestSampleHeld = false, sampleChord = false, pendingPanelInputs = 0, dragStart = null;
  const heldPads = new Set(), heldPanelKeys = new Set();
  let lengthRoll = false, lengthEpoch = 0, pendingLengthInputs = 0, dragLength = null;
  function lengthReady() {
    return token && !failed && !exited && !panel.hidden && !document.hidden && !shiftHeld &&
      lengthRoll && guestSlot === 9 && trackTwoEngine === "WTS" && !pendingLengthInputs &&
      !heldPanelKeys.size && heldPads.size === 1 && record.getAttribute("aria-pressed") !== "true";
  }
  function paintLength() {
    const ready = lengthReady();
    lengthInput.disabled = !ready;
    lengthInput.value = 64;
    lengthInput.setAttribute("aria-valuetext", ready ? "Relative Length of held WTS note" : "Hold one WTS Note pad");
    lengthInput.title = ready ? "Relative Length detent" : "Length requires a confirmed WTS roll and one held pad";
    if (ready) delete lengthInput.dataset.unimplemented;
    else lengthInput.dataset.unimplemented = "true";
    lengthPointer.style.transform = "rotate(0deg)";
  }
  function invalidateLength(reset = false) {
    lengthEpoch++;
    if (reset) lengthRoll = false;
    paintLength();
  }
  function turnLength(delta, epoch) {
    const pad = heldPads.values().next().value;
    const current = () => lengthEpoch === epoch && lengthReady() && heldPads.has(pad);
    if (!Number.isInteger(delta) || !delta || Math.abs(delta) > 16 || !current()) return;
    command({kind:"panel", group:5, index:3, value:delta}, undefined, current);
  }
  lengthInput.oninput = () => {
    const delta = Number(lengthInput.value) - 64;
    turnLength(Math.max(-16, Math.min(16, delta)), lengthEpoch);
    paintLength();
  };
  lengthPointer.style.touchAction = "none";
  lengthPointer.onpointerdown = e => {
    if (e.button !== 0 || e.shiftKey || dragLength || !lengthReady()) return;
    e.preventDefault(); lengthPointer.setPointerCapture(e.pointerId);
    dragLength = {id:e.pointerId, y:e.clientY, epoch:lengthEpoch};
  };
  lengthPointer.onpointermove = e => {
    if (dragLength?.id !== e.pointerId || dragLength.epoch !== lengthEpoch) return;
    const delta = Math.max(-16, Math.min(16, Math.trunc(dragLength.y - e.clientY)));
    if (delta) {dragLength.y -= delta; turnLength(delta, dragLength.epoch);}
  };
  lengthPointer.onpointerup = lengthPointer.onpointercancel = lengthPointer.onlostpointercapture = e => {
    if (dragLength?.id === e.pointerId) dragLength = null;
  };
  function startReady() {
    return token && !failed && !exited && !panel.hidden && !document.hidden && !shiftHeld &&
      startSample && !pendingPanelInputs && !heldPads.size && record.getAttribute("aria-pressed")!=="true" &&
      startRoute?.slot === guestSlot;
  }
  function paintStart() {
    const ready = startReady(), value = ready ? startRoute.value : 0;
    startInput.disabled = !ready;
    startInput.value = value;
    startInput.setAttribute("aria-valuetext", ready ? startRoute.label + " " + value : "Unavailable in this view");
    startPointer.style.transform = "rotate(" + (-125 + 250*value/127) + "deg)";
  }
  function turnStart(delta, epoch) {
    const slot = startRoute?.slot;
    const current = () => startEpoch === epoch && startReady() && startRoute.slot === slot;
    if (!Number.isInteger(delta) || !delta || Math.abs(delta) > 16 || !current()) return;
    command({kind:"panel", group:5, index:1, value:delta}, state => {
      // Route only the Start reply from this exact command, after applying guest focus.
      const replies = state.midi.filter(word => (word & 0xffff) === 0x6faf);
      const confirmed = (replies[0] >>> 16) - 64;
      if (current() && replies.length === 1 && confirmed === delta) applyStart(slot, confirmed);
    }, current);
  }
  startInput.oninput = () => {
    const delta = Number(startInput.value) - (startRoute?.value ?? 0);
    turnStart(Math.max(-16, Math.min(16, delta)), startEpoch);
    paintStart();
  };
  startPointer.style.touchAction = "none";
  startPointer.onpointerdown = e => {
    if (e.button !== 0 || e.shiftKey || dragStart || !startReady()) return;
    e.preventDefault(); startPointer.setPointerCapture(e.pointerId);
    dragStart = {id:e.pointerId, y:e.clientY, epoch:startEpoch};
  };
  startPointer.onpointermove = e => {
    if (dragStart?.id !== e.pointerId || dragStart.epoch !== startEpoch) return;
    const delta = Math.max(-16, Math.min(16, Math.trunc(dragStart.y - e.clientY)));
    if (delta) { dragStart.y -= delta; turnStart(delta, dragStart.epoch); }
  };
  startPointer.onpointerup = startPointer.onpointercancel = startPointer.onlostpointercapture = e => {
    if (dragStart?.id === e.pointerId) dragStart = null;
  };
  function invalidateStart() {
    startEpoch++;
    paintStart();
  }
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
  window.addEventListener("blur", () => { cancelTrackTwoHold(); invalidateStart(); invalidateLength(true); });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {cancelTrackTwoHold(); invalidateLength(true);}
    else invalidateLength();
    invalidateStart();
  });
  let returnedToHost = false, pickerOpen = false, gridFxOpen = false;
  function showPanel() {
    original.hidden = !returnedToHost && !pickerOpen && !gridFxOpen;
    panel.hidden = !original.hidden;
    if (panel.hidden) invalidateLength(true); else paintLength();
    paintStart();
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
    clearInterval(poll);
    resetTrackTwo();
    invalidateStart(); invalidateLength(true);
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
      if ((message & 0xffff) === 0x77af) {
        const slot = message >>> 16;
        if (guestSlot !== slot) {startEpoch++; lengthEpoch++; if (slot !== 9) lengthRoll = false;}
        guestSlot = slot;
        buddyPlaySlot = slot === 15;
      }
    }
    record.disabled = !canRecord();
    const selected = receive(state);
    if (selected) description = selected;
    info.textContent = pack + " · " + project + " · " + description;
    if (state.exited) {
      exited = true;
      resetTrackTwo();
      invalidateStart(); invalidateLength(true);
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
    paintStart(); paintLength();
  }
  // Let earlier panel edges settle before looking up the target of a host-side control.
  function afterPanelInput(action) {
    const current = generation;
    function apply() {
      if (current === generation && token && !failed && !exited && !panel.hidden) action();
    }
    if (pendingPanelInputs) chain.then(apply);
    else apply();
  }
  function command(cmd, onResponse, stillCurrent) {
    if (!token || failed || exited) return;
    const current = generation, session = token;
    const panelContext = cmd.kind === "panel" && (cmd.group === 1 ||
      (cmd.group === 2 && (cmd.index < 10 || [14,16,25,26].includes(cmd.index))));
    const lengthContext = cmd.kind === "panel" && (cmd.group === 1 || cmd.group === 2);
    if (lengthContext) {
      pendingLengthInputs++;
      if (cmd.group === 2) {
        if (cmd.value) heldPanelKeys.add(cmd.index); else heldPanelKeys.delete(cmd.index);
      }
    }
    if (panelContext) {
      pendingPanelInputs++;
      if (cmd.group === 1) {
        if (cmd.value) heldPads.add(cmd.index); else heldPads.delete(cmd.index);
      }
      invalidateStart();
    }
    if (lengthContext) invalidateLength();
    waiting++;
    chain = chain.then(async () => {
      if (current !== generation || failed || exited || (stillCurrent && !stillCurrent())) return;
      const state = await request({...cmd, session});
      if (current === generation) {
        if (cmd.kind === "panel" && cmd.group === 2) {
          if (cmd.index === 8 && cmd.value) {
            guestSampleHeld = true; sampleChord = false; startSample = false; lengthRoll = false;
          } else if (cmd.index === 8) {
            startSample = guestSampleHeld && !sampleChord;
            guestSampleHeld = false;
          } else if (cmd.index === 9 && cmd.value) {
            startSample = false;
          } else if (cmd.index < 8 && cmd.value && guestSampleHeld) {
            sampleChord = true;
            // The pinned guest confirms the numbered WTS selection and begins
            // its roll snapshot. Never infer a roll from local button pose.
            lengthRoll = cmd.index === 1 && state.midi.includes(0x015daf) &&
              state.midi.includes(0x0977af) && state.midi.includes(0x6bad);
          }
        }
        paint(state);
        if (current === generation && !exited) onResponse?.(state);
      }
    }).catch(error => { if (current === generation) fail(error); }).finally(() => {
      waiting--;
      if (current === generation && panelContext) { pendingPanelInputs--; paintStart(); }
      if (current === generation && lengthContext) {pendingLengthInputs--; paintLength();}
    });
  }
  const shiftBlockedLabels = new Map([
    [sample, "Sample Mode"],
    [note, "Expand"],
    [find("patternsKey"), "View Lock"],
    [record, "Rec Quantise"],
    [find("panelSave"), "Setup"],
  ]);
  for (const [button, [group,index]] of buttons) {
    button.disabled = true;
    let sentTrackTwoDown = false, mixerUsesShift = false, shiftBlocked = false;
    const cancel = bindHeldButton(button, {
      press(e) {
        if (!token || failed || exited) return;
        clearTrackTwoHold();
        const shifted = shiftHeld || Boolean(e?.shiftKey);
        if (button === mixer && shifted) {
          mixerUsesShift = true;
          setShift(false);
          afterPanelInput(() => openGridFx?.());
          return;
        }
        if (shifted && shiftBlockedLabels.has(button)) {
          shiftBlocked = true;
          setShift(false);
          notify?.(shiftBlockedLabels.get(button) + " is not implemented in Buddy Grid.");
          return;
        }
        if (button === trackTwo && record.getAttribute("aria-pressed")==="true") return;
        if (button === sample || button === note || (numbers.includes(button) && button !== trackTwo)) closeTrackTwoPicker();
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
        if (mixerUsesShift) { mixerUsesShift = false; return; }
        if (shiftBlocked) { shiftBlocked = false; return; }
        if (button === sample) sampleHeld = false;
        if (button === trackTwo) {
          clearTrackTwoHold();
          if (cancelled) closeTrackTwoPicker();
          if (!sentTrackTwoDown) return;
          sentTrackTwoDown = false;
        }
        if (button === record && !cancelled && guestSlot === 9 && trackTwoEngine === "Bass") {
          toggleBassRecord?.();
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
    clearInterval(poll);
    const session = token;
    token = "";
    guestSlot = null; startSample = guestSampleHeld = sampleChord = false;
    pendingPanelInputs = 0; heldPads.clear(); pendingLengthInputs = 0; heldPanelKeys.clear();
    invalidateStart(); invalidateLength(true);
    cancelTrackTwoHold();
    sampleHeld = false;
    closeTrackTwoPicker();
    if (session) request({kind:"close", session}, true).catch(()=>{});
  }
  window.addEventListener("pagehide", () => {clearInterval(poll); close();}, {once:true});
  info.textContent = "Loading Buddy Grid…";
  return {
    command,
    close,
    afterPanelInput,
    ownsSelection() { return !exited; },
    cancelTrackTwoHold,
    startTarget(route) {
      if (startRoute?.slot !== route?.slot) startEpoch++;
      startRoute = route;
      paintStart();
    },
    selectSlot(slot) {
      if (!token || failed || panel.hidden) return "Buddy Grid is not ready.";
      if (record.getAttribute("aria-pressed")==="true") return "Finish recording before changing Buddy slots.";
      if (!Number.isInteger(slot) || slot < 0 || slot >= numbers.length) return "Choose a valid Buddy slot.";
      cancelTrackTwoHold();
      if(slot!==1)closeTrackTwoPicker();
      // Queue the same input edges as the simulated panel. Only the guest's
      // selection reply changes the shared engine and hardware-style LEDs.
      for (const [index,value] of [[8,1],[8,0],[slot,1],[slot,0]]) {
        command({kind:"panel",group:2,index,value});
      }
      return null;
    },
    fail,
    setTrackTwoEngine(engine) {
      if (trackTwoEngine !== engine) invalidateLength(true);
      trackTwoEngine = engine;
      record.disabled = !canRecord(); paintLength();
    },
    recording(active) {
      record.setAttribute("aria-pressed", String(active));
      if (active && trackTwoHold) cancelTrackTwoHold();
      if (active) invalidateLength();
      paintStart(); paintLength();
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
    gridFx(active) {
      const next = Boolean(active);
      if (next && !gridFxOpen) {
        cancelTrackTwoHold();
        closeTrackTwoPicker();
      }
      if (gridFxOpen === next) return;
      gridFxOpen = next;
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
        for (const button of buttons.keys()) button.disabled = button === record && !canRecord();
      } catch(error) { if (current === generation) fail(error); throw error; }
    }
  };
}
