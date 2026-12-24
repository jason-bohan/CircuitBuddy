// Engine slot vocabulary, patch validators and saved-slot checks, shared by
// web/engine-slots.js and the pages that load or replay saved racks.
import {checkKit,inRange,kitShape} from "./drum-kit.js";
import {decodeClip} from "./take-save.js";

export const header=[240,125,67,66];
// SysEx 108 (docs/SECTION_CUE_DISPLAY.md): a text band on the FM-1. 0 pending cue, 1 cue result, 2 kit readout.
const ascii=(s,max=60)=>Array.from(s.slice(0,max),c=>c.charCodeAt(0)>=32&&c.charCodeAt(0)<127?c.charCodeAt(0):63);
export const bandMessage=(kind,text,...data)=>[...header,108,kind,...data,...ascii(text),247];
export const drum=1,synth=2,resample=3,bass=4,chord=5,fmSynth=6,organ=7,formant=8;   // fmSynth: "fm" is the FM-1 connection below
export const assignable=[drum,synth,resample,bass,chord,fmSynth,organ,formant];
export const liveArpKinds=[synth,chord,fmSynth,organ,formant];
export const rollEngines=[synth,bass,chord,fmSynth,organ,formant];
export const engineNames={[drum]:"Drum Kit",[synth]:"WTS",[resample]:"Resample",[bass]:"Bass",[chord]:"Chord",[fmSynth]:"FM",[organ]:"Organ",[formant]:"Formant"};
export const validOrganPatch=p=>Array.isArray(p) && p.length===2 &&
  p.every((v,i)=>Number.isInteger(v) && v>=0 && v<=(i?127:3));
export const bassChannels=[8,9,10,11,12,15];
// Bass (engine 4, docs/BASS_ENGINE.md): cutoff, resonance, poly 0-1, arp 0-3, then env mod, decay, accent,
// drive, wave and slide 0-127. A saved four-field patch (before the 303-class engine) is still valid: it
// gets Classic Acid's six (firmware/bass.h bass_extra_default), as the FM-1 gives a four-field 72.
const bassExtras=[80,52,96,24,0,64];
export const validBassPatch=p=>Array.isArray(p) && (p.length===4 || p.length===10) &&
  p.every((v,i)=>Number.isInteger(v) && v>=0 && v<=(i===2?1:i===3?3:127));
export const fullBassPatch=p=>p.length===4?[...p,...bassExtras]:p.slice();
// Chord (engine 5): quality 0-9, voicing 0-3, strum 0-3, tone 0-127 (firmware/chord.h).
// FM (engine 6): ratio 0-7, depth, feedback, decay 0-127 (firmware/fm.h).
export const validFMPatch=p=>Array.isArray(p) && p.length===4 &&
  p.every((v,i)=>Number.isInteger(v) && v>=0 && v<=[7,127,127,127][i]);
export const validChordPatch=p=>Array.isArray(p) && p.length===4 &&
  p.every((v,i)=>Number.isInteger(v) && v>=0 && v<=[9,3,3,127][i]);
export const initialChord=()=>[0,0,0,90];
// WTS and Resample share the numbered lane address. Its assigned engine dispatches the note.

export const recordNote=48;
export const initialWTS=()=>[32,1,70];
export const wtsCC=[22,93,74];
// Stored automation IDs in patch-field order. Formant 24 addresses wire CC22
// without reinterpreting an older WTS Scan point when a lane changes engines.
export const patchControls={
  [bass]:[16,17,null,null,null,null,null,null,null,null], [chord]:[null,null,null,18], [fmSynth]:[null,19,20,23],
  [organ]:[null,22], [formant]:[21,24]
};
export const patchCommand={[bass]:72,[chord]:96,[fmSynth]:92,[organ]:98};
const recordMap=value=>value!==null && typeof value==="object" && !Array.isArray(value);
function checkAutomation(points,bars,type,parked=false){
  if(!recordMap(points))throw Error("Invalid archived automation.");
  const scoped=(patchControls[type]??[]).filter(id=>id!==null && !wtsCC.includes(id));
  const allowed=parked?scoped:[...wtsCC,...scoped];
  for(const [tick,bucket] of Object.entries(points)){
    if(!/^\d+$/.test(tick) || !Number.isSafeInteger(+tick) || +tick>=bars*96 || !recordMap(bucket))
      throw Error("Invalid archived automation tick.");
    for(const [key,value] of Object.entries(bucket)){
      const id=Number(key);
      if(String(id)!==key || !allowed.includes(id) ||
         !Number.isInteger(value) || value<0 || value>(id===93?3:127))throw Error("Invalid archived automation control.");
    }
  }
}
// Preserve an assigned instrument's moves while its lane plays another engine.
// Legacy Scan/Tone/Chorus (and Organ Rotor on 22) retain their existing behavior.
export function switchAutomation(phrase,previous,type){
  for(const [tick,bucket] of Object.entries(phrase.automation)){
    for(const [cc,value] of Object.entries(bucket)){
      if(wtsCC.includes(+cc))continue;
      const banks=phrase.automationByEngine??={};
      const parked=banks[previous]??={};
      (parked[tick]??={})[cc]=value;delete bucket[cc];
    }
    if(!Object.keys(bucket).length)delete phrase.automation[tick];
  }
  const bank=phrase.automationByEngine;
  if(bank?.[type]){
    for(const [tick,bucket] of Object.entries(bank[type]))Object.assign(phrase.automation[tick]??={},bucket);
    delete bank[type];
    if(!Object.keys(bank).length)delete phrase.automationByEngine;
  }
}
export const validWTSPatch=p=>Array.isArray(p) && p.length===3 &&
  p.every((v,i)=>Number.isInteger(v) && v>=0 && v<=(i===1?3:127));
export function checkedPhrase(p,maxNotes=4,type=synth){
  if(p?.version!==1||!Number.isSafeInteger(p.bars)||p.bars<1||!p.notes||!p.automation)throw Error("Invalid WTS archive.");
  const integer=(v,min,max)=>Number.isSafeInteger(v)&&v>=min&&v<=max;
  for(const [s,n] of Object.entries(p.notes))if(!integer(+s,0,p.bars*16-1)||!integer(n.pitch,29,103)||!integer(n.velocity,1,127)||!integer(n.gate,1,Number.MAX_SAFE_INTEGER))throw Error("Invalid archived note.");
  for(const [s,extra] of Object.entries(p.chords||{})){
    if(!p.notes[s] || !Array.isArray(extra)||extra.length>=maxNotes)throw Error("Invalid archived chord.");
    const seen=new Set([p.notes[s].pitch]);
    for(const n of extra){if(seen.has(n.pitch)||!integer(n.pitch,29,103)||!integer(n.velocity,1,127)||!integer(n.gate,1,Number.MAX_SAFE_INTEGER))throw Error("Invalid archived chord note.");seen.add(n.pitch);}
  }
  for(const n of [...Object.values(p.notes),...Object.values(p.chords||{}).flat()]){
    if(n.scan!==undefined && !integer(n.scan,0,127))throw Error("Invalid hit Scan lock.");
    for(const id of Object.keys(kitShape))if(n[id]!==undefined && !integer(n[id],0,127))throw Error("Invalid hit "+id+" lock.");
  }
  checkAutomation(p.automation,p.bars,type);
  if(p.automationByEngine!==undefined){
    if(!recordMap(p.automationByEngine))throw Error("Invalid archived engine automation.");
    for(const [owner,points] of Object.entries(p.automationByEngine)){
      if(![bass,chord,fmSynth,formant].map(String).includes(owner) || +owner===type)throw Error("Invalid archived automation owner.");
      checkAutomation(points,p.bars,+owner,true);
    }
  }
  return p;
}
export function validateSlots(saved){
  let pages=0;
  if(!Array.isArray(saved)||saved.length>8)throw Error("Invalid engine slot list.");
  if(saved.filter(s=>s?.type===formant).length>1)throw Error("Only one Rhythm Formant can be assigned.");
  saved.forEach((s,i)=>{
    if(s==null)return;
    if(s.arp!==undefined && (!liveArpKinds.includes(s.type)||!inRange(s.arp,4)))throw Error("Invalid synth arp mode.");
    if(s.kit!==undefined){
      if((i!==0 && (i<2 || i>=8)) || s.type!==drum || s.samples!==undefined)throw Error("Invalid drum kit owner");
      checkKit(s.kit);
      if(s.kit.output!==undefined && s.kit.output!=="fm1")throw Error("Invalid drum kit output");
    }
    if(i===1){
      if(s.type!==synth || !validWTSPatch(s.patch) || s.phrase || s.clip)throw Error("Invalid primary WTS patch.");
      return;
    }
    if(!assignable.includes(s.type) || (i===0 && s.type!==drum))throw Error("Invalid engine assignment.");
    if(s.patch!==undefined && !(s.type===organ && validOrganPatch(s.patch) || s.type===bass && validBassPatch(s.patch) || s.type===chord && validChordPatch(s.patch) || s.type===fmSynth && validFMPatch(s.patch) || s.type===synth && validWTSPatch(s.patch)))throw Error("Invalid engine patch.");
    if(s.samples!==undefined && (s.type!==drum || !Array.isArray(s.samples) || s.samples.length!==8 ||
      s.samples.some(v=>!Number.isInteger(v)||v<0||v>127)))throw Error("Invalid kit sample references.");
    if(s.clip!==undefined){if(s.type!==resample)throw Error("Unexpected take.");pages+=Math.ceil(decodeClip(s.clip).length/128);}
    checkedPhrase(s.phrase,s.kit?16:4,s.type);
    // A synth lane's Fill section (Patterns + pad 2): its own phrase, saved beside Verse.
    if(s.fill!==undefined){if(i<2 || s.type===drum)throw Error("Invalid Fill owner.");checkedPhrase(s.fill,4,s.type);}
    if(s.kit && [...Object.values(s.phrase.notes),...Object.values(s.phrase.chords||{}).flat()].some(n=>!inRange(n.pitch-recordNote,16)))throw Error("Invalid kit note");
  });
  if(pages>384)throw Error("Project takes exceed the FM-1 track RAM pool.");
  return saved;
}
