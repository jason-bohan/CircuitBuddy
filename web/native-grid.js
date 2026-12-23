import {bindHeldButton} from "./rhythm-gestures.js";

// The stock pack picker belongs to the host. Inside Buddy Grid the same panel
// layout sends edges to the Thumb image and displays its framebuffer.
export function nativeGrid({pack, project, openPacks, openEffects, openGridFx, notify, applyStart, openTrackTwoPicker, closeTrackTwoPicker, resetTrackTwo, toggleBassRecord, resetSection, cueAvailability, wtsAvailability, transport, unlock, receive, saveProject, reloadProject}) {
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
  const patterns = find("patternsKey");
  const pitchDial = find("macros").querySelectorAll(".dial:not(.global-knob)")[0];
  const pitchInput = pitchDial.querySelector("input"), pitchPointer = pitchDial.querySelector("i");
  pitchInput.min = 0; pitchInput.max = 127; pitchInput.step = 1;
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
  const kitShapes = [ [4,"Drive"], [6,"Cutoff"] ].map(([index,label])=>{
    const dial=find("macros").querySelectorAll(".dial:not(.global-knob)")[index];
    const input=dial.querySelector("input"),pointer=dial.querySelector("i");
    dial.querySelector("span").textContent=(index+1)+" "+label;
    input.setAttribute("aria-label",label);input.min=0;input.max=127;input.step=1;
    return {index,label,input,pointer};
  });
  const play = find("play"), projects = find("projects"), shift = find("shiftKey");
  const sampleRec = find("sampleRecKey");
  const hostSampleRec = original.querySelector("#sampleRecKey");
  const record = find("recordOrgan"), fx = find("fxView");
  record.setAttribute("aria-label","Record");
  const info = document.createElement("output");
  const followStatus = document.createElement("output");
  followStatus.style.font="12px monospace";
  followStatus.hidden=true;
  const recall = document.createElement("button");
  recall.type = "button";
  recall.hidden = true;
  info.style.cssText = "display:block;margin:.6em 0;font:14px monospace";
  panel.append(followStatus);
  panel.append(info);
  for (const node of panel.querySelectorAll("[id]")) node.removeAttribute("id");
  followStatus.id="nativeFollowStatus";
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
    if (shiftHeld !== active) {startEpoch++; rollEpoch++;}
    shiftHeld = active; shift.setAttribute("aria-pressed", String(active)); paintStart(); paintRollMacros();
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
  let wtsRoll = false, rollEpoch = 0, pendingRollInputs = 0, guestHeldPads = [], guestLockPads = [];
  function canCueSection() {
    return Boolean(token&&!failed&&!exited&&!panel.hidden&&!document.hidden&&!shiftHeld&&
      panel.dataset.running==="true"&&!pendingRollInputs&&!heldPanelKeys.size&&!heldPads.size);
  }
  function rollReady() {
    return token && !failed && !exited && !panel.hidden && !document.hidden && !shiftHeld &&
      wtsRoll && guestSlot === 9 && trackTwoEngine === "WTS" && !pendingRollInputs &&
      !heldPanelKeys.size && heldPads.size === 1 && guestHeldPads.length === 1 &&
      heldPads.has(guestHeldPads[0]) && record.getAttribute("aria-pressed") !== "true";
  }
  function paintRelative(input, pointer, ready, label) {
    input.disabled = !ready;
    input.value = 64;
    input.setAttribute("aria-valuetext", ready ? "Relative " + label + " of held WTS note" : "Hold one WTS Note pad");
    input.title = ready ? "Relative " + label + " detent" : label + " requires a confirmed WTS roll and one held pad";
    if (ready) delete input.dataset.unimplemented;
    else input.dataset.unimplemented = "true";
    pointer.style.transform = "rotate(0deg)";
  }
  function paintRollMacros() {
    const ready = rollReady();
    pitchDial.querySelector("span").textContent = wtsRoll ? "1 Pitch" : "1 Tune";
    pitchInput.setAttribute("aria-label", wtsRoll ? "Pitch" : "Tune");
    paintRelative(pitchInput, pitchPointer, ready, "Pitch");
    paintRelative(lengthInput, lengthPointer, ready, "Length");
    paintStart();
    cueAvailability?.();
    wtsAvailability?.();
  }
  function invalidateRoll(reset = false) {
    rollEpoch++;
    if (reset) wtsRoll = false;
    paintRollMacros();
  }
  function turnRollMacro(index, delta, epoch) {
    const pad = heldPads.values().next().value;
    const current = () => rollEpoch === epoch && rollReady() && heldPads.has(pad);
    if (!Number.isInteger(delta) || !delta || Math.abs(delta) > 16 || !current()) return;
    // The gesture was validated against a confirmed held guest pad above.
    // Panel commands are serialized: this accepted turn belongs BEFORE any
    // later release or pad-selection edge, even if the previous HTTP reply
    // is still pending. A new gesture after release is still refused above,
    // and command() rejects a retired guest generation.
    command({kind:"panel", group:5, index, value:delta}, undefined,
      () => trackTwoEngine === "WTS");
  }
  function bindRollMacro(input, pointer, index) {
    let drag = null;
    input.oninput = () => {
      const delta = Number(input.value) - 64;
      turnRollMacro(index, Math.max(-16, Math.min(16, delta)), rollEpoch);
      paintRollMacros();
    };
    pointer.style.touchAction = "none";
    pointer.onpointerdown = e => {
      if (e.button !== 0 || e.shiftKey || drag || !rollReady()) return;
      e.preventDefault(); pointer.setPointerCapture(e.pointerId);
      drag = {id:e.pointerId, y:e.clientY, epoch:rollEpoch};
    };
    pointer.onpointermove = e => {
      if (drag?.id !== e.pointerId || drag.epoch !== rollEpoch) return;
      const delta = Math.max(-16, Math.min(16, Math.trunc(drag.y - e.clientY)));
      if (delta) {drag.y -= delta; turnRollMacro(index, delta, drag.epoch);}
    };
    pointer.onpointerup = pointer.onpointercancel = pointer.onlostpointercapture = e => {
      if (drag?.id === e.pointerId) drag = null;
    };
  }
  bindRollMacro(pitchInput, pitchPointer, 0);
  bindRollMacro(lengthInput, lengthPointer, 3);
  function startReady() {
    return token && !failed && !exited && !panel.hidden && !document.hidden && !shiftHeld &&
      startSample && !pendingPanelInputs && Boolean(heldPads.size)===Boolean(startRoute?.held) && record.getAttribute("aria-pressed")!=="true" &&
      startRoute?.slot === guestSlot;
  }
  function paintStart() {
    for(const {index,label,input,pointer} of kitShapes){
      const ready=!wtsRoll&&startReady()&&startRoute.slot===1, value=ready?startRoute.values[index]:0;
      input.disabled=!ready;
      if(ready)delete input.dataset.unimplemented;else input.dataset.unimplemented="true";
      input.title=ready?"Adjust the confirmed kit "+label:"Unavailable in this view";
      input.value=value;
      input.setAttribute("aria-valuetext",ready?startRoute.scope+" "+label+" "+value:"Unavailable in this view");
      pointer.style.transform="rotate("+(-125+250*value/127)+"deg)";
    }
    startDial.querySelector("span").textContent = wtsRoll ? "2 Velocity" : "2 Start";
    startInput.setAttribute("aria-label", wtsRoll ? "Velocity" : "Start");
    if (wtsRoll) {
      paintRelative(startInput, startPointer, rollReady(), "Velocity");
      return;
    }
    const ready = startReady(), value = ready ? startRoute.value : 0;
    startInput.disabled = !ready;
    if (ready) delete startInput.dataset.unimplemented;
    else startInput.dataset.unimplemented = "true";
    startInput.title = ready ? "Adjust the confirmed sample Start" : "Start unavailable in this view";
    startInput.value = value;
    startInput.setAttribute("aria-valuetext", ready ? startRoute.label + " " + value : "Unavailable in this view");
    startPointer.style.transform = "rotate(" + (-125 + 250*value/127) + "deg)";
  }
  function turnStart(delta, epoch, index=1) {
    const target = startRoute;
    const key = target?.key??target?.slot;
    const current = () => startEpoch === epoch && startReady() && (startRoute.key??startRoute.slot) === key &&
      (index===1||startRoute.slot===1);
    if (!Number.isInteger(delta) || !delta || Math.abs(delta) > 16 || !current()) return;
    const control=index===1?111:80+index;
    command({kind:"panel", group:5, index, value:delta}, state => {
      // Route only this exact real guest macro reply, after applying guest focus.
      const replies = state.midi.filter(word => (word & 0xffff) === ((control<<8)|0xaf));
      const confirmed = (replies[0] >>> 16) - 64;
      if (current() && replies.length === 1 && confirmed === delta) applyStart(target, confirmed, index);
    }, current);
  }
  startInput.oninput = () => {
    const delta = Number(startInput.value) - (wtsRoll ? 64 : (startRoute?.value ?? 0));
    const detent = Math.max(-16, Math.min(16, delta));
    if (wtsRoll) turnRollMacro(1, detent, rollEpoch);
    else turnStart(detent, startEpoch);
    paintStart();
  };
  startPointer.style.touchAction = "none";
  startPointer.onpointerdown = e => {
    const roll = wtsRoll;
    if (e.button !== 0 || e.shiftKey || dragStart || !(roll ? rollReady() : startReady())) return;
    e.preventDefault(); startPointer.setPointerCapture(e.pointerId);
    dragStart = {id:e.pointerId, y:e.clientY, roll, epoch:roll ? rollEpoch : startEpoch};
  };
  startPointer.onpointermove = e => {
    if (dragStart?.id !== e.pointerId || dragStart.roll !== wtsRoll ||
        dragStart.epoch !== (dragStart.roll ? rollEpoch : startEpoch)) return;
    const delta = Math.max(-16, Math.min(16, Math.trunc(dragStart.y - e.clientY)));
    if (delta) {
      dragStart.y -= delta;
      if (dragStart.roll) turnRollMacro(1, delta, dragStart.epoch);
      else turnStart(delta, dragStart.epoch);
    }
  };
  startPointer.onpointerup = startPointer.onpointercancel = startPointer.onlostpointercapture = e => {
    if (dragStart?.id === e.pointerId) dragStart = null;
  };
  for(const {index,input,pointer} of kitShapes){
    let drag=null;
    const ready=()=>!wtsRoll&&startReady()&&startRoute.slot===1;
    input.oninput=()=>{
      if(ready())turnStart(Math.max(-16,Math.min(16,Number(input.value)-startRoute.values[index])),startEpoch,index);
      paintStart();
    };
    pointer.style.touchAction="none";
    pointer.onpointerdown=e=>{
      if(e.button!==0||e.shiftKey||drag||!ready())return;
      e.preventDefault();pointer.setPointerCapture(e.pointerId);
      drag={id:e.pointerId,y:e.clientY,epoch:startEpoch};
    };
    pointer.onpointermove=e=>{
      if(drag?.id!==e.pointerId||drag.epoch!==startEpoch)return;
      const delta=Math.max(-16,Math.min(16,Math.trunc(drag.y-e.clientY)));
      if(delta){drag.y-=delta;turnStart(delta,drag.epoch,index);}
    };
    pointer.onpointerup=pointer.onpointercancel=pointer.onlostpointercapture=e=>{
      if(drag?.id===e.pointerId)drag=null;
    };
  }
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
  window.addEventListener("blur", () => {
    // A second input on our embedded FM-1 is still part of this instrument.
    // Losing the top-level window or leaving the instrument retires the hold.
    if(document.hasFocus()&&document.activeElement?.id==="fm"&&rollReady()&&guestLockPads.length===1)return;
    cancelTrackTwoHold(); invalidateStart(); invalidateRoll(true);
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {cancelTrackTwoHold(); invalidateRoll(true);}
    else invalidateRoll();
    invalidateStart();
  });
  let returnedToHost = false, pickerOpen = false, gridFxOpen = false;
  function showPanel() {
    original.hidden = !returnedToHost && !pickerOpen && !gridFxOpen;
    panel.hidden = !original.hidden;
    if (panel.hidden) invalidateRoll(true); else paintRollMacros();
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
    resetSection?.();
    clearInterval(poll);
    resetTrackTwo();
    invalidateStart(); invalidateRoll(true);
    cancelTrackTwoHold();
    closeTrackTwoPicker();
    fx.disabled = true;
    for (const button of buttons.keys()) button.disabled = true;
    clearFollowDisplay();
    info.textContent = "Buddy Grid unavailable · " + (error.message || "Could not load the saved project");
  }
  function clearFollowDisplay() {
    followStatus.hidden=true;
    patterns.removeAttribute("aria-pressed");
    patterns.removeAttribute("aria-description");
    delete patterns.dataset.patternsLed;
    delete panel.dataset.viewFollow;
    delete panel.dataset.viewPage;
    patterns.style.boxShadow="";
  }
  function paintFollow(state) {
    const page=state.viewPage+1,follow=state.viewFollow,led=state.patternsLed;
    if(typeof follow!=="boolean"||!Number.isInteger(page)||page<1||page>8||
       !Array.isArray(led)||led.length!==2||!led.every(v=>Number.isInteger(v)&&v>=0&&v<=255)){
      clearFollowDisplay();return;
    }
    panel.dataset.viewFollow=String(follow);
    panel.dataset.viewPage=String(page);
    // View Lock is pressed when following is OFF. Cue flashing can temporarily
    // override the same physical LED, so never infer Follow from brightness.
    patterns.setAttribute("aria-pressed",String(!follow));
    patterns.dataset.patternsLed=led.join(",");
    patterns.style.boxShadow="inset 0 -3px rgb(0,"+led.join(",")+")";
    followStatus.hidden=false;
    followStatus.textContent=(follow?"Following":"View locked")+" · page "+page+
      (state.cue?.pending?" · "+state.cue.pending+" queued":"");
    patterns.setAttribute("aria-description",followStatus.textContent);
  }
  function paint(state) {
    paintFollow(state);
    guestHeldPads = state.wtsHeldPads ?? [];
    guestLockPads = state.wtsLockPads ?? [];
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
        if (guestSlot !== slot) {startEpoch++; rollEpoch++; if (slot !== 9) wtsRoll = false;}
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
      clearFollowDisplay();
      resetTrackTwo();
      invalidateStart(); invalidateRoll(true);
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
    paintStart(); paintRollMacros();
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
    const rollContext = cmd.kind === "panel" && (cmd.group === 1 || cmd.group === 2);
    if (rollContext) {
      pendingRollInputs++;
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
    if (rollContext) invalidateRoll();
    waiting++;
    chain = chain.then(async () => {
      if (current !== generation || failed || exited || (stillCurrent && !stillCurrent())) return;
      const state = await request({...cmd, session});
      if (current === generation) {
        if (cmd.kind === "panel" && cmd.group === 2) {
          if (cmd.index === 8 && cmd.value) {
            guestSampleHeld = true; sampleChord = false; startSample = false; wtsRoll = false;
          } else if (cmd.index === 8) {
            startSample = guestSampleHeld && !sampleChord;
            guestSampleHeld = false;
          } else if (cmd.index === 9 && cmd.value) {
            startSample = false;
          } else if (cmd.index < 8 && cmd.value && guestSampleHeld) {
            sampleChord = true;
            // The pinned guest confirms the numbered WTS selection and begins
            // its roll snapshot. Never infer a roll from local button pose.
            wtsRoll = cmd.index === 1 && state.midi.includes(0x015daf) &&
              state.midi.includes(0x0977af) && state.midi.includes(0x6bad);
          }
        }
        paint(state);
        if (current === generation && !exited) onResponse?.(state);
      }
    }).catch(error => { if (current === generation) fail(error); }).finally(() => {
      waiting--;
      if (current === generation && panelContext) { pendingPanelInputs--; paintStart(); }
      if (current === generation && rollContext) {pendingRollInputs--; paintRollMacros();}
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
  let poll=null;
  function startPoll(){
    clearInterval(poll);
    poll=setInterval(()=>{
      if(token&&!waiting&&!document.hidden)command({kind:"frame"});
    },200);
  }
  function close() {
    generation++;
    clearFollowDisplay();
    resetSection?.();
    clearInterval(poll);
    const session = token;
    token = "";
    guestSlot = null; startSample = guestSampleHeld = sampleChord = false;
    pendingPanelInputs = 0; heldPads.clear(); pendingRollInputs = 0; heldPanelKeys.clear(); guestHeldPads = []; guestLockPads = [];
    invalidateStart(); invalidateRoll(true);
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
    heldWtsNote() { return Boolean(rollReady()&&guestLockPads.length===1&&heldPads.has(guestLockPads[0])); },
    canCueSection,
    cueSection(index) {
      if (!canCueSection() || ![0, 1].includes(index)) return false;
      // A single accessible button submits the same physical chord, not an
      // independent browser cue. The guest confirmation owns all display/audio.
      for (const [group,pad,value] of [[2,13,1],[1,index,446],[1,index,0],[2,13,0]])
        command({kind:"panel",group,index:pad,value});
      return true;
    },
    cancelTrackTwoHold,
    startTarget(route) {
      if ((startRoute?.key??startRoute?.slot) !== (route?.key??route?.slot)) startEpoch++;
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
      if (trackTwoEngine !== engine) invalidateRoll(true);
      trackTwoEngine = engine;
      record.disabled = !canRecord(); paintRollMacros();
    },
    recording(active) {
      record.setAttribute("aria-pressed", String(active));
      if (active && trackTwoHold) cancelTrackTwoHold();
      if (active) invalidateRoll();
      paintStart(); paintRollMacros();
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
    async open(revision,draft) {
      close();
      const current = generation;
      failed = false;
      exited = false;
      returnedToHost = false;
      showPanel();
      buddyPlaySlot = false;
      recall.hidden = true;
      try {
        const state = await request({kind:"open", revision,...(draft?{draft}:{})});
        if (current !== generation) {request({kind:"close",session:state.session}).catch(()=>{}); return;}
        token = state.session;
        startPoll();
        fx.disabled = false;
        description = "Drum Kit";
        paint(state);
        for (const button of buttons.keys()) button.disabled = button === record && !canRecord();
      } catch(error) { if (current === generation) fail(error); throw error; }
    }
  };
}
