// View model for web/mixer.html when a bridge publishes real Buddy Mixer state
// (web/mixer-feed.js). Pure: no DOM, no MIDI. Anything the rig does not expose is
// marked unavailable; anything not read yet is null and shown blank.
const SOURCE={1:"Rhythm kit",8:"Rhythm Formant"};
export const UNAVAILABLE="Not on this rig";

// Where the slot's level lives, as the FM-1 mixer panel itself decides (mixer_fader()).
function faderOf(slot){
  if(!slot.type)return "empty";
  if(slot.type>=2 && slot.type<=7)return "fm1";
  return slot.native?"native":"rhythm";
}

function rhythmSends(snapshot){
  const active=snapshot?.source==="rhythm-midi-cc" && snapshot.active===true;
  const cc=value=>Number.isInteger(value) && value>=0 && value<=127?value:null;
  return {active,tracks:Array.from({length:8},(_,i)=>{
    const track=i+1,send=active?snapshot.tracks?.[i]:null;
    return {track,delay:send?.track===track?cc(send.delay):null,
      reverb:send?.track===track?cc(send.reverb):null};
  })};
}

function normalizeLineIn(raw,connected){
  if(!connected || !raw || raw.available!==true){
    return {
      available:false,
      source:"External line-in",
      level:null,
      monitor:null,
      dryWet:null,
      meter:null,
      controls:{level:false,monitor:false,dryWet:false},
      note:connected?"No line-in source connected":"Bridge disconnected",
      meterNote:"Meter unavailable",
    };
  }
  const pct=v=>Number.isInteger(v) && v>=0 && v<=100?v:null;
  const level=pct(raw.level);
  const dryWet=pct(raw.dryWet);
  const monitor=typeof raw.monitor==="boolean"?raw.monitor:null;
  const meter=Array.isArray(raw.meter) && raw.meter.length>=2 &&
    raw.meter.slice(0,2).every(v=>Number.isInteger(v) && v>=0 && v<=11)
    ?raw.meter.slice(0,2):null;
  const ctrl=raw.controls||{};
  return {
    available:true,
    source:typeof raw.source==="string" && raw.source?raw.source:"External line-in",
    level,
    monitor,
    dryWet,
    meter,
    controls:{
      level:Boolean(ctrl.level && level!==null),
      monitor:Boolean(ctrl.monitor && monitor!==null),
      dryWet:Boolean(ctrl.dryWet && dryWet!==null),
    },
    note:monitor===true?"Direct monitor ON":monitor===false?"Direct monitor OFF":"Routing unread",
    meterNote:meter?"Live L/R input":"Meter unavailable",
  };
}

export function liveMixer(feed){
  const channels=feed.slots.map((slot,i)=>{
    const fader=faderOf(slot),hasFader=fader==="fm1" || fader==="native";
    const level=hasFader && Number.isInteger(slot.level)?slot.level:null;
    const canEdit=Boolean(feed.connected && feed.mixerOpen && hasFader && level!==null);
    let note;
    if(fader==="empty")note="Empty slot";
    else if(fader==="rhythm")note="Rhythm mixer";
    else if(level===null)note="Waiting for FM-1";
    else if(level===0)note="Trimmed to 0%";
    else note=slot.focused?"Playing · in mix":"In mix";
    return {
      slot:i,name:slot.type?slot.engine:"Empty",
      source:slot.type?SOURCE[slot.type]??"FM-1 synth":"No engine",
      kind:slot.type===1 || slot.type===8?"drum":slot.type?"synth":"empty",
      focused:slot.focused,selected:feed.selected===i,
      fader,level,
      controls:{level:canEdit,mute:false,solo:false,send:false},
      hint:hasFader?(canEdit?"Drag fader, K1 or Rhythm knob "+(i+1):"K1 or Rhythm knob "+(i+1)+" with Buddy Mixer open"):fader==="rhythm"?"Use the Rhythm's own mixer":"",
      meter:null,   // The FM-1 has no per-slot meter.
      note,
    };
  });
  const meter=feed.mixerOpen && Array.isArray(feed.meter)?feed.meter.slice(0,2):null;
  return {
    live:true,connected:feed.connected,mixerOpen:feed.mixerOpen,channels,
    rhythmSends:rhythmSends(feed.rhythmSends),
    lineIn:normalizeLineIn(feed.lineIn,feed.connected),
    master:{name:"FM-1 out",source:"Synth return to Rhythm",fader:"fm1",
      level:Number.isInteger(feed.output)?feed.output:null,
      controls:{level:false,mute:false},hint:"K2 with Buddy Mixer open",
      // L/R cells (0–11) the FM-1 drew: first at −48 dBFS, red at −1 dBFS.
      meter,
      note:!feed.mixerOpen?"Open Buddy Mixer for meters":meter?"Live L/R peak":"Waiting for meter"},
    status:!feed.connected?"Bridge disconnected":feed.mixerOpen?"Buddy Mixer open on the FM-1":"Buddy Mixer closed · levels as last read",
  };
}

// Same contract as channelStatus() for the demo, for the strip's dim state and readout.
export function liveChannelStatus(mix,i){
  const ch=mix.channels[i];
  return {blocked:ch.fader==="empty" || ch.fader==="rhythm" || ch.level===0,label:ch.note};
}
