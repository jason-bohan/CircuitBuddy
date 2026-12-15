import {forwardStart, isBuddy} from "./scan-midi.js";
// The two inputs have separate jobs. Only the FM-1 can allocate a synth voice.
export function setupHardwareMidi({enableAudio, noteOn, noteOff, setScan, setTone, padControl}) {
  const el = id => document.getElementById(id);
  const connect = el("connectHardware"), learn = el("learnScan");
  const roles = [
    {select:el("keysPort"), match:/fm[\s_-]*1/i, receive:keys},
    {select:el("scanPort"), match:/circuit[\s_-]*rhythm/i, receive:knob},
  ];
  const notes = new Set();
  let access, learning = false, scanCC = null, fmScan = null, learningFm = false;
  const storageKey = "circuitbuddy.midi.scanCC";
  try {
    const saved = localStorage.getItem(storageKey);
    if (saved !== null && /^\d+$/.test(saved) && Number(saved) < 120 && Number(saved)!==23) scanCC = Number(saved);
    fmScan = localStorage.getItem("circuitbuddy.midi.fmScan");
  } catch { /* MIDI works in sessions without storage. */ }
  function releaseKeys(channel) {
    for (const id of notes) {
      if (channel !== undefined && !id.startsWith("fm1:"+channel+":")) continue;
      noteOff(id); notes.delete(id);
    }
  }
  function keys({data:[status, pitch, velocity]}) {
    const kind = status >> 4, channel = status & 15, id = "fm1:"+channel+":"+pitch;
    if (kind === 9 && velocity > 0) {
      notes.add(id); noteOn(id, pitch, velocity);
      el("keysStatus").textContent = "Note "+pitch+" · velocity "+velocity;
    } else if (kind === 8 || (kind === 9 && velocity === 0)) {
      notes.delete(id); noteOff(id);
    } else if (kind === 11 && (pitch === 120 || pitch === 123)) releaseKeys(channel);
    else if (kind === 11 && pitch < 120) {
      const binding = channel + ":" + pitch;
      if (learningFm) {
        fmScan = binding; learningFm = false;
        try { localStorage.setItem("circuitbuddy.midi.fmScan", binding); } catch {}
        showMapping();
      }
      if (fmScan === binding || (isBuddy(roles[0].port) && pitch === 22)) {
        setScan(velocity);
        el("keysStatus").textContent = "Scan "+velocity;
      }
    }
  }
  function knob({data}) {
    const [status, cc, value] = data;
    if ((status >> 4) !== 11 || cc >= 120) return;
    if (padControl?.(cc,value)) return;
    if (cc === 22 && isBuddy(roles[0].port)) {
      const output = [...access.outputs.values()].find(p => isBuddy(p) && p.state === "connected");
      forwardStart(roles[1].port, output, data);
    }
    if (cc === 23 || cc === 87) {
      if (cc === 23) {
        setTone(value);
        el("toneMidiValue").textContent = "Juno Tone "+value;
      }
      return;
    }
    // Start and Length can also send their fine byte. Learn the coarse CC
    // even when the fine byte arrives first, and never use fine as position.
    if (learning) {
      scanCC = cc === 86 ? 22 : cc;
      learning = false;
      try { localStorage.setItem(storageKey, String(scanCC)); } catch {}
      showMapping();
    }
    if (cc === scanCC || (cc === 22 && isBuddy(roles[0].port))) {
      setScan(value);
      el("scanMidiValue").textContent = "Scan "+value;
    }
  }
  function showMapping() {
    learn.disabled = !roles[1].port;
    learn.textContent = learning ? "Cancel" : "Learn optional Rhythm Scan";
    el("learnFmScan").disabled = !roles[0].port;
    el("learnFmScan").textContent = learningFm ? "Cancel" : "Learn FM-1 Scan";
    el("fmMapping").textContent = learningFm ? "Turn a CC-sending FM-1 knob…" :
      fmScan ? "Scan · Ch "+(Number(fmScan.split(":")[0])+1)+" CC "+fmScan.split(":")[1] : "";
    const macros = ["Tune","Start","Length","Slope","Distortion","HP Filter","LP Filter","Resonance"];
    el("mapping").textContent = learning ? "Turn a Rhythm knob other than Length…" : scanCC===null ? "" :
      (macros[scanCC-21] ? macros[scanCC-21]+" · " : "")+"CC "+scanCC;
  }
  function detach(role) {
    if (role === roles[0]) {releaseKeys();learningFm=false;el("keysStatus").textContent = "";}
    else {learning = false;el("scanMidiValue").textContent = "";el("toneMidiValue").textContent = "";}
    if (role.port) {
      role.port.removeEventListener("midimessage", role.receive);
      role.port.close().catch(()=>{});
      role.port = null;
    }
  }
  function refresh() {
    const ports = [...access.inputs.values()].filter(p => p.state === "connected");
    const desired = roles.map(role => role.choice === undefined ?
      ports.find(p => role.match.test(p.name))?.id || "" : role.choice);
    // A manual assignment takes precedence over an auto-detected one.
    if (desired[0] && desired[0] === desired[1]) desired[roles[1].choice ? 0 : 1] = "";
    roles.forEach((role,i) => {
      if (role.port && !ports.some(p => p === role.port && p.id === desired[i])) detach(role);
    });
    roles.forEach((role,i) => {
      role.select.replaceChildren(new Option("Choose an input…",""));
      for (const p of ports) {
        const option = new Option(p.name, p.id);
        option.disabled = p.id === desired[1-i];
        role.select.add(option);
      }
      const port = ports.find(p => p.id === desired[i]);
      role.select.value = port?.id || "";
      if (port && role.port !== port) {
        role.port = port;
        port.addEventListener("midimessage",role.receive);
        port.open().catch(() => {
          if(role.port === port) {
            detach(role);role.choice="";refresh();
            el("hardwareStatus").textContent="Could not open "+port.name+". Close any app using that input and select it again.";
          }
        });
      }
    });
    showMapping();
    el("hardwareStatus").textContent = roles[0].port ? "FM-1 keys ready" :
      "Waiting for FM-1 keys. Connect the FM-1 by USB MIDI or select its input.";
  }
  function disconnect() {
    if(access) access.onstatechange = null;
    roles.forEach(role => {detach(role);role.choice=undefined;});
    access = null;showMapping();el("midiBindings").hidden=true;
    connect.textContent="Connect MIDI";el("hardwareStatus").textContent="";
  }
  roles.forEach(role => role.select.onchange=()=>{role.choice=role.select.value;refresh();});
  learn.onclick=()=>{learning=!learning;showMapping();};
  el("learnFmScan").onclick=()=>{learningFm=!learningFm;showMapping();};
  connect.onclick=async()=>{
    if(access){disconnect();return;}
    if(!navigator.requestMIDIAccess){el("hardwareStatus").textContent="Open the local lab in Edge or Chrome for MIDI input.";return;}
    connect.disabled=true;
    try {
      const [,midi] = await Promise.all([enableAudio(),navigator.requestMIDIAccess({sysex:false})]);
      access=midi;connect.textContent="Disconnect MIDI";el("midiBindings").hidden=false;
      access.onstatechange=e=>{if(e.port.type==="input")refresh();};
      refresh();
    } catch(e) {
      disconnect();el("hardwareStatus").textContent=e.name==="NotAllowedError" ?
        "Allow MIDI access for this page, then connect again." : "Could not start MIDI or audio. Reconnect to try again.";
    } finally {connect.disabled=false;}
  };
  window.addEventListener("pagehide",disconnect);
  showMapping();
}
