import {JacquardTake,HeldSteps,blankPhrase} from "./jacquard-take.js";
import {checkKit,newKit,inRange,hitPacket,kitShape} from "./drum-kit.js";

import {decodeClip,encodeClip} from "./take-save.js";
import {SectionLauncher} from "./section-launch.js";

const header=[240,125,67,66];
// SysEx 108 (docs/SECTION_CUE_DISPLAY.md): a text band on the FM-1. 0 pending cue, 1 cue result, 2 kit readout.
const ascii=(s,max=60)=>Array.from(s.slice(0,max),c=>c.charCodeAt(0)>=32&&c.charCodeAt(0)<127?c.charCodeAt(0):63);
export const bandMessage=(kind,text,...data)=>[...header,108,kind,...data,...ascii(text),247];
const drum=1,synth=2,resample=3,bass=4,chord=5,fmSynth=6,organ=7,formant=8;   // fmSynth: "fm" is the FM-1 connection below
const assignable=[drum,synth,resample,bass,chord,fmSynth,organ,formant];
const liveArpKinds=[synth,chord,fmSynth,organ,formant];
const rollEngines=[synth,bass,chord,fmSynth,organ,formant];
const engineNames={[drum]:"Drum Kit",[synth]:"WTS",[resample]:"Resample",[bass]:"Bass",[chord]:"Chord",[fmSynth]:"FM",[organ]:"Organ",[formant]:"Formant"};
export const validOrganPatch=p=>Array.isArray(p) && p.length===2 &&
  p.every((v,i)=>Number.isInteger(v) && v>=0 && v<=(i?127:3));
const bassChannels=[8,9,10,11,12,15];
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
const initialChord=()=>[0,0,0,90];
// WTS and Resample share the numbered lane address. Its assigned engine dispatches the note.

const recordNote=48;
const initialWTS=()=>[32,1,70];
const wtsCC=[22,93,74];
// Stored automation IDs in patch-field order. Formant 24 addresses wire CC22
// without reinterpreting an older WTS Scan point when a lane changes engines.
const patchControls={
  [bass]:[16,17,null,null,null,null,null,null,null,null], [chord]:[null,null,null,18], [fmSynth]:[null,19,20,23],
  [organ]:[null,22], [formant]:[21,24]
};
const patchCommand={[bass]:72,[chord]:96,[fmSynth]:92,[organ]:98};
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
function switchAutomation(phrase,previous,type){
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

export function engineSlots({fm,kit,report,readClip,writeClip,transport=()=>{},onRack=()=>{},onMode=()=>{},onJumpCR=()=>{},hosted,onReassign=()=>{},lengthMode,trackProtocol=()=>true,storage=localStorage}){
  const voiceChannel=(type,index)=>type===bass||type===chord||type===fmSynth||type===organ?bassChannels[index-2]:type===resample && !trackProtocol()?13:index;
  let browsing=0,transfer=0,closed=false,primary=false,primaryPatch=initialWTS();
  let arpCapable=false;
  const arpModes=Array(8).fill(0);
  const kindAt=i=>i===1?synth:slots[i]?.type;
  function sendArpMode(i){
    if(arpCapable && key && liveArpKinds.includes(kindAt(i)))fm.send([...header,109,i,kindAt(i),arpModes[i],247]);
  }
  function loadArpModes(saved){
    for(let i=1;i<8;i++)arpModes[i]=saved[i]?.arp??0;
  }
  function publishArpModes(){
    for(let i=1;i<8;i++)sendArpMode(i);
  }
  function splitNote(slot,kind,pitch,velocity){
    if(arpCapable && liveArpKinds.includes(kind))fm.send([...header,109,slot,kind,pitch,velocity,247]);
    else if(slot===1)fm.send([velocity?158:142,pitch,velocity]);
    else playNote(kind,slot,pitch,velocity);
  }
  const pending=new Set(),captures=new Set();
  let deferredProject;
  let uploads=Promise.resolve();
  function settled(){
    if(slots.some(s=>s && s.take.state!=="idle"))return Promise.reject(Error("Finish the engine recording first."));
    return Promise.all([...pending]).then(()=>{
      const failed=slots.find(s=>s?.transferError);
      if(failed)throw failed.transferError;
    });
  }
  function monitor(job){
    pending.add(job);
    job.catch(e=>report(e.message)).finally(()=>pending.delete(job));
  }
  function configure(index,slot){
    fm.send([...header,74,index,slot?.type===formant?0:slot?.type||0,247]);
    if(slot?.clip && writeClip){
      const id=transfer=transfer%16383+1;
      const current=()=>!closed && slots[index]===slot;
      const upload=uploads.then(()=>current() && writeClip(index,id,decodeClip(slot.clip),current));
      uploads=upload.catch(e=>{if(current())slot.transferError=e;});
      monitor(upload);
    }
  }
  let key="",slots=[],selected=-1,running=false,tick=-1,held=0,fmOctave=2;
  let launcher=null,sectionNames=[];   // Cue Verse / Fill (slice 3): sees each realtime byte before the players
  const sectionTrack=i=>"Engine "+(i+1);   // a synth lane's name in the launcher
  const pianoNotes=new Map();   // Buddy Grid key -> the pitch it started, so note off matches after an octave change
  let localOrgan=false;
  let kitBars=0,wtsBars=1,rackFocus=-1,lastRack="",kitHeld=0;
  let kitSounds=Array(8).fill(0),kitHold=null;   // per-track kit sound for base edits; {step,sound,track} while a kit hit is held
  let rhythmHeld=0,rhythmPad=-1;   // Buddy Grid kit pads held (AF 113/114) and the pad whose hit is held
  // A held Rhythm kit pad selects its sound's hit nearest the playhead, earlier first,
  // so Start writes a lock on that step (docs/PARAMETER_LOCKS.md). No hit: the sound itself.
  function holdPadHit(pad,track=0){
    const take=slots[track].take,sound=slots[track].kit.pads[pad],span=take.phrase.bars*16,now=Math.round(take.position/6);
    kitSounds[track]=sound;rhythmPad=pad;kitHold=null;
    for(let d=0;d<=span/2;d++)for(const s of [now-d,now+d])
      if(holdKitHit(((s%span)+span)%span,sound,track)){report("Step "+(kitHold.step+1)+" · Sound "+(sound+1)+" held");return;}
  }
  function publishRack(){
    const data=[];
    for(let i=0;i<8;i++){
      const type=key?(i===0?drum:i===1?synth:slots[i]?.type||0):0;
      const bars=i===0?Math.max(kitBars,slots[0]?.take.phrase.bars||0):i===1?wtsBars:slots[i]?.take.phrase.bars||0;
      data.push(type,type?Math.min(127,bars):0,type?(rackFocus===i?2:1):0);
    }
    const stamp=data.join();
    if(stamp!==lastRack){onRack(data);lastRack=stamp;}
  }
  function primaryBars(bars){if(bars!==wtsBars){wtsBars=bars;publishRack();}}
  function primarySnapshot(){
    return {type:synth,patch:primaryPatch.slice(),...(arpModes[1]?{arp:arpModes[1]}:{})};
  }
  function primarySnapshotFor(scope){
    // While another lane's capture is being copied, project() may have
    // deferred swapping the rack. Never return the outgoing WTS patch.
    return !closed && scope && scope===kit.binding() &&
      key==="CircuitBuddy.Slots."+scope.pack+"."+scope.project ? primarySnapshot() : null;
  }
  function snapshot(){
    return Array.from({length:8},(_,i)=>{
      if(i===1)return primarySnapshot();
      const s=slots[i];if(!s)return null;
      // While Fill is live the player holds the Fill phrase: save each section in its own field.
      const verse=launcher?.phrase(sectionNames[0],sectionTrack(i),s.take),fill=launcher?.phrase(sectionNames[1],sectionTrack(i),s.take)??s.fill;
      const result={type:s.type,phrase:structuredClone(verse??s.take.phrase)};
      if(fill)result.fill=structuredClone(fill);
      if(arpModes[i])result.arp=arpModes[i];
      if(s.patch)result.patch=s.patch.slice();
      if(s.samples)result.samples=s.samples.slice();
      if(s.kit)result.kit=structuredClone(s.kit);
      if(s.clip)result.clip=s.clip;
      return result;
    });
  }
  function save(){
    if(key)storage.setItem(key,JSON.stringify(snapshot()));
    publishRack();
  }
  function playNote(type,index,pitch,vel){
    if(type===formant)hosted?.note(pitch,vel);
    else fm.send([(vel?144:128)+voiceChannel(type,index),pitch,vel]);
  }
  // Reports contain the entire sounding patch. Only a field the musician
  // actually changed becomes a base edit or a recorded control movement.
  function editPatch(slot,values){
    for(const [field,value] of values.entries()){
      const initial=slot.current[field];
      if(value===initial)continue;
      const cc=patchControls[slot.type][field];
      if(cc!==null)slot.take.control(cc,value,initial);
      slot.current[field]=slot.patch[field]=value;
    }
    save();
  }
  function make(index,type,phrase,patch,clip,refs,drumKit){
    const samples=type===drum && !drumKit?(refs?.slice()??(index!==0?kit.sampleRefs?.():undefined)):undefined;
    let reportedState="idle";
    const take=new JacquardTake(()=>{
      if(closed || index<2 || take.state===reportedState)return;
      reportedState=take.state;
      const state={idle:0,armed:1,input:2,record:3}[take.state];
      fm.send([...header,110,index,type,state,247]);
    },(m,note)=>{
      const [command,pitch,velocity]=m;
      if(type===drum && (command===158||command===142)){
        const sound=pitch-recordNote;
        if(slots[index]?.kit){
          if(command===158)strikeSound(sound,velocity,note,index);
        }else{
          const row=(sound+128)%8;kit.drumNote(row,command===158?velocity:0,samples?.[row]);
        }
      }
      else if(command===174 && type===synth)fm.send([160+index,pitch,velocity]);
      else if(command===190 && type===synth)fm.send([...header,82,index,pitch,velocity,247]);
      else if(command===190 && type===formant){
        if(pitch===21 || pitch===24)hosted?.control?.(pitch===24?22:21,velocity);
      }
      else if(command===190 && patchCommand[type]){
        const field=patchControls[type].indexOf(pitch);
        if(field<0)return;
        const lane=slots[index];
        lane.current[field]=velocity;
        fm.send([...header,patchCommand[type],index,...lane.current,247]);
      }
      else if(type!==drum && (command===158||command===142))playNote(type,index,pitch,command===158?velocity:0);
    },lengthMode);
    if(phrase)take.phrase=structuredClone(phrase);
    take.owned=true;take.running=running;take.tick=tick;
    if(type===synth){
      const settings=validWTSPatch(patch)?patch.slice():initialWTS();
      fm.send([...header,81,index,...settings,247]);
      return {type,take,patch:settings};
    }
    if(type===bass){
      // A saved patch stays as saved (four fields until an extra is edited); the FM-1 and `current` get all ten.
      const settings=validBassPatch(patch)?patch.slice():fullBassPatch([62,38,0,0]),current=fullBassPatch(settings);
      fm.send([...header,72,index,...current,247]);
      return {type,take,patch:settings,current};
    }
    if(type===organ){
      const settings=validOrganPatch(patch)?patch.slice():[1,0];
      fm.send([...header,98,index,...settings,247]);
      return {type,take,patch:settings,current:settings.slice()};
    }
    if(type===fmSynth){
      const settings=validFMPatch(patch)?patch.slice():[1,64,0,48];
      fm.send([...header,92,index,...settings,247]);
      return {type,take,patch:settings,current:settings.slice()};
    }
    if(type===chord){
      const settings=validChordPatch(patch)?patch.slice():initialChord();
      fm.send([...header,96,index,...settings,247]);
      return {type,take,patch:settings,current:settings.slice()};
    }
    return {type,take,clip,samples,kit:drumKit?structuredClone(drumKit):undefined};
  }
  function kitState(track=0){
    if(track===1 || !inRange(track,8))throw Error("Invalid drum kit track.");
    project();
    if(!key)throw Error("Follow a project first");
    if(slots[track]?.kit)return structuredClone(slots[track].kit);
    const k=newKit(slots[track]?.samples??kit.sampleRefs?.());
    const saved=storage.getItem("CircuitBuddy.drumLayout");
    if(saved){
      try{const layout=JSON.parse(saved);return checkKit({...k,shape:layout.shape,positions:layout.pads});}
      catch{/* An old layout can be absent or incomplete. Keep the playable default. */}
    }
    return k;
  }
  function prepareDrumKits(){
    void kit.prepareFmKit?.(slots.flatMap(slot=>slot?.kit?.output==="fm1"?slot.kit.sounds:[]));
  }
  const saveKitRefs=()=>{save();prepareDrumKits();};
  function setKit(data,track=0){
    if(track===1 || !inRange(track,8))throw Error("Invalid drum kit track.");
    checkKit(data);
    if(data.output!==undefined && data.output!=="fm1")throw Error("Invalid drum kit output");
    project();
    if(!key)throw Error("Follow a project first");
    const slot=slots[track]??=make(track,drum);
    if(!slot.kit){
      // Legacy drum phrases interpreted pitches modulo eight. Preserve the
      // sounding rows when a musician explicitly converts a project.
      for(const step of Object.keys(slot.take.phrase.notes)){
        const hits=new Map();
        for(const hit of slot.take.pitches(step)){
          const pitch=recordNote+(hit.pitch-recordNote+128)%8;
          hits.set(pitch,{...hit,pitch});
        }
        slot.take.store(step,[...hits.values()]);
      }
      delete slot.samples;
    }
    kit.clearPrimaryPads?.();slot.kit=structuredClone(data);
    if(kitHold?.track===track)kitHold=null;
    kitHeld=0;save();prepareDrumKits();
  }
  // A value locked on the hit wins; otherwise the sound's base value; otherwise the plain sample.
  const shaped=(k,sound,id,hit)=>hit?.[id]??k?.[id]?.[sound]??kitShape[id].plain;
  function strikeSound(sound,velocity,hit,track=0){
    const k=slots[track]?.kit,sample=k?.sounds[sound];
    const packet=hitPacket(kit.binding()?.pack,sample,velocity,shaped(k,sound,"start",hit),shaped(k,sound,"cutoff",hit),shaped(k,sound,"drive",hit));
    return packet?kit.sendKitHit?.(packet,k.output==="fm1"?k.sounds:undefined)===true:false;
  }
  // One gesture, two scopes (docs/PARAMETER_LOCKS.md): with a kit hit held, a turn
  // writes a lock on that hit only; with nothing held, it edits the selected sound.
  function holdKitHit(step,sound,track=0){
    const lane=slots[track];
    if(!lane?.kit || !inRange(sound,16) || !lane.take.pitches(step).some(n=>n.pitch===recordNote+sound))return false;
    kitHold={step,sound,track};kitSounds[track]=sound;return true;
  }
  function releaseKitHit(){kitHold=null;}
  function selectKitSound(sound,track=0){if(!inRange(sound,16) || track===1 || !inRange(track,8))return false;kitSounds[track]=sound;return true;}
  function heldKitNote(track=kitHold?.track??0){
    return kitHold && kitHold.track===track && slots[track]?.take.pitches(kitHold.step).find(n=>n.pitch===recordNote+kitHold.sound);
  }
  function editKitSound(id,delta,track=kitHold?.track??0){
    const k=slots[track]?.kit,range=kitShape[id];
    if(!k || !range || !Number.isInteger(delta))return null;
    const hit=heldKitNote(track),sound=hit?kitHold.sound:kitSounds[track];
    if(kitHold && kitHold.track===track && !hit)return null; // the held hit was removed: never fall through to the sound
    const value=Math.max(range.min,Math.min(range.max,shaped(k,sound,id,hit)+delta));
    if(hit)hit[id]=value;
    else{k[id]??=Array(16).fill(range.plain);k[id][sound]=value;}
    save();
    report((hit?"Step "+(kitHold.step+1)+" · ":"")+"Sound "+(sound+1)+" · "+(id==="start"?"Start":id==="drive"?"Drive":"Cutoff")+" "+value+(hit?" · locked":""));
    const name=kit.sampleList?.().find(r=>r.id===k.sounds[sound])?.name??"Sound "+(sound+1);
    const param=id==="start"?0:id==="cutoff"?1:2;
    fm.send(bandMessage(2,hit?"LOCK step "+(kitHold.step+1):name.replace(/\.wav$/i,""),param,value));
    return value;
  }
  function editFocusedKitSound(id,delta){
    // Physical Rhythm turns follow confirmed rack focus, not the editor default.
    // A held hit on a different lane is stale; never redirect it into a base edit.
    if(kitHold && kitHold.track!==rackFocus)return null;
    return editKitSound(id,delta,rackFocus);
  }
  function clearKitLock(id,track=kitHold?.track??0){
    const hit=heldKitNote(track);
    if(!hit || !(id in kitShape) || hit[id]===undefined)return false;
    delete hit[id];save();return true;
  }
  function finger(pad,velocity,track=0){
    const k=slots[track]?.kit;
    if(!k || !inRange(pad,8))return false;
    if(velocity){kitSounds[track]=k.pads[pad];strikeSound(k.pads[pad],velocity,undefined,track);}
    kitHeld=velocity?kitHeld|(1<<pad):kitHeld&~(1<<pad);
    kit.usePrimaryPads?.(k,saveKitRefs);
    kit.showKit?.(pad,kitHeld,k.pads.map(i=>k.sounds[i]),k);
    return true;
  }
  function toggleKitStep(step,sound,track=0){
    const lane=slots[track];
    if(!lane?.kit || !inRange(sound,16) || !inRange(step,lane.take.phrase.bars*16))return false;
    const notes=lane.take.pitches(step),pitch=recordNote+sound;
    lane.take.store(step,notes.some(n=>n.pitch===pitch)?notes.filter(n=>n.pitch!==pitch):
      [...notes,{pitch,velocity:96,gate:1}]);
    save();return true;
  }
  function releaseLive(){
    for(let i=0;i<8;i++)if(held&(1<<i)){
      if(slots[selected]?.type===drum)kit.drumNote(i,0);
      else if(slots[selected])playNote(slots[selected].type,selected,60+i,0);
    }
    held=0;
    if(slots[selected] && slots[selected].type!==drum)for(const pitch of pianoNotes.values())splitNote(selected,slots[selected].type,pitch,0);
    pianoNotes.clear();
  }
  function leave(){
    hosted?.leave();kitHeld=0;kitHold=null;rhythmHeld=0;rhythmPad=-1;
    releaseLive();kit.selectSlotKit?.(null);primary=false;browsing=0;editView=false;viewStamp=polyStamp="";focus=null;pinned=null;base=60;heldSteps.clear();viewEpoch++;
    if(slots[selected]?.take.state!=="idle" && slots[selected]){slots[selected].take.finish();save();}
    selected=-1;
  }
  function resetLauncher(){
    if(!launcher)return;
    // Queues and their assigned players belong to the outgoing arrangement.
    // Stop only the launcher, not transport or the rack's live players.
    if(launcher.owner)launcher.clock(252,launcher.owner);
    launcher=null;
    fm.send(bandMessage(0,"")); // A previous launch may still have a timed banner.
  }
  function project(){
    const b=kit.binding(),next=b?"CircuitBuddy.Slots."+b.pack+"."+b.project:"";
    if(key===next || closed)return;
    if(captures.size){
      // The old project still owns its RAM. Finish copying before the project command frees it.
      if(!deferredProject)deferredProject=Promise.allSettled([...captures]).then(()=>{
        deferredProject=null;
        if(!slots.some(s=>s?.transferError)){
          project();
          if(!closed && !captures.size)report("Resample transfer finished.");
        }
      });
      return;
    }
    const raw=next?storage.getItem(next):null;
    let saved=[];
    // Damaged browser storage must not block the project: keep a copy, start empty, and let the SD archive restore over it.
    if(raw)try{saved=validateSlots(JSON.parse(raw));}
    catch(e){storage.setItem(next+".damaged",raw);report("Saved engine slots for this project are damaged ("+e.message+"). Restore its SD archive to recover them.");}
    resetLauncher();
    dropUndo();leave();for(const s of slots)if(s)s.take.silence();
    // A later attachment can reuse the same pack and slot.
    clearedBackup=null;
    key=next;slots=[];primaryPatch=initialWTS();arpModes.fill(0);kitSounds.fill(0);kitBars=0;rackFocus=-1;wtsBars=1;
    if(!key){publishRack();return;}
    const primaryDraft=storage.getItem("CircuitBuddy.Jacquard."+b.pack+"."+b.project);
    if(primaryDraft){const bars=JSON.parse(primaryDraft)?.bars;if(Number.isSafeInteger(bars) && bars>0)wtsBars=bars;}
    fm.send([...header,80,b.pack,b.project,0,247]);
    if(key){
      primaryPatch=saved[1]?.patch.slice()||initialWTS();
      fm.send([...header,81,1,...primaryPatch,247]);
      if(saved.filter(s=>s?.type===formant).length>1)throw Error("Only one Rhythm Formant can be assigned.");
  saved.forEach((s,i)=>{if(s && (i===0||i>=2 && i<8) && assignable.includes(s.type)){
    slots[i]=make(i,s.type,s.phrase,s.patch,s.clip,s.samples,s.kit);
    if(s.fill)slots[i].fill=s.fill;
  }});
    }
    for(let i=2;i<8;i++)configure(i,slots[i]);
    loadArpModes(saved);publishRack();publishArpModes();prepareDrumKits();
  }
  function display(){
    const slot=slots[selected];
    if(slot)onMode(slot.take.mode);
    fm.send([...header,65,selected,slot?.type||0,247]);
    kit.selectSlotKit?.(slot?.samples,save);
    if(slot?.type===formant && !hosted?.focus(selected))report("This pack needs Formant on native Rhythm track 8.");
    if(slot?.type===drum){
      if(slot.kit)kit.showKit(0,0,slot.kit.pads.map(i=>slot.kit.sounds[i]),slot.kit);
      else kit.showKit(0,0,slot.samples);
    }
  }
  const heldSteps=new HeldSteps();
  let viewSerial=0,viewStamp="",polyStamp="",focus=null,pinned=null,base=60,viewEpoch=0;
  const gridBar=take=>pinned??Math.floor(take.position/96);
  const displayedBar=take=>focus?.bar??gridBar(take);
  function showRoll(take){
    const f=take.frame(displayedBar(take)),state={armed:1,input:2,record:3,idle:4}[take.state];
    const hit=focus && take.pitches(f.bar*16+focus.step).find(n=>n.pitch===focus.pitch);
    const gate=hit?.gate;
    const stamp=JSON.stringify([f.bar,f.step,f.pairs,f.carry,f.carryTicks,state,take.mode,pinned,base]);
    if(viewStamp!==stamp){
      viewStamp=stamp;
      fm.send([173,104,base]);fm.send([173,107,Number(pinned!==null)]);
      fm.send([...header,57,state,Number(take.mode==="replace"),f.bar&127,f.bar>>7&127,f.bar>>14&127,f.step,f.carry,f.carryTicks,1,...f.pairs,247]);
    }
    const geometry=JSON.stringify([f.bar,f.segments,focus,gate,hit?.scan,hit?.velocity]);
    if(polyStamp===geometry)return;
    polyStamp=geometry;
    viewSerial=(viewSerial+1)&127;
    const parts=Math.max(1,Math.ceil(f.segments.length/32));
    for(let i=0;i<parts;i++)fm.send([...header,64,viewSerial,i,parts,gate?focus.step:127,gate?focus.pitch:0,(gate||0)&127,Math.min(16383,gate||0)>>7,...f.segments.slice(i*32,i*32+32).flat(),247]);
    // The last byte: 1 when a pad on the Rhythm holds this note, so the FM-1's K1/K2 edit Gate and
    // Velocity; 0 when the FM-1 picked it (SELECT, K1/K2 browsing), so they keep moving.
    if(gate)fm.send([...header,86,selected,focus.step,focus.pitch,Number(hit.scan!==undefined),hit.scan??0,hit?.velocity??96,Number(!!focus.pad),247]);
  }
  function jumpCRToNote(){
    if(selected<2 || !slots[selected] || !focus)return false;
    // Go CR moves only the Circuit Rhythm's 8x4 pad window (#504). The FM-1
    // roll keeps its page, base and zoom, so nothing goes back to the FM-1.
    const targetPage=Math.floor(focus.step/8)&1;
    const targetBase=Math.max(29,Math.min(100,focus.pitch-1));
    const take=slots[selected].take,bar=focus.bar??gridBar(take);
    if(!take.pitches(bar*16+focus.step).some(n=>n.pitch===focus.pitch))return false;
    // One note per step for the Rhythm's pads: the voice inside the new
    // window, the focused note first.
    const notes=Array.from({length:16},(_,step)=>{
      const voices=take.pitches(bar*16+step).filter(n=>n.pitch>=targetBase && n.pitch<=targetBase+3);
      const n=voices.find(v=>step===focus.step && v.pitch===focus.pitch)??voices[0];
      return n?{pitch:n.pitch,velocity:Math.max(1,Math.min(127,n.velocity||96)),gate:Math.max(1,Math.min(96,n.gate||6))}:null;
    });
    const epoch=viewEpoch,lane=slots[selected],slot=selected,binding=kit.binding(),step=focus.step,pitch=focus.pitch;
    onJumpCR({slot,step,pitch,base:targetBase,page:targetPage,notes},()=>{
      // The module restart stages this bar with Follow off. Some synth-slot
      // views do not send a pin notification; bind only on a successful ack,
      // and never let an old request pin a different project or selection.
      if(!closed && epoch===viewEpoch && selected===slot && slots[slot]===lane &&
         kit.binding()===binding && currentClearBinding(binding)){
        pinned=bar;
        report("CR grid -> Step "+(step+1)+" · Page "+(targetPage+1)+" · Base "+targetBase);
      }
    });
    return true;
  }
  let editView=false;
  function openRoll(s){
    if(!s || !rollEngines.includes(s.type))return;
    if(!editView){fm.send([...header,65,selected,s.type,247]);viewStamp=polyStamp="";}
    editView=true;showRoll(s.take);
  }
  function inputTrigger(){
    const s=slots[selected],take=s?.take;if(!take || take.state!=="input")return false;
    if(!running)transport(true);
    take.start(true);if(rollEngines.includes(s.type))openRoll(s);else if(editView)showRoll(take);return true;
  }
  function record(action=1){
    const s=slots[selected];
    console.info("[engine-slots] record",{action,selected,type:s?.type,state:s?.take?.state,running,hasKey:!!key});
    if(!key){if(action===1 || action===3 || action===4 || action===5)report("Follow a Rhythm project before recording on Track "+(selected+1)+".");return;}
    if(!s){if(action===1 || action===3 || action===4 || action===5)report("Choose an engine for slot "+(selected+1)+" before recording.");return;}
    if(action===4 || action===5){s.take.mode=action===5?"replace":"overdub";onMode(s.take.mode);}
    else if(action===2){if(s.take.state!=="input")transport(!running);}
    else if(action===3)s.take.arm(true);
    else if(s.take.state!=="idle"){s.take.finish();save();}
    else{s.take.arm();if(running)s.take.start();}
    if(rollEngines.includes(s.type) && selected>=2 && (s.take.state!=="idle" || action===1 || action===3 || editView))openRoll(s);
    else if(editView)showRoll(s.take);
    report("Track "+(selected+1)+" ("+(engineNames[s.type]||"Engine")+") · "+s.take.state.toUpperCase()+" · "+s.take.mode+(s.take.state==="record"?(s.take.fixedLoop?" · fixed loop":" · growing take"):""));
  }
  /* Undo the selected synth lane's last Overdub/Replace pass (ROADMAP slice 1). Stopped, it lands
   * at once; playing, at the next bar line, so the drums and the other lanes never skip. The FM-1
   * band (SysEx 108) holds "Undo at next bar" in amber, then shows the result for 1.5 s. */
  let undoing=null;
  function undoTake(){
    const index=selected,s=slots[index],name="Engine "+(index+1);
    if(!s || s.type===drum || index<2)return false;
    if(s.take.state!=="idle"){record(1);return false;}   // armed or recording: a hold finishes the pass like a tap
    const tell=(kind,text)=>{fm.send(bandMessage(kind,text));report(text);};
    const result=s.take.requestUndo(applied=>{
      if(undoing===s)undoing=null;
      if(closed || slots[index]!==s)return;
      if(applied){save();if(editView && selected===index)showRoll(s.take);}
      tell(1,applied?"Undid last take - "+name:"Undo skipped - "+name+" changed");
    });
    if(result==="queued"){undoing=s;tell(0,"Undo at next bar - "+name);}
    else if(!result)tell(1,"Nothing to undo - "+name);
    return result;
  }
  // A queued undo dies with its lane (project change, reassignment, bridge stop). Give the band back.
  function dropUndo(){
    if(!undoing)return;
    undoing=null;
    try{fm.send(bandMessage(0,launcher?.pending?launcher.status():""));}catch{}   // the port may already be gone
  }
  const track8Owner=()=>hosted?.track8Module?.()??null;
  function track8Wait(index){
    if(index!==7)return "";
    const state=hosted?.track8State?.();
    return state==="checking"?"Checking Track 8 engine.":
      state==="unverified"?"Track 8 engine unverified. Try again to check.":"";
  }
  function assignmentRefusal(index,type){
    const waiting=track8Wait(index);
    if(waiting)return waiting;
    const owner=track8Owner();
    if(!owner||index!==7)return "";
    if(owner==="Formant" && type===formant && hosted?.available())return "";
    return "Track 8 is reserved for "+owner+(owner==="Formant"&&hosted?.available()?".":"; no bridge controls.");
  }
  function announceTrack8(message){report(message);fm.send(bandMessage(1,message));}
  function refuseAssignment(message){
    browsing=0;display();announceTrack8(message);
    if(selected===7 && hosted?.track8State?.()==="unverified")hosted.retryTrack8Status?.();
    return false;
  }
  function track8StatusChanged(){
    if(selected!==7||!key||deferredProject)return;
    if(browsing){browsing=0;display();}
    const message=track8Wait(7)||(track8Owner()?"Track 8: "+track8Owner()+".":"Track 8: samples only.");
    announceTrack8(message);
  }
  function assign(type){
    const refusal=assignmentRefusal(selected,type);
    if(refusal)return refuseAssignment(refusal);
    const old=slots[selected];
    if(type===formant && (!hosted?.available() || slots.some((s,i)=>i!==selected && s?.type===formant))){
      browsing=0;display();report("Formant needs the active pack engine and one free assignment.");return false;
    }
    if(!old || old.type!==type){
      hosted?.leave();releaseLive();
      if(old){if(undoing===old)dropUndo();old.take.finish();old.take.silence();}
      const slot=make(selected,type,old?.take.phrase);
      if(old)switchAutomation(slot.take.phrase,old.type,type);
      if(old)slot.take.origin=old.take.origin;
      onReassign(selected+1);slots[selected]=slot;arpModes[selected]=0;configure(selected,slot);save();sendArpMode(selected);
    }
    browsing=0;display();return true;
  }
  function receiveFM(d){
    if(header.every((v,i)=>v===d[i]) && d[4]===109 && d.at(-1)===247){
      if(d.length===8 && d[5]===127 && d[6]===1){
        arpCapable=true;hosted?.enableLiveArp?.();
        publishArpModes();
      }else if(arpCapable && key && !closed && !deferredProject && !browsing &&
               d[5]===rackFocus && kindAt(d[5])===d[6] && liveArpKinds.includes(d[6])){
        if(d.length===9 && inRange(d[7],4) && arpModes[d[5]]!==d[7]){
          arpModes[d[5]]=d[7];save();
        }else if(d.length===10 && d[6]===formant && inRange(d[7],128) && inRange(d[8],128)){
          hosted?.arpNote?.(d[5],d[7],d[8]);
        }
      }
      return true;
    }
    if(d.length===7 && header.every((v,i)=>v===d[i]) && d[4]===88 && d[5]<=4 && d[6]===247){fmOctave=d[5];return true;}
    if(d.length===7 && header.every((v,i)=>v===d[i]) && d[4]===99 && d[5]<=1 && d[6]===247){
      localOrgan=!!d[5];return true;
    }
    if(d.length===8 && d[7]===247 && header.every((v,i)=>d[i]===v) && d[4]===66){
      project();
      if(key && d[5]===selected && selected>=2 && assignable.includes(d[6])){
        const refusal=assignmentRefusal(selected,d[6]);
        if(refusal)refuseAssignment(refusal);
        else if((!slots[selected] || browsing) && assign(d[6]))report("Assigned engine "+(selected+1)+".");
      }
      return true;
    }
    if(d.length===12 && header.every((v,i)=>d[i]===v) && d[4]===75 && d[11]===247){
      const index=d[5],slot=slots[index],count=d[8]+128*d[9]+16384*d[10];
      if(slot?.type===resample && readClip && count<=32768){
        const rev=slot.revision=d[6]+128*d[7];
        const capture=async()=>{
          const clip=count?encodeClip(await readClip(index,[d[6],d[7]],count)):undefined;
          if(!closed && slots[index]===slot && slot.revision===rev){slot.clip=clip;save();}
        };
        delete slot.transferError;
        const job=capture().catch(e=>{if(slot.revision===rev)slot.transferError=e;throw e;});
        captures.add(job);
        job.then(()=>{
          captures.delete(job);
          if(!closed && !captures.size && !deferredProject)report("Resample transfer finished.");
        },()=>captures.delete(job));
        monitor(job);
        if(captures.size===1)report("Copying resample from FM-1…");
      }
      return true;
    }
    if(d.length===11 && d[4]===82 && d[10]===247 && header.every((v,i)=>v===d[i])){
      const [pack,project,index,cc,value]=Array.from(d.slice(5,10));
      const lane=slots[index];
      if(!closed && !deferredProject && key===`CircuitBuddy.Slots.${pack}.${project}` &&
         index>=2 && index<8 && lane?.type===synth &&
         (cc===93 && inRange(value,4) || cc===74 && inRange(value,128))){
        const field=wtsCC.indexOf(cc);
        if(lane.patch[field]!==value){lane.patch[field]=value;save();}
      }
      return true;
    }
    if((d[0]===190 || d[0]===176 && d[1]===22) && wtsCC.includes(d[1]) && (primary || slots[selected]?.type===synth)){
      const patch=primary?primaryPatch:slots[selected].patch;
      if(patch[wtsCC.indexOf(d[1])]!==d[2]){patch[wtsCC.indexOf(d[1])]=d[2];save();}
      if(!primary)slots[selected].take.control(d[1],d[2]);
      return !primary;
    }
    if((d[0]&240)===176 && d[1]===123){panic();return true;}
    if(selected<2)return false;
    const s=slots[selected];
    if((d.length===9 || d.length===10) && header.every((v,i)=>d[i]===v) && d[4]===85){
      if(s?.type===synth && selected===d[5] && focus?.step===d[6] && focus.pitch===d[7]){
        const hit=s.take.pitches(focus.bar*16+focus.step).find(n=>n.pitch===focus.pitch);
        if(hit){if(d.length===9)delete hit.scan;else hit.scan=d[8];save();showRoll(s.take);}
      }
      return true;
    }
    if(d.length===11 && header.every((v,i)=>d[i]===v) && d[4]===89 && d[5]===selected && s){
      const bar=focus?.bar??gridBar(s.take),step=d[6],pitch=d[7],param=d[8],delta=d[9]-64;
      const voices=s.take.pitches(bar*16+step),n=voices.find(v=>v.pitch===pitch);
      if(n){
        if(param===1)n.gate=Math.max(1,Math.min(16383,n.gate+delta));
        else if(param===2)n.velocity=Math.max(1,Math.min(127,n.velocity+delta));
        else if(param===3){const next=Math.max(29,Math.min(103,n.pitch+delta));if(!voices.some(v=>v!==n && v.pitch===next)){n.pitch=next;if(focus)focus.pitch=next;}}
        s.take.polyBar=-1;save();showRoll(s.take);
      }
      return true;
    }
    // SELECT (8 bytes) picks a step; FM-1 K1 left/right and K2 up/down (9 bytes) add the chosen pitch of a chord.
    if((d.length===8 || d.length===9) && header.every((v,i)=>d[i]===v) && d[4]===90 && d[5]===selected && s){
      // The FM-1 is browsing the displayed frame, which can stay on an earlier
      // bar once a note is selected. Never resolve that gesture against the clock.
      const bar=displayedBar(s.take),step=d[6],voices=step<16?s.take.pitches(bar*16+step):[];
      const n=d.length===9?voices.find(v=>v.pitch===d[7]):voices[0];
      if(n){
        // A browse selection is not a held Rhythm pad; do not accumulate old
        // selections in HeldSteps where a later release could resurrect them.
        focus={keyPitch:n.pitch,pitch:n.pitch,step,bar};editView=true;showRoll(s.take);
      }else if(editView){polyStamp="";showRoll(s.take);}
      return true;
    }
    if(d.length===9 && header.every((v,i)=>d[i]===v) && d[4]===91 && d[5]===selected && s){
      const bar=displayedBar(s.take),step=d[6],pitch=d[7];
      if(step>=16 || !s.take.pitches(bar*16+step).some(n=>n.pitch===pitch)){
        if(editView){polyStamp="";showRoll(s.take);}return true;
      }
      if(!focus || focus.step!==step || focus.pitch!==pitch)focus={keyPitch:pitch,pitch,step,bar};
      jumpCRToNote();
      return true;
    }
    if(d[0]===240 && (d.length===11 || d.length===17) && header.every((b,i)=>b===d[i]) && d[4]===73 && d[5]===selected && s?.type===bass){
      // 17 bytes: all ten fields. 11: an FM-1 from before the 303-class engine; the extras stay as they sound.
      const fields=Array.from(d.slice(6,d.length-1)),patch=fields.length===4?[...fields,...s.current.slice(4)]:fields;
      if(validBassPatch(patch)){if(s.patch?.length!==10)s.patch=fullBassPatch(validBassPatch(s.patch)?s.patch:s.current);editPatch(s,patch);}
      return true;
    }
    if(d.length===9 && header.every((b,i)=>b===d[i]) && d[4]===97 && d[5]===selected && d[8]===247 && s?.type===organ){
      const patch=Array.from(d.slice(6,8));if(validOrganPatch(patch))editPatch(s,patch);
      return true;
    }
    if(d[0]===240 && d.length===11 && header.every((b,i)=>b===d[i]) && d[4]===84 && d[5]===selected && s?.type===fmSynth){
      const patch=Array.from(d.slice(6,10));if(validFMPatch(patch))editPatch(s,patch);return true;
    }
    if(d[0]===240 && d.length===11 && header.every((b,i)=>b===d[i]) && d[4]===95 && d[5]===selected && s?.type===chord){
      const patch=Array.from(d.slice(6,10));if(validChordPatch(patch))editPatch(s,patch);return true;
    }
    if(d[0]===158||d[0]===142){if(s && s.type!==drum){console.info("[engine-slots] fm key",{selected,pitch:d[1],vel:d[0]===158?d[2]:0,state:s.take.state});if(d[0]===158 && d[2])inputTrigger();s.take.key(d[1],d[0]===158?d[2]:0);if(rollEngines.includes(s.type) && s.take.state==="record")openRoll(s);else if(editView)showRoll(s.take);}return true;}
    if(d[0]===175 && d[1]===117 && d[2]===6){undoTake();return true;}   // FM-1: hold REC (docs/FM1_PANEL_CONTROLS.md#undo-the-last-take)
    if(d[0]===175 && d[1]===117 && d[2]>=1 && d[2]<=15 && d[2]%10>=1 && d[2]%10<=5){record(d[2]%10);return true;}
    return false;
  }
  function receiveCR(d,dashboard=false){
    if((d[0]&240)===176 && d[1]===123){panic();return true;}
    if(d.length===3 && d[0]===175 && d[1]===92){
      const slot=d[2];
      if(!closed && !deferredProject && key && !browsing && slot===rackFocus &&
         (slot===1?primary:slot>=2 && slot<=7 && slot===selected)){
        const kind=kindAt(slot);
        if(kind===bass)fm.send([...header,109,slot,247]);
        else if(arpCapable && liveArpKinds.includes(kind) && (kind!==formant || hosted?.available()))
          fm.send([...header,109,slot,kind,247]);
      }
      return true;
    }
    const relativeStart=d[0]===175 && d[1]===111;
    const absoluteStart=(d[0]&240)===176 && d[1]===22;
    if(localOrgan && (relativeStart || absoluteStart)){
      fm.send([...header,relativeStart?101:100,d[2],247]);return true;
    }
    if(d[0]===164 && slots[rackFocus]?.kit && d[1]<8)return finger(d[1],d[2],rackFocus);
    if(d[0]===175 && (d[1]===114 || d[1]===113) && slots[rackFocus]?.kit){
      const mask=d[1]===114?(rhythmHeld&128)|d[2]:(rhythmHeld&127)|((d[2]&1)<<7),pressed=mask&~rhythmHeld;
      rhythmHeld=mask;
      if(pressed)holdPadHit(31-Math.clz32(pressed),rackFocus);
      else if(!(mask>>rhythmPad&1)){
        // Releasing the target must not redirect the next turn to its base
        // sound while another pad is still held. Use the same tie order.
        if(mask)holdPadHit(31-Math.clz32(mask),rackFocus);
        else{releaseKitHit();rhythmPad=-1;}
      }
      return false;   // the drum panel also follows the held pads
    }
    // Buddy Grid: hold Patterns, tap a section pad (1 Verse, 2 Fill), or the waiting one again to cancel.
    if(d[0]===175 && d[1]===120){
      const l=launcher;
      if(!l)report("Press Play to cue a section.");
      else if(d[2]?cueSection(l,sectionNames[d[2]-1])===null:!l.cancel())report("No section cued · "+l.status());
      else if(!d[2])report(l.status());
      return true;
    }
    if(d[0]===175 && d[1]===110){kitBars=d[2];publishRack();return true;}
    if(deferredProject && d[0]<248){return false;}
    if(d[0]===175 && d[1]===108){
      const index=d[2]>>2,action=d[2]&3;
      if(index!==selected || selected<2 || !key)return true;
      if(action===2){if(browsing)assign(browsing);}
      else if(index===7 && (track8Owner()||track8Wait(index))){
        const refusal=assignmentRefusal(index,formant);
        if(refusal){if(action===3 || browsing)refuseAssignment(refusal);}
        else{
          browsing=formant;hosted?.leave();
          fm.send([...header,67,index,browsing,247]);
        }
      }else if(action===3){
        browsing=slots[selected]?.type || (index===2?resample:drum);
        hosted?.leave();
        console.info("[engine-slots] open picker cmd 67",{index,browsing});
        fm.send([...header,67,index,browsing,247]);
      }else if(action<2){
        const current=browsing || slots[selected]?.type || (index===2?resample:drum);
        const next=assignable.indexOf(current)+(action?1:-1);
        const last=assignable.length-(hosted?.available()?1:2);
        browsing=assignable[Math.max(0,Math.min(last,next))];
        hosted?.leave();
        fm.send([...header,67,index,browsing,247]);
      }
      return true;
    }
    if((relativeStart || absoluteStart) && slots[selected]?.type===organ){
      const lane=slots[selected];
      const speed=relativeStart?Math.max(0,Math.min(127,lane.current[1]+d[2]-64)):d[2];
      if(lane.current[1]!==speed){
        editPatch(lane,[lane.current[0],speed]);fm.send([...header,98,selected,...lane.current,247]);
      }
      return true;
    }
    if((relativeStart || absoluteStart) && slots[selected]?.type===synth){
      if(editView && focus)return true;
      const slot=slots[selected];
      const scan=relativeStart?Math.max(0,Math.min(127,slot.patch[0]+d[2]-64)):d[2];
      if(relativeStart && scan===slot.patch[0])return true;
      slot.patch[0]=scan;slot.take.control(22,scan);
      fm.send([...header,82,selected,22,scan,247]);save();return true;
    }
    if(relativeStart && slots[rackFocus]?.kit){editKitSound("start",d[2]-64,rackFocus);return true;}
    if(relativeStart)return true;
    if(d[0]===207){leave();return false;}
    if(d[0]>=248){
      if([248,250,251,252].includes(d[0]))fm.send([d[0]]);
      if(d[0]===250){tick=-1;running=true;}else if(d[0]===251)running=true;
      else if(d[0]===252)running=false;else if(d[0]===248 && running)tick++;
      if(d[0]===250 && !launcher)sections();   // the synth tracks assigned at Start; a Buddy Grid cue needs its bar count
      const cueEvent=launcher?.clock(d[0],"Rhythm");
      if(cueEvent && cueEvent.kind!=="cued")report(launcher.status());
      for(const s of slots)if(s){
        const previous=s.take.state;
        s.take.clock(d[0]);
        if(d[0]===252 && previous!=="idle"){
          s.take.finish();save();
          if(s===slots[selected]){
            if(rollEngines.includes(s.type) && selected>=2 && previous==="record")openRoll(s);
            report("Track "+(selected+1)+" ("+(engineNames[s.type]||"Engine")+")"+(previous==="record"?" · take saved in bridge":" · disarmed"));
          }
        }else if(s===slots[selected] && previous==="armed" && s.take.state==="record"){
          if(rollEngines.includes(s.type) && selected>=2)openRoll(s);
          report("Track "+(selected+1)+" ("+(engineNames[s.type]||"Engine")+") · RECORD · "+s.take.mode+(s.take.fixedLoop?" · fixed loop":" · growing take"));
        }
      }
      const recording=slots[selected];
      if(recording?.take.state==="record" && recording.publishedBars!==recording.take.phrase.bars){
        recording.publishedBars=recording.take.phrase.bars;publishRack();
      }
      if(editView && slots[selected] && [synth,bass,chord,fmSynth,organ,formant].includes(slots[selected].type))showRoll(slots[selected].take);
      return false;
    }
    if(d[0]===175 && d[1]===119){
      project();
      if(dashboard)editView=false;
      if(d[2]>=10 && d[2]<=15 && selected===d[2]-8){
        if(dashboard || (slots[selected]?.type===formant && !browsing))display();
        return true;
      }
      leave();
      rackFocus=d[2]>=9?d[2]-8:0;publishRack();
      primary=d[2]===9;
      if(d[2]<10)fm.send([...header,65,d[2]===9?1:0,d[2]===9?2:1,247]);
      if(slots[rackFocus]?.kit)kit.usePrimaryPads?.(slots[rackFocus].kit,saveKitRefs);
      if(dashboard && rackFocus===0 && key){
        const k=kitState(0);
        kit.showKit(0,0,k.pads.map(i=>k.sounds[i]),k);
        return true;
      }
      if(d[2]>=10 && d[2]<=15){
        selected=d[2]-8;
        if(key){
          display();const lane=slots[selected],waiting=track8Wait(selected);
          if(waiting)announceTrack8(waiting);
          else report("Track "+(selected+1)+" · "+(lane?(engineNames[lane.type]||"Engine")+(lane.take.state!=="idle"?" · "+lane.take.state.toUpperCase():""):"Empty (choose an engine)"));
        }else report("Follow the current project before assigning an engine.");
        return true;
      }
    }
    // Older projects keep their primary WTS notes on native track seven.
    // Capture its drum separately when the companion reports a hit on that lane.
    if(d[0]===162){
      const lane=slots[0]?.take,n=lane?.pitches(d[1]).find(n=>n.pitch===recordNote+6);
      if(n){n.velocity=Math.max(1,Math.min(127,n.velocity+d[2]-64));save();}return true;
    }
    if(d[0]===163){
      project();if(!key)return true;
      const lane=(slots[0]??=make(0,drum)).take,step=d[1];
      lane.phrase.bars=Math.max(lane.phrase.bars,1+Math.floor(step/16));
      const keep=lane.pitches(step).filter(n=>n.pitch!==recordNote+6);
      if(d[2])keep.push({pitch:recordNote+6,velocity:d[2],gate:5});
      lane.store(step,keep);save();return true;
    }
    if((d[0]&240)===176 && d[1]===123){panic();return true;}
    if(selected<2)return false;
    if(d[0]===175 && d[1]===109){record(d[2]);return true;}
    const lane=slots[selected];
    if(d[0]===173 && lane){
      if(d[1]===103){if(editView)display();viewStamp=polyStamp="";editView=false;focus=null;heldSteps.clear();viewEpoch++;return true;}
      if(d[1]===104)base=d[2];
      if(d[1]===107)pinned=d[2]?(pinned??displayedBar(lane.take)):null;
      if(d[1]===108){jumpCRToNote();return true;}
      if(!editView && [synth,bass,chord,fmSynth,organ,formant].includes(lane.type)){fm.send([...header,65,selected,lane.type,247]);viewStamp=polyStamp="";}
      editView=true;if([synth,bass,chord,fmSynth,organ,formant].includes(lane.type))showRoll(lane.take);return true;
    }
    if(d[0]>=166 && d[0]<=172 && lane){
      const take=lane.take, pitch=lane.type===drum?recordNote+(d[1]-base):d[1];
      if(d[0]===170){focus=d[2]?heldSteps.select(pitch,d[2]-1,gridBar(take)):heldSteps.release(pitch);if(focus && d[2])focus.pad=true;}
      else if(d[0]===172)focus=heldSteps.release(pitch,d[2]-1);
      else if(d[0]===171){const step=heldSteps.select(pitch,d[2]-1,gridBar(take)).bar*16+d[2]-1;take.toggle(step,pitch);save();}
      else if(focus && (focus.pitch===pitch || focus.keyPitch===pitch)){
        const voices=take.pitches(focus.bar*16+focus.step),n=voices.find(v=>v.pitch===focus.pitch);
        if(n){const delta=d[2]-64;
          if(d[0]===169)n.gate=Math.max(1,d[2]);
          if(d[0]===168)n.gate=Math.max(1,Math.min(16383,n.gate+delta));
          if(d[0]===167)n.velocity=Math.max(1,Math.min(127,n.velocity+delta));
          if(d[0]===166){const next=Math.max(29,Math.min(103,n.pitch+delta));if(!voices.some(v=>v!==n && v.pitch===next))focus.pitch=n.pitch=next;}
          take.polyBar=-1;save();}
      }
      editView=true;if([synth,bass,chord,fmSynth,organ,formant].includes(lane.type))showRoll(take);return true;
    }
    if(d[0]===165){
      // Buddy Grid keyboard on a synth slot (docs/SYNTH_PADS.md): note 24 + 12 x shift + key.
      // Its lower C sits two octaves below the FM-1's lowest key, so the two together span four octaves.
      const s=slots[selected];if(!s)return true;
      const pitch=d[2]?Math.max(29,Math.min(103,29+12*(fmOctave-2)+d[1]-24)):pianoNotes.get(d[1]);
      if(d[2])pianoNotes.set(d[1],pitch);else pianoNotes.delete(d[1]);
      if(pitch===undefined)return true;
      if(s.type===drum){const p=(pitch-29)%8;kit.drumNote(p,d[2],s.samples?.[p]);kit.showKit(p,d[2]?1<<p:0,s.samples);}
      else splitNote(selected,s.type,pitch,d[2]);
      console.info("[engine-slots] cr key",{selected,pitch,vel:d[2],state:s.take.state});
      if(d[2])inputTrigger();
      s.take.key(pitch,d[2]);
      if(s.take.state==="record" && rollEngines.includes(s.type))openRoll(s);
      else editView=false;
      return true;
    }
    if(d[0]!==164)return false;
    const s=slots[selected];if(!s)return true;
    const pad=d[1],vel=d[2];
    if(pad>=32){
      if(!vel)return true;
      const page=(pad-32)>>5,p=(pad-32)%32,step=page*8+p%8;
      const pitch=s.type===drum?recordNote+(3-(p>>3)):60+3-(p>>3);
      s.take.phrase.bars=Math.max(s.take.phrase.bars,1+Math.floor(step/16));
      s.take.toggle(step,pitch);save();
      if(rollEngines.includes(s.type))openRoll(s);
      report("Engine "+(selected+1)+" · step "+(step+1)+" · "+s.take.pitches(step).length+" notes");
    }else if(pad<8){
      editView=false;
      held=vel?held|(1<<pad):held&~(1<<pad);
      if(s.type===drum){kit.drumNote(pad,vel,s.samples?.[pad]);kit.showKit(pad,held,s.samples);}
      else playNote(s.type,selected,60+pad,vel);
      if(vel)inputTrigger();
      s.take.key((s.type===drum?recordNote:60)+pad,vel);
    }
    return true;
  }
  // Build the live launcher over every assigned synth track ("Engine n"); the
  // drum lane and the primary WTS keep playing whatever section they hold.
  // The FM-1 holds "Live: … / Next: …" while a cue is pending, then shows what happened briefly.
  function cueBand(e){
    if(launcher.pending){fm.send(bandMessage(0,launcher.status()));return;}
    const what=e.kind==="skipped"?"Skipped "+e.section+" - ":e.kind==="cancelled"?"Cancelled - ":"";
    fm.send(bandMessage(1,what+launcher.status()));
  }
  // A lane cued into a section it has never played starts that section from a copy of
  // what it plays now; recording or editing while the section is live changes only it.
  function cueSection(l,section){
    if(section===undefined || section===l.live)return l.cue(section);
    let seeded=false;
    for(let i=2;i<8;i++){
      const name=sectionTrack(i),live=slots[i] && l.phrase(l.live,name,slots[i].take);
      if(!live || l.phrase(section,name))continue;
      const copy=structuredClone(live);
      if(l.store(section,name,copy)){if(section===sectionNames[1])slots[i].fill=copy;seeded=true;}
    }
    if(seeded)save();
    return l.cue(section);
  }
  function sections({names=["Verse","Fill"],initial=names[0],onEvent=()=>{}}={}){
    const tracks={};sectionNames=names;
    for(let i=2;i<8;i++)if(slots[i] && slots[i].type!==drum)tracks[sectionTrack(i)]=slots[i].take;
    launcher=new SectionLauncher({sections:names,initial,tracks,onEvent:e=>{onEvent(e);if(e.kind==="cued")report(launcher.status());cueBand(e);}});
    for(let i=2;i<8;i++)if(slots[i]?.fill && tracks[sectionTrack(i)])launcher.store(names[1],sectionTrack(i),slots[i].fill);
    return launcher;
  }
  function panic(){
    hosted?.leave();
    releaseLive();
    for(const s of slots)if(s)s.take.silence();
    for(let ch=0;ch<16;ch++)fm.send([176+ch,123,0]);
    report("MIDI Panic: All notes off.");
  }
  let clearedBackup=null;
  function currentClearBinding(binding=kit.binding()){
    // A button press may not attach the rack to a different project.
    return !closed && !deferredProject && binding &&
      key===`CircuitBuddy.Slots.${binding.pack}.${binding.project}` ? binding : null;
  }
  function clearProject({keepEngines=true}={}){
    if(captures.size)return false;
    const b=currentClearBinding();
    if(!b){report("Follow a Rhythm project before clearing its Buddy arrangement.");return false;}
    clearedBackup={key,saved:snapshot()};
    resetLauncher();
    kit.clearPrimaryPads?.();
    dropUndo();leave();
    for(const s of slots)if(s)s.take.silence();
    if(keepEngines){
      slots=slots.map((s,i)=>{
        if(!s || i===1)return null;
        return make(i,s.type,blankPhrase(),s.patch,undefined,s.samples,s.kit);
      });
      for(let i=2;i<8;i++)configure(i,slots[i]);
    }else{
      slots=[];primaryPatch=initialWTS();arpModes.fill(0);kitSounds.fill(0);
      fm.send([...header,80,b.pack,b.project,1,247]);
      fm.send([...header,81,1,...primaryPatch,247]);
      for(let i=2;i<8;i++)configure(i,null);
    }
    save();publishArpModes();prepareDrumKits();
    report(keepEngines?"Cleared project patterns (kept engines).":"Full cleared project to blank state.");
    return true;
  }
  function restore(saved){
    project();if(!key)return;
    validateSlots(saved);
    clearedBackup=null; // The restored arrangement replaces the previous clear history.
    resetLauncher();
    kit.clearPrimaryPads?.();
    const b=kit.binding();
    fm.send([...header,80,b.pack,b.project,1,247]);
    primaryPatch=saved[1]?.patch.slice()||initialWTS();
    fm.send([...header,81,1,...primaryPatch,247]);
    dropUndo();leave();for(const s of slots)if(s)s.take.silence();
    slots=saved.map((s,i)=>{
      if(!s || i===1)return null;
      const lane=make(i,s.type,s.phrase,s.patch,s.clip,s.samples,s.kit);
      if(s.fill)lane.fill=structuredClone(s.fill);
      return lane;
    });
    for(let i=2;i<8;i++)configure(i,slots[i]);
    loadArpModes(saved);save();publishArpModes();prepareDrumKits();
  }
  function undoClearProject(){
    if(captures.size)return false;
    if(!currentClearBinding() || !clearedBackup || clearedBackup.key!==key)return false;
    const saved=clearedBackup.saved;
    clearedBackup=null;
    restore(saved);
    report("Restored cleared project.");
    return true;
  }
  function statusSummary(){
    const s=selected>=0?slots[selected]:null;
    const binding=kit.binding?.()??null, following=Boolean(currentClearBinding(binding));
    const canClear=following && !captures.size;
    return {
      following,
      copyingResample:captures.size>0,
      binding,
      canClear,
      track:selected>=0?selected+1:rackFocus>=0?rackFocus+1:null,
      engine:s?(engineNames[s.type]||"Engine"):rackFocus===1?"WTS":rackFocus===0?"Drum Kit":null,
      recordState:s?s.take.state:"idle",
      mode:s?s.take.mode:null,
      editView,
      canUndoClear:!!(canClear && clearedBackup && clearedBackup.key===key),
    };
  }
  return {sections,receiveFM,receiveCR,project,snapshot,primarySnapshotFor,settled,inputTrigger,undo:undoTake,primaryBars,primarySplit:(pitch,vel)=>splitNote(1,synth,pitch,vel),kitState,setKit,finger,strikeSound,toggleKitStep,
    panic,clearProject,undoClearProject,statusSummary,jumpCRToNote,track8StatusChanged,
    arpReturnTarget(number){
      const i=number-1,slot=slots[i],scope=kit.binding(),kind=slot?.type;
      const sameSlot=()=>!closed && slots[i]===slot;
      const current=()=>sameSlot() && !!scope && kit.binding()===scope && !deferredProject && i!==rackFocus && i!==selected &&
        slot.take.state==="idle" &&
        ["notes","chords","automation"].every(f=>!Object.keys(slot.take.phrase[f]??{}).length);
      if(!Number.isInteger(number) || i<2 || i>7 || ![bass,chord,fmSynth,organ].includes(kind) || !current())return null;
      return {current,note:(pitch,vel)=>{if(current())playNote(kind,i,pitch,vel);},
        release:pitch=>{if(sameSlot())playNote(kind,i,pitch,0);}};
    },
    hostedControl(index,cc,value,previous){
      if(index===selected && slots[index]?.type===formant)slots[index].take.control(cc===22?24:cc,value,previous);
    },
    holdKitHit,releaseKitHit,selectKitSound,editKitSound,editFocusedKitSound,clearKitLock,kitFocused:()=>!!slots[rackFocus]?.kit,mode(value){if(selected<2)return false;record(value==="replace"?5:4);return true;},restore,stop(){
    // A pending cue's amber band (108 kind 0) stays until replaced; nothing will replace it after Stop, so clear it.
    if(launcher?.pending || undoing)try{fm.send(bandMessage(0,""));}catch{}   // the port may already be gone
    for(let i=2;i<slots.length;i++)if(slots[i] && slots[i].take.state!=="idle"){
      try{fm.send([...header,110,i,slots[i].type,0,247]);}catch{/* The port may already be gone. */}
    }
    undoing=null;closed=true;leave();for(const s of slots)if(s)s.take.silence();save();}};
}
