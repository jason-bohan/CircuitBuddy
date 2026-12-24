import {tempoGrid} from "./rhythm-tempo-grid.js";
import {DEFAULT_REVERB_PRESET,REVERB_PRESETS,DEFAULT_DELAY_PRESET,DELAY_PRESETS} from "./rhythm-sends.js";
import {beatMatchOptions,validBeatMatch} from "./rhythm-beat-match.js";
import {sliceUnits,sliceCounts as stockSliceCounts,sliceTrimKey,defaultSliceTrim,validSliceTrims,liveSliceOffset,recordLiveSliceMark,liveSliceTrims} from "./rhythm-slices.js";
import {DrumPadStepClock,repeatWindowEdits} from "./rhythm-live-drum-record.js";
import {drumRecordPosition,writeDrumRecordTap,writeSampleFlipRecordTap,writeKeyboardRecordTap} from "./rhythm-record-quantise.js";
import {RhythmNoteRepeat,rhythmRepeatRates} from "./rhythm-note-repeat.js";
import {stockTuneByte,stockTuneStep} from "./rhythm-macros.js";
import {validStockMacroAutomation,stockMacroAt,applyStockMacroPoint,stockPreviewMacroPoints,stockPreviewMixerPoints,clearStockMacroPoint,StockMacroClearGesture,StockMacroLiveCapture,writeStockMacroPoints,validStockMixerAutomation,stockMixerAudioPoint,writeStockMixerPoints,clearStockMixerPoint} from "./rhythm-stock-automation.js";
import {simulatorPacks,bindSongLibrary} from "./simulator-packs.js";
import {nativeGrid} from "./native-grid.js";
import {BuddyPresetCache} from "./buddy-play-preload.js";
import {motionNames,laneLabel,motionPoint,editMotion,placePoint} from "./buddy-play-motion.js";
import {buddyPlayPanel} from "./buddy-play-panel.js";
import {controlNames,controlValue,defaultPatch,validPatch} from "./buddy-play-voice.js";
import {bindHeldButton} from "./rhythm-gestures.js";
import {TapTempo} from "./tap-tempo.js";
import {prepareRhythmResample,startRhythmResample,resampleSeconds,rhythmResampleWav,fixedResampleSteps,fixedResampleSeconds,attenuateSampleRecInput} from "./rhythm-resample.js";
import {RhythmMetronome} from "./rhythm-metronome.js";
import {RhythmPatternOrder,rhythmPlayOrderKeys,rhythmPlayOrders,rhythmSyncLabels,rhythmSyncUnits,
  rhythmDefaultSyncRate,rhythmTimeAt,rhythmUnitsPerStep} from "./rhythm-pattern-order.js";
import {bloomTakes,pressureBloom,validBloomRegions,motionKnobs,validPadMotion} from "./pressure-bloom.js";
import {bindCuePads} from "./lab-cue-pads.js";
import {LabSectionCue,fillSnareVelocity} from "./lab-section-cue.js";
import {NativeWtsRoll} from "./native-wts-roll.js";
import {BEAT_REPEAT_DIVISIONS,BEAT_REPEAT_PAD,DEFAULT_GRID_SLOTS,GRID_TYPE_CODES,GridPerformance,GridTypeAudition,LATCH_PAD,PHASER_PAD,PHASER_VARIANTS,REVERSER_DIVISIONS,REVERSER_PAD,VINYL_PAD,VINYL_VARIANTS,gridFamilyDivisions,gridLatchMatchesMap,gridLatchSnapshot,gridLayoutKey,gridPreset,validGridSlots,validStockGridLatch} from "./rhythm-grid-performance.js";
import {defaultTape,tapeKnobBanks,tapeParameters,validTape} from "./wts-tape.js";
import {defaultScan} from "./jacquard.js";
import {defaultWtsUnison} from "./wts-unison.js";
import {defaultOrgan, registrations} from "./organ.js";
import {applyOrganNotes,chorusSweep,keyboardDisplay,updateDrawbarDisplay} from "./organ-panel.js";
import {LabRings} from "./lab-rings.js";
import {OrganLoop} from "./organ-loop.js";
import {organRollEditor} from "./organ-roll.js";
import {buddyPlayRoll} from "./buddy-play-roll.js";
import {setupHardwareMidi} from "./hardware-midi.js";
import {AudioRig} from "./audio.js";
import {createBassAudio} from "./bass-audio.js";
import {drawDisplay,sectionColors,trackTwoChoices} from "./display.js";
import {menus} from "./menus.js";
import {rhythmEngineChoices} from "./arrhythmia-engine-choices.js";
import {createArp,arpModes} from "./fm1-arp.js";
import {FxLockStore,FxLockSession,serializeFxSong,restoreFxSong} from "./fx-locks.js";
const $=id=>document.getElementById(id),clamp=(v,lo,hi)=>Math.max(lo,Math.min(hi,v));
const names=["Kick","Snare","Hat","Perc","Bass","Clap","Tom","Ride"];
const colours=["#ffa977","#80d3ff","#8ce5a6","#e1b2ff","#ff878c","#f1ce80","#a3b6ff","#82d9ce"];
const macros=["Tune","Start","Length","Slope","Distortion","HP Filter","LP Filter","Resonance"],defaults=[64,0,127,64,0,0,127,0];
const stride=64;
let patternLength=16,stockSwing=50,swingReturn=null;
const storage="circuitbuddy.pattern.v3",rig=new AudioRig({stockSampleTuning:()=>!buddyPlayRack&&!modulePanel,sideChainSourceActive:lane=>!tracks[lane].mute,
 stockBeatMatchRate:(lane,sound)=>activeBeatMatch(tracks[lane],sound)?.rate}),pad=[],trackKeys=[],cancelTrackKeys=[],dials=[];
let fxLocks=new FxLockStore(),fxLockSession=new FxLockSession(fxLocks);
const trackHoldMS=500;
let tempoPress=null,tempoPeekGrid=null;
let trackPress=null,clearHeld=false,clearNext=false,stockClickEnabled=false;
const stockMetronome=new RhythmMetronome();
const clickLevelKey="circuitbuddy.rhythm.clickLevel";
let stockClickLevel=100;
const stickyShiftKey="circuitbuddy.stock.sticky-shift",padBrightnessKey="circuitbuddy.stock.pad-brightness";
let stockStickyShift=false,stockPadDimmed=false;
try{stockStickyShift=localStorage.getItem(stickyShiftKey)==="1";stockPadDimmed=localStorage.getItem(padBrightnessKey)==="half";}catch{}
let setupPreviousView=null,stickyShiftLatched=false;
try{
 const saved=localStorage.getItem(clickLevelKey);
 if(saved!==null&&/^\d{1,3}$/.test(saved)&&Number(saved)<=100)stockClickLevel=Number(saved);
}catch{/* The click still works when browser storage is blocked. */}
let duplicateHeld=false,duplicateArmed=false,duplicateBlocked=false,duplicateSource=null;
let sampleFlipHold=null,samplePreviewEpoch=0,stockSampleFlipRecordArmed=false;
const query=new URLSearchParams(location.search);
const cardMode=query.get("card")==="sim" && query.get("pattern")==="buddy-backbeat";
let modulePanel,nativeEmptySlot=null;
const nativeEmptyActive=()=>nativeEmptySlot!==null&&Boolean(modulePanel?.ownsSelection());
const nativeWtsVoices=new Map();
const nativeWtsRoll=new NativeWtsRoll(([status,pitch,velocity],hit)=>{
 if(status!==158&&status!==142)return;
 const release=nativeWtsVoices.get(pitch);
 if(release){nativeWtsVoices.delete(pitch);release();}
 if(status===158&&velocity&&rig.jacquard)nativeWtsVoices.set(pitch,rig.jacquard.start(pitch,velocity,hit?.scan));
});
const nativeKitLockFields={1:"buddyKitStart",4:"buddyKitDrive",6:"buddyKitCutoff"};
function clearNativeKitLocks(step){for(const field of Object.values(nativeKitLockFields))delete step[field];}
let nativeKitMask=0,nativeKitLane=0,nativeKitStep=null,nativeKitVerseStep=null,nativeKitHeldSection=null;
function clearNativeKitTarget(){nativeKitStep=nativeKitVerseStep=null;nativeKitHeldSection=null;}
function resetNativeKit(){nativeKitMask=0;nativeKitLane=0;clearNativeKitTarget();}
function holdNativeKitLane(lane){
 nativeKitLane=lane;clearNativeKitTarget();nativeKitHeldSection=activeSection();
 if(!nativeKitHeldSection)return;
 const fill=nativeKitHeldSection==="Fill",span=fill?16:patternLength;
 const at=Math.max(0,fill?ringsCursor:cursor)%span;
 // In a Fill, pin the inherited Verse bar as well as the 16-step Fill
 // position. A turn must never edit an inherited Verse object in place.
 const origin=fill?Math.max(0,cursor)-at:0;
 for(let d=0;d<=span/2;d++)for(const near of [at-d,at+d]){
   const step=(near+span)%span,verseStep=(origin+step+patternLength)%patternLength;
   const verse=steps[lane*stride+verseStep],hit=fill?fillStep(lane,step,verse):verse;
   if(hit.on&&!hit.muted){nativeKitStep=step;nativeKitVerseStep=verseStep;return;}
 }
}
function updateNativeKitMask(control,value){
 const next=control===114?(nativeKitMask&128)|value:(nativeKitMask&127)|((value&1)<<7);
 if(next===nativeKitMask)return false;
 const pressed=next&~nativeKitMask;
 nativeKitMask=next;
 if(pressed)holdNativeKitLane(31-Math.clz32(pressed));
 else if(!(next>>nativeKitLane&1)){
   if(next&&nativeKitHeldSection)holdNativeKitLane(31-Math.clz32(next));
   else{if(next)nativeKitLane=31-Math.clz32(next);clearNativeKitTarget();}
 }
 return true;
}
function nativeKitStartTarget(){
 const lane=nativeKitLane,track=tracks[lane],held=Boolean(nativeKitMask);
 const section=held?nativeKitHeldSection:null,step=held?nativeKitStep:null;
 if(held&&(!section||section!==activeSection()||section==="Fill"&&step===null))return null;
 const verse=step===null?null:steps[lane*stride+nativeKitVerseStep];
 const hit=section==="Fill"?fillStep(lane,step,verse):verse;
 if(hit&&(!hit.on||hit.muted))return null;
 const scope=names[track.sound]+(hit?(section==="Fill"?" Fill":"")+" LOCK step "+(step+1):"");
 const values=Object.fromEntries(Object.entries(nativeKitLockFields).map(([index,field])=>[index,hit?.[field]??track.macro[index]]));
 return {slot:1,key:"kit:"+lane+":"+track.sound+":"+(held?section+":"+(step??"held-base")+":"+nativeKitVerseStep:"base"),held,lane,step,section,hit,
   label:scope+" Start",value:values[1],scope,values};
}
let nativeWtsHydrated=false,nativeWtsSaved="[]";
function paintNativeWtsStatus(){
 const status=$("nativeWtsStatus"),count=nativeWtsRoll.count;
 status.hidden=!modulePanel?.ownsSelection()||!count;
 status.textContent=count?"WTS roll"+(trackTwoEngine==="WTS"?"":" parked")+" · "+count+(count===1?" note (":" notes (")+
   (JSON.stringify(nativeWtsRoll.snapshot())===nativeWtsSaved?"saved to simulated card":"unsaved")+")":"";
}
let trackTwoFocus=false, trackTwoEngine="WTS", bassAudio=null, bassCutoff=62, bassResonance=38;
let stagedEngine=null, bassLoad=null;
let trackTwoAssigned=false, restoringBass=null;
const bassKeys=new Map();
function releaseBassKey(id){
 const note=bassKeys.get(id);
 if(note){bassKeys.delete(id);try{note.audio?.noteOff(note.ref);}catch(error){msg(error.message);}}
}
function releaseBassKeys(){
 for(const id of bassKeys.keys())releaseBassKey(id);
}
// Buddy Grid exits before its Save callback. The assignment belongs to the project.
function stopBassSequenced(){
 for(const ref of sequencedBass.values()){try{bassAudio?.noteOff(ref);}catch{}}
 sequencedBass.clear();
 bassLoop.ends.clear();
}
function finishBass(){
 if(!bassArmed)return;
 bassLoop.finish(recordTick());
 bassArmed=false;dirty();
}
function releaseTrackTwoSession(){
 const wasBass=bassFocused();
 trackTwoFocus=false;stagedEngine=bassLoad=restoringBass=null;
 finishBass();liveBass.clear();releaseBassKeys();stopBassSequenced();bassAudio?.dispose();bassAudio=null;
 if(wasBass)syncArpMode();
}
// Opening a card can precede the first audio gesture. Prepare its voice on focus or key-down.
function restoredBassVoice(){
 if(bassAudio)return Promise.resolve(bassAudio);
 if(restoringBass)return restoringBass;
 const request=enable().then(async()=>{
   if(restoringBass!==request)return null;
   const voice=await createBassAudio(rig.ctx,rig.filter);
   if(restoringBass!==request){voice.dispose();return null;}
   voice.setCutoff(bassCutoff);
   voice.setResonance(bassResonance);
   bassAudio=voice;
   return voice;
 }).finally(()=>{if(restoringBass===request)restoringBass=null;});
 restoringBass=request;
 return request;
}
function bassFocused(){return trackTwoFocus&&trackTwoEngine==="Bass";}
function setBassCutoff(value){
 if(!bassFocused())return;
 try{bassAudio?.setCutoff(value);bassCutoff=value;dirty();render();}catch(error){msg(error.message);}
}
function setBassResonance(value){
 if(!bassFocused())return;
 try{bassAudio?.setResonance(value);bassResonance=value;dirty();render();}catch(error){msg(error.message);}
}
let cardBusy=false,cardRevision=0;
const songName=query.get("project")??"Buddy Backbeat";
const packName=query.get("pack")??"00_Buddy";
const backbeat=query.get("pattern")==="buddy-backbeat";
const stockProgram={id:"pressure-bloom",name:"Pressure Bloom",patch:defaultPatch,takes:bloomTakes,macros:controlNames.slice(0,8)};
const keySound=$("keySound"),programs=[stockProgram],programEdits=new Map();
const presetCache=new BuddyPresetCache();
let bloom=presetCache.player(stockProgram),program=stockProgram,requestedProgram=program.id,programRequest=0,catalogReady;
let presetNotice="";
function getPrograms(){
 if(!catalogReady)catalogReady=fetch("/api/play/catalog").then(async response=>{
   if(!response.ok)throw Error("The local Play catalog is unavailable");
   const entries=await response.json();
   if(!Array.isArray(entries))throw Error("The simulator has no local Play catalog");
   const blunt=entries.find(entry=>entry.id==="blunt-force");
   for(const entry of blunt?[blunt,...entries.filter(entry=>entry!==blunt)]:entries){
     programs.push(entry);
     const option=new Option(entry.name+" · "+entry.category,entry.id);
     option.title=entry.source;$("padProgram").add(option);
   }
   return programs;
 }).catch(error=>{catalogReady=null;throw error;});
 return catalogReady;
}
function resetTakeMenu(){
 const menu=$("padTake");menu.replaceChildren();
 for(const [i,take] of program.takes.entries()){
   const text="MIDI "+take.noteStart+"–"+take.noteEnd+" · RR "+(take.rr+1)+(take.velocity?" · Vel "+take.velocity:"");
   menu.add(new Option(text,i));
 }
 $("padTakeLock").checked=bloom.locked;
}
function warmNearbyPresets(){
 if(!cardMode||!padSelected())return;
 getPrograms().then(()=>{
   if(!padSelected())return;
   const i=programs.indexOf(program);
   const neighbors=[programs[i+1],programs[i-1]].filter(Boolean);
   presetCache.warm(program,neighbors,padLoop.notes.length?[...padLoop.notes]:[{pitch:60,velocity:100}],
     text=>{$("presetWarmState").textContent=text;});
 }).catch(()=>{});
}
function installProgram(next,player,buffer,switching=false){
 if(switching)bloom.retire();else bloom.clear();
 bloom=player;program=next;requestedProgram=next.id;padBuffer=buffer;
 resetMotion();
 if(!switching){
   for(const id of livePad.keys())pendingNotes.delete(id);
   livePad.clear();sequencedPad.clear();phraseVoices.clear();padLoop.ends.clear();
 }
 $("padLoadState").textContent="";$("padProgram").value=next.id;resetTakeMenu();bloom.tempo(bpm());
}
function continuePadNotes(buffer){
 const now=rig.ctx.currentTime;
 for(const [knob,value] of Object.entries(heardMacros))bloom.scheduleMacro(+knob,value,now,now);
 for(let step=0;step<=padHead;step++)bloom.playSlides(step);
 for(const [id,v] of phraseVoices){
   if(v.off<=now)continue;
   bloom.attack(rig.ctx,rig.filter,buffer,id,v.note,v.velocity,Math.max(now,v.at),true);
   if(Number.isFinite(v.off))bloom.release(id,v.off);
 }
 for(const [id,v] of livePad)bloom.attack(rig.ctx,rig.filter,buffer,id,v.note,v.velocity,now);
}
async function chooseProgram(id){
 const next=programs.find(p=>p.id===id);
 if(!next||requestedProgram===id&&id!==program.id)return;
 const ticket=++programRequest;requestedProgram=id;
 if(id===program.id){presetNotice="";$("padProgram").value=id;render();return;}
 const player=presetCache.player(next),saved=programEdits.get(id);
 player.setPatch(saved?.patch??next.patch);player.setRegions(saved?.regions);
 try{
   let buffer=null;
   const inputs=()=>[...(clock!==null||starting?padLoop.notes:[]),...Array.from(livePad.values(),v=>({pitch:v.note,velocity:v.velocity}))];
   let notes=inputs();
   if(notes.length&&!notes.every(n=>player.readyNote(n.pitch,n.velocity))){
     presetNotice="Loading "+next.name+"…";$("padProgram").value=id;msg(presetNotice);render();
     await new Promise(resolve=>setTimeout(resolve,120));
   }
   // Include any key pressed while a cold render was pending; released keys
   // are omitted when voices are transferred. No note is sent just to browse.
   while(ticket===programRequest){
     notes=inputs();
     if(!notes.length)break;
     buffer=await player.load(rig.ctx,notes);
     const current=inputs();
     if(current.every(n=>notes.some(old=>old.pitch===n.pitch&&old.velocity===n.velocity)))break;
   }
   if(ticket!==programRequest)return;
   programEdits.set(program.id,{patch:bloom.patch,regions:bloom.regions});
   presetNotice="";installProgram(next,player,buffer,true);
   if(buffer)continuePadNotes(buffer);
   if(clock!==null&&!buffer&&padLoop.notes.length){
     const low=Math.min(...next.takes.map(t=>t.noteStart)),high=Math.max(...next.takes.map(t=>t.noteEnd));
     presetNotice="Play MIDI "+low+"–"+high;
   }
   warmNearbyPresets();
   dirty();render();msg(next.name+(next.source?" · "+next.source:""));
   if(editPage==="padLoop")await loadSelectedTake();
 }catch(error){if(ticket===programRequest){requestedProgram=program.id;$("padProgram").value=program.id;presetNotice="Could not load "+next.name;render();msg(presetNotice+" · "+error.message);}}
}
$("padProgram").onchange=()=>chooseProgram($("padProgram").value);
if(cardMode && query.get("keys")===pressureBloom.slot)getPrograms().catch(()=>{});

$("buddyKeys").hidden=!backbeat;
if(backbeat && [pressureBloom.slot,"drums"].includes(query.get("keys")))keySound.value=query.get("keys");
$("padKeyboard").hidden=keySound.value!==pressureBloom.slot;
const sections=backbeat?new LabSectionCue():null;
let cuePads=null;
// Native Buddy Grid owns its section selection. The ordinary browser lab
// retains its independent, automatic one-bar Fill demonstration.
let guestSection=null,guestCueBar=-1;
const nativeSections=()=>Boolean(modulePanel?.ownsSelection());
const activeSection=()=>nativeSections()?guestSection?.live:sections?.live;
function paintNativeCueStatus(){
 if(!nativeSections())return;
 const cue=$("cueStatus");
 const message=guestSection?"Live: "+guestSection.live+
   (guestSection.pending?" · Next: "+guestSection.pending:""):"Section unknown";
 const text=message+(clock===null?" · Press Play to cue a section":" · Hold Patterns and tap Verse or Fill");
 if(cue.textContent!==text)cue.textContent=text;
 const ready=Boolean(clock!==null&&guestSection&&modulePanel?.canCueSection());
 for(const [id,section] of [["nativeCueVerse","Verse"],["nativeCueFill","Fill"]]){
   const button=$(id);
   button.disabled=!ready;
   button.title=guestSection?.pending?"Cancel queued "+guestSection.pending:
      guestSection?.live===section?section+" is live":"Cue "+section+" for the next bar";
 }
}
function resetGuestSection(){
 guestSection=null;guestCueBar=-1;
 if(nativeSections())paintNativeCueStatus();
}
const seed=backbeat?[[0,8,10],[4,12]]:[[0,8],[4,12],[0,2,4,6,8,10,12,14],[3,15]];
if(backbeat){
 $("tempo").value=100;
 $("status").textContent="Buddy Backbeat · 100 BPM";
}
if(cardMode){
 $("save").textContent="Save project";$("load").textContent="Load card project";
 $("status").textContent=songName+" · Simulated card";
 document.querySelector(".store .hint").textContent="Save project writes to the simulated card. Open song searches all packs. Load card project reloads the current song.";
}
let steps=Array.from({length:8*stride},(_,i)=>({on:seed[Math.floor(i/stride)]?.includes(i%stride)??false,velocity:96,repeats:1}));
let editingFill=false,fillEdits=Array(8*16).fill(null);
function fillStep(lane,tick,verse){
 const column=tick%16,override=fillEdits[lane*16+column];
 if(override)return override;
 const velocity=lane===1&&!verse.on?fillSnareVelocity(column):0;
 return velocity?{on:true,velocity,repeats:1}:verse;
}
const probabilityLevel=hit=>hit.probability??8;
const gateLength=hit=>hit.gate??1;
const stockSampleModes=["one-shot","gated","loop"];
const stockSliceMode=track=>track.sampleNoteMode==="slice";
const stockSliceCount=track=>track.sampleSliceCount??16;
function activeBeatMatch(track,sound=track?.sound){
 const match=track?.sampleBeatMatch;
 return match&&match.sound===sound?match:undefined;
}
function matchesForTrack(track){
 const buffer=rig.drums?.[track.sound],macro=track.macro;
 const seconds=buffer?.duration*(1-macro[1]/128)*(macro[2]+1)/128;
 return beatMatchOptions(seconds,bpm());
}
function selectStockSound(track,sound){
 if(track.sound!==sound)delete track.sampleBeatMatch;
 track.sound=sound;
}
function readSliceTrim(track,sound,count,index){
 return track.sampleSliceTrims?.[sliceTrimKey(sound,count,index)];
}
function slicePlayback(track,sound,slice){
 const trim=readSliceTrim(track,sound,slice.count,slice.index);
 return trim?{...slice,trim}:slice;
}
function dialSliceTrim({lane,sound,count,index}){
 return readSliceTrim(tracks[lane],sound,count,index)??defaultSliceTrim(count,index);
}
function changeSliceTrim(i,target,value){
 const {lane,sound,count,index}=target,track=tracks[lane];
 // A drag is pinned to the source and division it started on.
 if(view!=="SliceNote"||cardBusy||lane!==tr||track.sound!==sound||stockSliceCount(track)!==count||
    Math.max(0,sliceSelected)!==index)return;
 const old=dialSliceTrim(target),trim=[...old],part=i-1;
 trim[part]=clamp(value,part?1:0,sliceUnits-old[1-part]);
 if(trim[part]===old[part])return;
 const key=sliceTrimKey(sound,count,index),equal=defaultSliceTrim(count,index);
 const map={...track.sampleSliceTrims};
 if(trim[0]===equal[0]&&trim[1]===equal[1])delete map[key];else map[key]=trim;
 if(Object.keys(map).length)track.sampleSliceTrims=map;else delete track.sampleSliceTrims;
 dirty();render();
}
function stockAudition(track){
 if(!rig.stockSampleTuning())return;
 const reverse=track.sampleReverse===true,choke=track.sampleChoke===true;
 if(reverse||choke)return {...(reverse?{reverse}:{}),...(choke?{choke}:{})};
}
const microStepMask=hit=>hit.on?(hit.microSteps??1):0;
function editorStep(n){
 if(!editingFill)return steps[n];
 const lane=Math.floor(n/stride),col=n%stride;
 return fillStep(lane,col,steps[lane*stride+col%patternLength]);
}
function writeEditorStep(n,step){
 if(!step.on&&Object.values(nativeKitLockFields).some(field=>step[field]!==undefined)){
   step={...step};clearNativeKitLocks(step);
 }
 if(editingFill)fillEdits[Math.floor(n/stride)*16+n%stride]=step;
 else steps[n]=step;
}
const mixer=$("panelMixer"),laneMix=Array.from({length:8},()=>({volume:100,pan:0,delay:0,reverb:0}));
// Stock Track FX belongs to the project; the Buddy preview remains session-only.
const stockSendFields={delay:"stockDelaySend",reverb:"stockReverbSend"};
let stockReverbPreset=DEFAULT_REVERB_PRESET,stockDelayPreset=DEFAULT_DELAY_PRESET;
function restoreTrackSends(source,preset=DEFAULT_REVERB_PRESET,delayPreset=DEFAULT_DELAY_PRESET){
 stockReverbPreset=preset;stockDelayPreset=delayPreset;
 rig.resetRhythmSends();
 rig.setRhythmReverbPreset(rig.stockSampleTuning()?preset:DEFAULT_REVERB_PRESET);
 rig.setRhythmDelayPreset(rig.stockSampleTuning()?delayPreset:DEFAULT_DELAY_PRESET);
 laneMix.forEach((mix,lane)=>{
   const delay=rig.stockSampleTuning()?source[lane].stockDelaySend??0:0;
   const reverb=rig.stockSampleTuning()?source[lane].stockReverbSend??0:0;
   Object.assign(mix,{delay,reverb});
   if(delay||reverb)rig.setRhythmSends(lane,{delay,reverb});
 });
}
// Persist the stock project mixer, while leaving Buddy's live trims transient.
const stockMixFields={volume:"stockMixerLevel",pan:"stockMixerPan"};
const stockMixDefaults={volume:100,pan:0};
let stockMixerRecordArmed=false,stockMixerRecordMode=null,stockMixPlayback=null;
const stockMixerLive=new Map();
// Explicit synth-demo entry points use the existing transient Buddy mixer even
// when showing the stock pad bank. Ordinary stock project entry owns base trims.
const stockMixerPersistence=()=>rig.stockSampleTuning()&&
 !["organ","rings"].includes(query.get("engine"))&&query.get("view")!=="rings";
function restoreTrackMix(source){
 rig.resetRhythmMixAutomation();stockMixPlayback=null;
 laneMix.forEach((mix,lane)=>{
   const volume=stockMixerPersistence()?source[lane].stockMixerLevel??100:100;
   const pan=stockMixerPersistence()?source[lane].stockMixerPan??0:0;
   Object.assign(mix,{volume,pan});
   rig.setRhythmMix(lane,{volume,pan:pan/100});
 });
}
let sendFamily="delay",mixerMacroPage="volume";
let tracks=names.map((_,i)=>({macro:[...defaults],mute:false,color:colours[i],sound:i}));
// Explicit stock lengths are per lane. Unedited browser demos keep their
// original shared 8–64-step length and eight-step navigation.
const stockLength=(lane)=>tracks[lane].stockStepLength??patternLength;
function stockRange(lane){
 const t=tracks[lane],length=stockLength(lane);
 const end=Math.min(t.stockEnd??length-1,length-1);
 // A 32-step range can be temporarily hidden by Clear + Step Page.
 return {start:(t.stockStart??0)<=end?(t.stockStart??0):0,end};
}
function growDemoPattern(n){
 if(!rig.stockSampleTuning()||tracks[Math.floor(n/stride)].stockStepLength===undefined)
   patternLength=Math.max(patternLength,8*(1+Math.floor((n%stride)/8)));
}
// The saved pattern stores one lane per kit sound. Numbered engine slots
// are a separate selection, including while a different keyboard engine plays.
const rehearsalSlots=["Drums","WTS",null,null,"Organ",null,"Rings","Buddy Play"];
let kitPages=query.get("view")==="kit-grid",kitFollow=true,packPicker;
let sampleHeld=false;
let buddyPlayRack=keySound.value!=="project";
let tr=0,selected=0,page=0,view="Steps",fx="",cursor=-1,midi=true,line=true,pop=null;
let stockStepPress=null,stockStepPreviewEpoch=0,stockCursors=null,stockPlayingOrders=null,stockPlayingRates=null;
// Stock View Lock is a panel preference, never saved in the song.
let stockViewLocked=false;
let stockMacroRecordArmed=false,stockAutomationState=null,stockMacroLive=null;
const stockRateClocks=Array(8).fill(null);
const stockOrderCycles=Array(8).fill(null);
const laneCursor=lane=>stockCursors?.[lane]??cursor;
const inStockStepEditor=()=>["Probability","MicroStep","Gate","Velocity","PatternSettings"].includes(view);
const playButtons=["play","ringsRollPlay","organRollPlay","organPlay","backbeatKeysPlay"].map($);
let starting=false, initialProject=null, paintedTransport=null;
let clock=null,epoch=0,nextTime,nextCol,gesture=new Map(),timers=new Set(),pendingNotes=new Map();
let editPage=keySound.value==="drums"&&!kitPages?"sample":"step",lastScreen="",lastWaveTrack=-1,peaks=[];
const initialMenu=query.get("menu");
if(keySound.value!==pressureBloom.slot && Object.hasOwn(menus,initialMenu))editPage=initialMenu;
let scan=defaultScan;
function updateScan(value){scan=clamp(value,0,127);rig.setScan(scan);dirty();render();}
let chordNotes=[53,57,60],nextTick=0,stepTime=.15;
let organLoop=new OrganLoop(),organArmed=false,recordBase=0,heardSpeed=null;
let padLoop=new OrganLoop(),padArmed=false,padBuffer=null;
let bassLoop=new OrganLoop(),bassArmed=false;
const liveBass=new Map(),sequencedBass=new Map();
const padRoll=buddyPlayRoll($("buddyPlayRoll"),edited=>{if(edited)dirty();render();},(pitch,velocity)=>{
 const player=bloom;
 if((clock!==null||starting)&&rig.ctx&&!player.readyNote(pitch,velocity))
   return player.load(rig.ctx,[{pitch,velocity}]).then(buffer=>{
     if(!buffer||player!==bloom)throw Error("The selected preset changed or its note is unavailable.");
   });
});
const livePad=new Map();
const sequencedPad=new Map(),phraseVoices=new Map();
const padSelected=()=>!nativeEmptyActive()&&keySound.value===pressureBloom.slot;
let padFocus=0,padMotion={},heardMacros={};
function panelPatch(){return Object.assign(bloom.patch,heardMacros);}
const hasPadMotion=()=>bloom.hasSlides||Object.values(padMotion).some(lane=>Object.keys(lane).length);
let motionSelection=motionPoint(padMotion,"resonance"),padHead=-1;
let motionTake=0;
const inPadMotion=()=>padSelected()&&editPage==="padMotion"&&!mixer.open;
/* Stock Mixer (STK-05): the top row's eight pads are track mutes; the other rows do nothing.
   PAD_STYLE: a playing track is lit in its colour, a muted one unlit. The Buddy Grid guest
   keeps its own Buddy Mixer, which has no mute. */
const mixerPads=()=>mixer.open&&!buddyPlayRack&&view==="Steps";
const stockMixerArrows=()=>mixerPads()&&!modulePanel;
const stockGridFxControls=()=>view==="FX"&&stockMixerPersistence();
const mixerHint=()=>"Knobs 1–8: "+(stockMixerArrows()?
 (mixerMacroPage==="pan"?"Pan · Hold Clear and turn clockwise to center · Up returns to Level.":"Level · Down opens Pan."):
 "Rhythm sample levels. Hold Shift for pan.")+(stockMixerPersistence()?" Saved with project.":" Session only; these trims are not saved.");
const pendingMixerMutes=new Map();
function cancelMixerMutes(){
 if(!pendingMixerMutes.size)return false;
 pendingMixerMutes.clear();
 return true;
}
function syncMuteRows(){
 const rows=$("mixerMuteRows")?.children??[];
 tracks.forEach((t,i)=>rows[i]?.setAttribute("aria-pressed",t.mute));
}
const motionLanes=()=>({...padMotion,slides:bloom.slideLane(motionTake)});
function resetMotion(preferEditor=false){
 motionTake=bloom.editor.index;
 if(!preferEditor && bloom.hasSlides && !bloom.slideLane(motionTake))
   motionTake=program.takes.findIndex((_,i)=>bloom.slideLane(i));
 const lanes=motionLanes();
 motionSelection=motionPoint(lanes,lanes.slides?"slides":"resonance");
}
function commitMotion(){
 if(!padArmed && placePoint(motionLanes(),motionSelection)){
   motionSelection={...motionSelection,from:motionSelection.to};dirty();
 }
 render();
}
function openMotion(){
 if(editPage==="padMotion"){openPage("step");return;}
 resetMotion(editPage==="padLoop");openPage("padMotion");
}
function selectMotionTake(index){
 motionTake=clamp(index,0,program.takes.length-1);
 motionSelection=motionPoint(motionLanes(),"slides");
 render();
}
const buddyShortcuts=()=>padSelected()&&view==="Steps"&&!mixer.open&&["step","engines","padLoop","padMotion"].includes(editPage);
function showBuddyTake(){
 const index=inPadMotion()?motionTake:bloom.editor.index;
 cancelDials();bloom.select(index);openPage("padLoop");loadSelectedTake();
}
function turnTake(delta){
 if(inPadMotion()){selectMotionTake(motionTake+delta);return;}
 bloom.setLocked(true);selectTake(clamp(bloom.editor.index+delta,0,program.takes.length-1));
}
function editSelectedPoint(copy){
 const {name,from,to}=motionSelection,lane=motionLanes()[name];
 if(padArmed){msg("Disarm Record to edit a point");return;}
 if(!lane||!Object.hasOwn(lane,from)){msg("Choose a recorded point");return;}
 if(copy){
   if(from===to){msg("Choose a destination with knob 3");return;}
   if(Object.hasOwn(lane,to)){msg("Choose an empty step to copy to");return;}
   lane[to]=lane[from];motionSelection={name,from:to,to};
 }else{
   if(name==="slides"&&from===0){msg("Step 1 sets the starting loop position");return;}
   delete lane[from];motionSelection=motionPoint(motionLanes(),name);
 }
 dirty();render();
}
const motionDials=["Lane","Point step","Destination","Loop slide","Cutoff","Resonance","Take","Bloom"];
function motionMax(i){
 if(i===0)return motionNames.length-1;
 if(i===1||i===2)return padLoop.length-1;
 if(i===6)return program.takes.length-1;
 return 100;
}
function motionDialValue(i){
 const {name,from,to}=motionSelection;
 if(i===0)return motionNames.indexOf(name);
 if(i===1||i===2)return Math.max(0,i===1?from:to);
 if(i===6)return motionTake;
 const key=i===3?"slides":motionDials[i].toLowerCase();
 const lane=motionLanes()[key]??{};
 const point=Object.keys(lane).map(Number).filter(n=>n<=Math.max(0,from)).at(-1);
 if(key==="slides"){
   const frame=lane[point]??bloom.slideBase(motionTake);
   return clamp(Math.round(100*frame/Math.max(1,bloom.slideTravel(motionTake))),0,100);
 }
 return lane[point]??panelPatch()[i];
}
function changeMotionDial(i,value){
 if(i===0)motionSelection=motionPoint(motionLanes(),motionNames[value]);
 else if(i===1)motionSelection={...motionSelection,from:value,to:value};
 else if(i===2)motionSelection={...motionSelection,to:value};
 else if(i===6){selectMotionTake(value);return;}
 else{
   if(padArmed&&clock===null){msg("Press Play to record motion");return;}
   const step=padArmed?recordTick()%padLoop.length:Math.max(0,motionSelection.from);
   const name=i===3?"slides":motionDials[i].toLowerCase();
   if(i===3){
     if(!bloom.editSlide(motionTake,step,value*bloom.slideTravel(motionTake)/100,padArmed)){
       msg("Enable the take loop in Edit");return;
     }
   }else if(padArmed){changePad(i,value);}
   else{(padMotion[name]??={0:panelPatch()[i]})[step]=value;}
   motionSelection={name,from:step,to:step};dirty();
 }
 render();
}
$("padSweeps").onclick=openMotion;
const padPerformance=()=>padSelected()&&["step","engines"].includes(editPage)&&!mixer.open;
function changePad(i,value){
 const patch=bloom.patch;
 padFocus=i;patch[i]=i>=13?(value>0?100:0):clamp(Math.round(value),0,100);
 const laneName=Object.keys(motionKnobs).find(name=>motionKnobs[name]===i);
 if(laneName && clock!==null){
   if(padArmed){
     const lane=padMotion[laneName]??={0:panelPatch()[i]};
     lane[recordTick()%padLoop.length]=patch[i];
   }
   heardMacros[i]=patch[i];
   bloom.scheduleMacro(i,patch[i],rig.ctx.currentTime,rig.ctx.currentTime);
 }
 bloom.setPatch(patch);dirty();render();
}
const paintBuddyPanel=buddyPlayPanel($("buddyPlayPanel"),{change:changePad,focus(i){padFocus=i;render();},
 output(v){$("master").value=v;$("master").dispatchEvent(new Event("input"));render();},noteOn:keyDown,noteOff:keyUp});

const liveOrgan=new Map(),sequencedOrgan=new Map();
if(backbeat && query.get("take")==="rotor"){
 for(const [step,root] of [[0,53],[8,58]])for(const interval of [0,4,7]){
   const pitch=root+interval;organLoop.attack(pitch,pitch,127,step);organLoop.release(pitch,step===0?8:15);
 }
 organLoop.move(8,120,0);
 if(query.has("rotorStep"))organLoop.moveRotorPoint(8,Number(query.get("rotorStep"))-1);
}
let ringsVersion=0;
const rings=new LabRings($("ringsRoll"),()=>{ringsVersion++;dirty();render();});
const liveRings=new Map();
let ringsCursor=-1;
let rollOpen=["rings","roll"].includes(query.get("view")),organCursor=-1,rollRenderId=0;
let previousRollNotes,previousRotor,previousLoop;
const drawOrganRoll=organRollEditor($("organRoll"),(from,to)=>{
 if(!organLoop.moveRotorPoint(from,to))return false;
 dirty();render();return true;
});
function showOrganRoll(){
 rollOpen=true;openPage("engines");$("organRoll").scrollIntoView({block:"start"});
}
function recordTick(){
 return clock===null?0:Math.max(0,Math.round(nextTick+(rig.ctx.currentTime-nextTime)/stepTime));
}
function liveOn(id,note,velocity=127){
 liveOff(id);
 if(bassFocused()){
   liveBass.set(id,{note,velocity});
   if(bassArmed && clock!==null)bassLoop.attack(id,note,velocity,recordTick());
   if(bassAudio){
     const held={audio:bassAudio,ref:null};
     try{held.ref=bassAudio.noteOn(note,velocity,"keys");bassKeys.set(id,held);}
     catch(error){msg("Could not play Bass · "+error.message);}
   }
   return;
 }
 if(rig.engine==="Rings"){
   liveRings.set(id,{note,velocity});
   if(clock!==null)rings.attack(id,note,velocity,recordTick());
   rings.noteOn(id,note,velocity);return;
 }
 if(rig.engine==="Organ"){
   liveOrgan.set(id,{note,velocity});
   if(organArmed && clock!==null)organLoop.attack(id,note,velocity,recordTick());
   updateOrganPanel();
 }
 rig.note(id,note,velocity);
}
function liveOff(id){
 if(bassKeys.has(id)||liveBass.has(id)){
   releaseBassKey(id);
   if(liveBass.delete(id) && bassArmed && clock!==null)bassLoop.release(id,recordTick());
   return;
 }
 if(liveRings.delete(id)){
   if(clock!==null)rings.release(id,recordTick());
   rings.noteOff(id);return;
 }
 if(liveOrgan.delete(id)){
   if(organArmed && clock!==null)organLoop.release(id,recordTick());
   updateOrganPanel();
 }
 rig.release(id);
}
const panelArp=createArp({attack:liveOn,release:liveOff,tempo:()=>bpm()});
async function keyDown(id,note,velocity=127){
 if(editPage==="trackTwoPicker"||nativeEmptyActive())return;
 const token={};
 pendingNotes.set(id,token);
 try{
   const audio=enable();
   if(bassFocused()){
     await audio;
     if(!bassAudio)await restoredBassVoice();
     if(pendingNotes.get(id)===token && bassFocused())panelArp.press(id,note,velocity);
     return;
   }
   if(keySound.value==="drums"){
     const lane=tr;
     await audio;
     if(pendingNotes.get(id)===token)rig.drum(tracks[lane].sound,velocity,rig.ctx.currentTime,tracks[lane].macro,lane,stockAudition(tracks[lane]));
     return;
   }
   if(keySound.value===pressureBloom.slot){
     livePad.set(id,{note,velocity});
     if(padArmed && clock!==null)padLoop.attack(id,note,velocity,recordTick());
     const player=bloom,needsLoad=program!==stockProgram && !player.readyNote(note,velocity);
     if(needsLoad)$("padLoadState").textContent="Loading "+program.name+" · MIDI "+note+"…";
     const [,buffer]=await Promise.all([audio,player.load(rig.ctx,[{pitch:note,velocity}])]);
     if(player!==bloom)return;
     if(needsLoad)$("padLoadState").textContent="";
     if(!buffer){livePad.delete(id);msg("MIDI "+note+" is outside "+program.name+"’s mapped notes");sendState();return;}
     padBuffer=buffer;
     if(pendingNotes.get(id)===token){bloom.attack(rig.ctx,rig.filter,buffer,id,note,velocity);if(editPage==="padLoop")render();else sendState();}
   }else{
     await audio;
     if(editPage==="engines"&&["Rayon","Knit"].includes(menus.engines.items[choices.engines]?.[0])){
       msg(menus.engines.items[choices.engines][0]+" is unavailable (design preview only)");
       return;
     }
     if(pendingNotes.get(id)===token)panelArp.press(id,note,velocity);
   }
 }catch(error){
   if(pendingNotes.get(id)===token){$("padLoadState").textContent="";msg("Could not play FM-1 key · "+error.message);}
 }
}
function keyUp(id){
 releaseBassKey(id);
 if(liveBass.delete(id) && bassArmed && clock!==null){bassLoop.release(id,recordTick());dirty();}
 const wasPad=livePad.delete(id);
 if(wasPad && padArmed && clock!==null){padLoop.release(id,recordTick());dirty();}
 pendingNotes.delete(id);bloom.release(id);panelArp.lift(id);
 if(wasPad)sendState();
}
keySound.onchange=()=>{
 kitPages=false;
 programRequest++;requestedProgram=program.id;presetNotice="";$("padProgram").value=program.id;
 if(padSelected()){
   buddyPlayRack=true;
   warmNearbyPresets();
 }else $("presetWarmState").textContent="";
 if(padSelected()||["padLoop","padMotion"].includes(editPage))editPage="step";
 if(keySound.value==="drums")editPage="sample";
 for(const id of livePad.keys())keyUp(id);
 finishPad();
 if(organArmed){organLoop.finish(recordTick());organArmed=false;}
 if(rings.recording)rings.finish(recordTick());
 releaseChord();pendingNotes.clear();panelArp.clear();
 $("padKeyboard").hidden=keySound.value!==pressureBloom.slot;
 render();
};
const typingNotes=["KeyA","KeyW","KeyS","KeyE","KeyD","KeyF","KeyT","KeyG","KeyY","KeyH","KeyU","KeyJ","KeyK"];
window.addEventListener("keydown",event=>{
 const pitch=typingNotes.indexOf(event.code);
 if(keySound.value!==pressureBloom.slot || pitch<0 || event.altKey || event.ctrlKey || event.metaKey)return;
 if(event.target.closest?.("input,select,textarea,dialog,[contenteditable=true]"))return;
 event.preventDefault();
 if(!event.repeat)keyDown("typing-"+event.code,60+pitch);
});
window.addEventListener("keyup",event=>{
 if(typingNotes.includes(event.code))keyUp("typing-"+event.code);
});
window.addEventListener("blur",()=>{
 for(const code of typingNotes)keyUp("typing-"+code);
});
let arpMode=0, bassArpMode=0;
const engineArps={WTS:0,Organ:0,Rings:0};
function syncArpMode(){arpMode=bassFocused()?bassArpMode:(engineArps[rig.engine]??0);panelArp.setMode(arpMode);}
function setArp(mode){arpMode=clamp(mode,0,3);if(bassFocused())bassArpMode=arpMode;else engineArps[rig.engine]=arpMode;releaseChord();panelArp.setMode(arpMode);pendingNotes.clear();render();}
function captureHeld(){
 if(rings.recording)for(const [id,n] of liveRings)rings.attack(id,n.note,n.velocity,recordTick());
 if(organArmed)for(const [key,n] of liveOrgan)organLoop.attack(key,n.note,n.velocity,recordTick());
 if(padArmed)for(const [key,n] of livePad)padLoop.attack(key,n.note,n.velocity,recordTick());
 if(bassArmed)for(const [key,n] of liveBass)bassLoop.attack(key,n.note,n.velocity,recordTick());
}
function finishPad(){
 if(!padArmed)return;
 const length=padLoop.length;
 padLoop.finish(recordTick());
 if(hasPadMotion())padLoop.length=length;
 padArmed=false;warmNearbyPresets();dirty();
}
function toggleRecord(){
 if(view==="SampleRec"){toggleSampleRec();return;}
 if(view==="SliceNote"){toggleSliceRecord();return;}
 if(view==="LiveSlicePoints")return;
 if(bassFocused()){
   if(bassArmed)finishBass();
   else{
     bassLoop.beginPass(patternLength);bassArmed=true;
     if(clock!==null)captureHeld();
   }
   render();return;
 }
 if(!padSelected()){toggleOrganRec();return;}
 if(padArmed)finishPad();
 else{
   padLoop.beginPass(hasPadMotion()?padLoop.length:patternLength);padArmed=true;
   if(clock!==null)captureHeld();
 }
 render();
}
function toggleOrganRec(){
 if(padSelected()){
   keySound.value="project";keySound.onchange();
 }
 if(rig.engine==="Rings"){
   if(rings.recording)rings.finish(recordTick());
   else{rings.beginPass();if(clock!==null)captureHeld();}
   render();return;
 }
 if(rig.engine!=="Organ")return;
 if(organArmed)organLoop.finish(recordTick());
 else{
   organLoop.beginPass(patternLength);
   recordBase=heardSpeed??organ.speed;
 }
 organArmed=!organArmed;
 if(organArmed && clock!==null)captureHeld();
 render();
}
let chordHeld=false,chordRequest=0;
function releaseChord(){
 chordRequest++;chordHeld=false;
 chordNotes.forEach(note=>panelArp.lift("audition-"+note));
 $("audition").textContent="Hold chord";$("audition").setAttribute("aria-pressed",false);$("audition").hidden=!menus[editPage];
 updateOrganPanel();
}
$("audition").onclick=async()=>{
 if(chordHeld){releaseChord();return;}
 const token=++chordRequest;chordHeld=true;
 $("audition").textContent="Release chord";$("audition").setAttribute("aria-pressed",true);
 updateOrganPanel();
 try{await enable();if(token===chordRequest)chordNotes.forEach(note=>panelArp.press("audition-"+note,note));}
 catch{releaseChord();msg("Audio unavailable. Check browser permissions.");}
};
const defaultChorus={on:false,mode:0,tone:70};
let chorus={...defaultChorus};
rig.setChorus(chorus);
function updateChorus(values){
 chorus={...chorus,...values};rig.setChorus(chorus);dirty();render();
}
let tape={...defaultTape};
let tapeBank=0;
const tapeControls=[...document.querySelectorAll("[data-tape]")];
function setTape(patch){
 tape=patch;
 rig.setWtsTape(patch)?.catch(error=>{
   if(tape!==patch)return;
   tape={...patch,on:false};rig.setWtsTape(tape);render();msg("Tape FX unavailable: "+error.message);
 });
}
function editTape(changes){setTape({...tape,...changes});dirty();render();}
$("tapeOn").onclick=()=>editTape({on:!tape.on});
for(const knob of tapeControls)knob.oninput=()=>editTape({[knob.dataset.tape]:Number(knob.value)});
function momentaryTapeButton(id,label,apply){
 const button=$(id);
 let held=null;
 function release(){
   if(!held)return;
   held=null;
   apply(false);
   button.setAttribute("aria-pressed","false");
 }
 async function hold(source){
   if(held || button.disabled || $("tapeControls").hidden)return;
   const ticket=held={source};
   button.setAttribute("aria-pressed","true");
   try{
     await enable();
     if(held===ticket)apply(true);
   }catch{
     if(held===ticket){release();msg(label+" needs browser audio.");}
   }
 }
 button.onpointerdown=e=>{
   // Each gesture captures its own finger, including a second touch.
   if(e.button!==0||(!e.isPrimary&&e.pointerType!=="touch")||held)return;
   e.preventDefault();
   button.setPointerCapture(e.pointerId);
   void hold(e.pointerId);
 };
 for(const type of ["pointerup","pointercancel","lostpointercapture"])
   button.addEventListener(type,e=>{if(held?.source===e.pointerId)release();});
 button.onkeydown=e=>{
   if(!["Space","Enter"].includes(e.code))return;
   e.preventDefault();e.stopPropagation();
   if(!e.repeat)void hold(e.code);
 };
 button.onkeyup=e=>{
   if(!["Space","Enter"].includes(e.code))return;
   e.preventDefault();e.stopPropagation();
   if(held?.source===e.code)release();
 };
 button.onblur=release;
 return {button,release};
}
const tapeGestures=[
 momentaryTapeButton("echoThrow","Echo Throw",held=>rig.setWtsEchoThrow(held)),
 momentaryTapeButton("tapeDrag","Tape Drag",held=>rig.setWtsTapeDrag(held)),
];
function releaseTapeGestures(){for(const gesture of tapeGestures)gesture.release();}
window.addEventListener("blur",releaseTapeGestures);
document.addEventListener("visibilitychange",()=>{if(document.hidden)releaseTapeGestures();});

// Browser session only: does not change a project, hardware or Rhythm sends.
let unison={...defaultWtsUnison};
const unisonAvailable=()=>rig.engine==="WTS"&&keySound.value==="project";
function editUnison(changes){
 if(!unisonAvailable())return;
 unison={...unison,...changes};rig.setWtsUnison(unison);render();
}
$("unisonOn").onclick=()=>editUnison({on:!unison.on});
$("unisonMix").oninput=()=>editUnison({mix:Number($("unisonMix").value)});
const choices={engines:0,effects:0,inserts:menus.inserts.items.findIndex(([name])=>name==="Juno chorus")};
const ringsIndex=menus.engines.items.findIndex(([name])=>name==="Rings");
const organIndex=menus.engines.items.findIndex(([name])=>name==="Organ");
let organ={...defaultOrgan};
const reducedMotion=matchMedia("(prefers-reduced-motion: reduce)");
const chorusButtons=[...document.querySelectorAll("[data-chorus-mode]")];
const chorusNames=["I · SLOW","II · FASTER","I + II · SHALLOW"];
let organPage="edit",cabinetAnimation,lastCabinetRate,paintedStops,paintedKeys,paintedSweep;
function organText(id,value){const node=$(id);if(node.textContent!==value)node.textContent=value;}
function openOrganPage(page){
 organPage=page;
 $("organEditPage").hidden=page!=="edit";
 $("organFxPage").hidden=page!=="fx";
 $("organEditTab").setAttribute("aria-pressed",String(page==="edit"));
 $("organFxTab").setAttribute("aria-pressed",String(page==="fx"));
 updateOrganPanel();
}
function updateOrganFx(){
 const {on,mode,tone}=chorus;
 organText("fx-status",on?"ACTIVE":"BYPASS");
 organText("fx-mode",chorusNames[mode]);
 organText("route-insert",on?"JUNO CHORUS":"CHORUS BYPASSED");
 organText("tone-number",tone+" / 127");
 organText("organChorusOn",on?"Bypass chorus":"Enable chorus");
 $("organChorusOn").setAttribute("aria-pressed",String(on));
 $("organChorusTone").value=tone;
 $("tone-fill").setAttribute("d","M260 272h"+488*tone/127);
 chorusButtons.forEach((button,i)=>button.setAttribute("aria-pressed",String(i===mode)));
 const code=mode+":"+on;
 if(paintedSweep!==code){
   const {seconds,paths}=chorusSweep(mode,on);
   $("sweep-l").setAttribute("d",paths[0]);$("sweep-r").setAttribute("d",paths[1]);
   $("sweep-r").setAttribute("opacity",on?"1":"0");
   $("sweep-l").setAttribute("opacity",on?"1":".55");
   organText("fx-span",seconds+" S");
   paintedSweep=code;
 }
}
function updateOrganPanel(){
 const panel=$("organControls"), on=rig.engine==="Organ";
 panel.hidden=!on;
 if(!on){if(cabinetAnimation?.playState==="running")cabinetAnimation.pause();return;}
 const hasNotes=organLoop.notes.length>0, playing=clock!==null;
 const transport=$("organPlayback"), pitchHeld=liveOrgan.size>0;
 const label=!line?"Audio L/R disconnected":pitchHeld?"Live keys":playing?(hasNotes?"Organ take playing":"Drums only"):(hasNotes?"Take ready":"No Organ take");
 organText("organPlayback",label);
 transport.dataset.active=String(line&&(pitchHeld||(playing&&hasNotes)));
 organText("organAudition",chordHeld?"Release chord":"Hold chord");
 $("organAudition").setAttribute("aria-pressed",String(chordHeld));
 $("organDemo").hidden=!backbeat||hasNotes;
 if(organPage==="fx")updateOrganFx();
 else{
   const speed=heardSpeed??organ.speed;
   $("organStops").value=organ.stops;$("organRotor").value=speed;
   organText("organRate",(.7+6*speed/127).toFixed(1));
   $("organSpeedFill").setAttribute("d","M524 256h"+222*speed/127);
   if(paintedStops!==organ.stops){
     updateDrawbarDisplay($("organDrawbars"),organ.stops);
     organText("organRegistration",registrations[organ.stops].toUpperCase());
     paintedStops=organ.stops;
   }
   const pitches=[...Array.from(liveOrgan.values(),n=>n.note),...sequencedOrgan.values()];
   const key=pitches.join(",");
   if(key!==paintedKeys){
     const {svg,label}=keyboardDisplay(pitches);
     $("organKeys").innerHTML=svg;
     organText("organVoicing",label);
     organText("organVoiceState",pitches.length?"HELD":"READY");
     $("organKeys").setAttribute("aria-label",label);
     paintedKeys=key;
   }
 }
 if(organPage!=="edit"||reducedMotion.matches||!(pitchHeld||(playing&&hasNotes))){
   if(cabinetAnimation?.playState==="running")cabinetAnimation.pause();
   return;
 }
 const hz=.7+6*(heardSpeed??organ.speed)/127;
 if(!cabinetAnimation&&$("organRotorGraphic").animate){
   cabinetAnimation=$("organRotorGraphic").animate([{transform:"rotate(0turn)"},{transform:"rotate(1turn)"}],
      {duration:1000,iterations:Infinity});
 }
 if(!cabinetAnimation)return;
 if(lastCabinetRate!==hz){cabinetAnimation.updatePlaybackRate(hz);lastCabinetRate=hz;}
 if(cabinetAnimation.playState==="paused")cabinetAnimation.play();
}
reducedMotion.addEventListener("change",updateOrganPanel);
$("organEditTab").onclick=()=>openOrganPage("edit");
$("organFxTab").onclick=()=>openOrganPage("fx");
$("organChorusOn").onclick=()=>updateChorus({on:!chorus.on});
$("organChorusTone").oninput=e=>updateChorus({tone:Number(e.target.value)});
chorusButtons.forEach((button,mode)=>button.onclick=()=>updateChorus({mode}));
function setLabEngine(index){
 const engine=index===ringsIndex?"Rings":index===organIndex?"Organ":"WTS";
 if(engine!==rig.engine){
   if(organArmed){organLoop.finish(recordTick());organArmed=false;}
   rings.finish(recordTick());
   releaseChord();panelArp.clear();liveOrgan.clear();pendingNotes.clear();
   for(const id of [...liveRings.keys()])liveOff(id);
   for(const key of rig.voices.keys())rig.release(key);
   rig.engine=engine;
   arpMode=engineArps[engine];panelArp.setMode(arpMode);
 }
 choices.engines=index;
 if(index===ringsIndex)rollOpen=true;
}
function turnEngine(delta){
 // Each entry has a playable keyboard route. The engine menu also contains sound-design previews.
 const engines=backbeat?["Drums","Buddy Play","WTS","Organ","Rings"]:["WTS","Organ","Rings"];
 const current=engines.indexOf(keyboardEngine());
 const name=engines[((current+delta)%engines.length+engines.length)%engines.length];
 if(engines[current]!==name)requestKeyboardEngine(name);
}
function keyboardEngine(){
 if(nativeEmptyActive())return "Empty";
 if(bassFocused())return "Bass";
 return padSelected()?"Buddy Play":keySound.value==="drums"?"Drums":rig.engine;
}
function requestKeyboardEngine(name){
 const slot=rehearsalSlots.indexOf(name);
 if(modulePanel?.ownsSelection()&&slot>=0){
   const blocked=modulePanel.selectSlot(slot);
   if(blocked)msg(blocked);
   return;
 }
 if(nativeEmptyActive()){msg("Choose an assigned native engine first.");return;}
 selectKeyboardEngine(name);
}
function selectKeyboardEngine(name){
 leaveRhythmEffectView();
 kitPages=false;
 const sound=name==="Buddy Play"?pressureBloom.slot:name==="Drums"?"drums":"project";
 if(keySound.value!==sound){
   keySound.value=sound;
   keySound.onchange();
 }
 if(name==="Buddy Play"){openPage("step");return;}
 if(name==="Drums"){openPage("sample");return;}
 editPage="engines";
 chooseMenu(menus.engines.items.findIndex(([label])=>label===name),true);
}
if(query.get("view")==="rings"||query.get("engine")==="rings"){
 editPage="engines";setLabEngine(ringsIndex);
}else if(query.get("engine")==="organ"){
 editPage="engines";setLabEngine(organIndex);
}
function updateOrgan({speed,...patch}){
 if(speed!==undefined){
   if(organArmed && clock!==null)organLoop.move(recordTick(),speed,recordBase);
   else patch.speed=speed;
   heardSpeed=speed;
 }
 organ={...organ,...patch};rig.setOrgan({...organ,speed:heardSpeed??organ.speed});dirty();render();
}
let displayedMenu="";
const rhythmPicker=el("section",$("menuInspector"),"rhythm-engine-choices");
$("menuDetail").after(rhythmPicker);
rhythmPicker.setAttribute("aria-label","Rhythm engine availability rehearsal");
const rhythmPickerTitle=el("h3",rhythmPicker,"","Rhythm · Arrhythmia");
const rhythmPickerRows=el("div",rhythmPicker,"gearline");
const rhythmPickerStatus=el("p",rhythmPicker,"hint");
rhythmPickerStatus.id="rhythmEngineAvailability";
const rhythmFixture=query.get("rhythm-engine");
const rhythmAssigned=Number(query.get("rhythm-assigned-track"));
for(const {id,label} of rhythmEngineChoices().rows){
 const row=el("button",rhythmPickerRows,"",label);
 row.type="button";row.dataset.engine=id;
 row.setAttribute("aria-describedby",rhythmPickerStatus.id);
 row.onclick=()=>rhythmPickerStatus.focus();
}
rhythmPickerStatus.tabIndex=-1;
function paintRhythmPicker(){
 const show=editPage==="engines";
 rhythmPicker.hidden=!show;
 if(!show)return;
 const {message,rows,selectedTrack}=rhythmEngineChoices({
   loaded:rhythmFixture,assignedTrack:rhythmAssigned,selectedTrack:tr+1,
 });
 const title="Rhythm · Arrhythmia · Buddy Track "+selectedTrack;
 if(rhythmPickerTitle.textContent!==title)rhythmPickerTitle.textContent=title;
 const detail=(rhythmFixture?"Simulated pack. ":"Browser preview; no live connection. ")+message;
 if(rhythmPickerStatus.textContent!==detail)rhythmPickerStatus.textContent=detail;
 rows.forEach(({label,available},i)=>{
   const row=rhythmPickerRows.children[i];
   row.disabled=!available;
   row.style.opacity=available?"":"0.55";
   row.classList.toggle("active",available);
   const caption=(available?"● ":"")+label;
   if(row.textContent!==caption)row.textContent=caption;
 });
}
for(const page of Object.keys(menus))$(page).style.setProperty("--section-accent",sectionColors[page].accent);
$("stepPage").style.setProperty("--section-accent",sectionColors.step.accent);
function openPage(name){
 if(name!=="trackTwoPicker"){
   modulePanel?.cancelTrackTwoHold();
   if(editPage==="trackTwoPicker"){stagedEngine=bassLoad=null;}
 }
 if(name==="arp")syncArpMode();
 editPage=name;render();
}
function openTrackTwoPicker(){
 if(trackTwoFocus&&!padArmed){
   stagedEngine=bassLoad=null;releaseBassKeys();
   openPage("trackTwoPicker");
 }
}
function closeTrackTwoPicker(){
 if(editPage==="trackTwoPicker")openPage("engines");
}
function stageTrackTwo(name){
 if(editPage!=="trackTwoPicker"||bassLoad||name===trackTwoEngine)return;
 if(name==="WTS"||name==="Bass"){stagedEngine=name;render();}
}
async function applyTrackTwo(){
 if(!trackTwoFocus||editPage!=="trackTwoPicker"||!stagedEngine||bassLoad)return;
 const wanted=stagedEngine;
 const request=bassLoad={};
 if(wanted==="Bass"){
   render();
   try{
     await enable();
     if(bassLoad!==request)return;
     const ready=await createBassAudio(rig.ctx,rig.filter);
     if(bassLoad!==request||!trackTwoFocus||editPage!=="trackTwoPicker"){ready.dispose();return;}
     ready.setCutoff(bassCutoff);ready.setResonance(bassResonance);bassAudio=ready;
   }catch(error){
     if(bassLoad===request){bassLoad=null;render();msg(error.message);}
     return;
   }
 }else{
   finishBass();stopBassSequenced();restoringBass=null;releaseBassKeys();bassAudio?.dispose();bassAudio=null;
 }
 releaseChord();panelArp.clear();pendingNotes.clear();
 nativeWtsRoll.stop();
 trackTwoEngine=wanted;syncArpMode();
 modulePanel?.setTrackTwoEngine?.(trackTwoEngine);
 trackTwoAssigned=true;dirty();
 closeTrackTwoPicker();
}
function chooseMenu(index,confirmed=false){
 const menu=menus[editPage];
 if(!menu||!Number.isInteger(index)||!menu.items[index])return;
 if(editPage==="effects"&&!midi){msg("Connect the virtual USB MIDI cable to control Rhythm effects");return;}
 if(editPage==="engines"){
   const name=menu.items[index][0];
   if(!confirmed&&["WTS","Organ","Rings"].includes(name)){requestKeyboardEngine(name);return;}
   if(["Rayon","Knit"].includes(name)){choices.engines=index;msg(name+" is unavailable (design preview only)");render();return;}
   setLabEngine(index);dirty();
 }
 else choices[editPage]=index;
 if(editPage==="inserts"&&menu.items[index][0]==="Rackverb")msg("Rackverb is unavailable (design preview only)");
 if(editPage==="effects"){setEffect(index===0?"":menu.items[index][0]);dirty();}
 render();
}
function showMenu(){
 paintRhythmPicker();
 const menu=menus[editPage];
 const tapePage=editPage==="inserts"&&menu.items[choices.inserts][0]==="Tape FX";
 const unisonPage=editPage==="inserts"&&menu.items[choices.inserts][0]==="Unison";
 const unisonPlayable=unisonPage&&unisonAvailable();
 $("unisonControls").hidden=!unisonPage;
 if(unisonPage){
   $("unisonOn").disabled=$("unisonMix").disabled=!unisonPlayable;
   $("unisonOn").textContent=unison.on?"Bypass Unison":"Enable Unison";
   $("unisonOn").setAttribute("aria-pressed",String(unison.on));
   $("unisonMix").value=unison.mix;
   $("unisonMix").setAttribute("aria-valuetext",unison.mix+"%");
   $("unisonMixValue").textContent=unison.mix+"%";
   $("unisonUnavailable").hidden=unisonPlayable;
 }
 $("tapeControls").hidden=!tapePage;
 const gesturesAvailable=!nativeEmptyActive()&&rig.engine==="WTS"&&keySound.value==="project";
 for(const {button,release} of tapeGestures){
   button.disabled=!gesturesAvailable;
   if(!tapePage || !gesturesAvailable)release();
 }
 if(tapePage){
   $("tapeOn").textContent=tape.on?"Bypass Tape FX":"Enable Tape FX";
   $("tapeOn").setAttribute("aria-pressed",String(tape.on));
   for(const knob of tapeControls)knob.value=tape[knob.dataset.tape];
 }
 const bass=bassFocused()&&editPage==="engines";
 const special=["arp","trackfx","envelope","fxrack"].includes(editPage), picker=editPage==="trackTwoPicker",empty=nativeEmptyActive();
 for(const key of Object.keys(menus))$(key).setAttribute("aria-pressed",editPage===key);
 $("stepPage").setAttribute("aria-pressed",editPage==="step");
 $("menuInspector").hidden=!menu&&!special&&!picker&&!empty;
 $("stepInspector").style.display=menu||special||picker||empty?"none":"";
 $("fm1Controls").hidden=empty||!special||editPage==="fxrack";
 $("arpPage").setAttribute("aria-pressed",editPage==="arp");
 $("trackFxPage").setAttribute("aria-pressed",editPage==="trackfx");
 $("fxRackPage").setAttribute("aria-pressed",editPage==="fxrack");
 $("fxRackControls").hidden=empty||editPage!=="fxrack";
 keySound.disabled=empty;
 if(empty){
   $("menuTitle").textContent="Empty slot "+nativeEmptySlot;
   $("menuDetail").textContent="No assigned engine · select another Buddy slot.";
   $("menuRows").replaceChildren();displayedMenu="nativeEmpty";
   $("chorusControls").hidden=$("scanControl").hidden=$("audition").hidden=true;
   return;
 }
 if(picker){
   $("menuInspector").style.setProperty("--section-accent",sectionColors.trackTwoPicker.accent);
   $("menuTitle").textContent="Pick engine · Track 2";
   $("menuDetail").textContent=bassLoad?"Loading Bass…":"Apply an engine, then Save to keep it with this project.";
   const menuKey=[editPage,trackTwoEngine,stagedEngine,!!bassLoad].join("/");
   if(displayedMenu!==menuKey){
     $("menuRows").replaceChildren();
     for(const [name,status] of trackTwoChoices(trackTwoEngine,stagedEngine)){
       const row=el("button",$("menuRows"),"",name+" · "+status);
       row.disabled=!!bassLoad||status==="Current"||status==="Unavailable";
       if(status==="Current")row.setAttribute("aria-current","true");
       row.onclick=()=>stageTrackTwo(name);
     }
     const apply=el("button",$("menuRows"),"","Apply");
     apply.disabled=!stagedEngine||!!bassLoad;apply.onclick=applyTrackTwo;
     const back=el("button",$("menuRows"),"","Back");
     back.onclick=closeTrackTwoPicker;
     displayedMenu=menuKey;
   }
   $("chorusControls").hidden=$("scanControl").hidden=$("audition").hidden=true;
   return;
 }
 if(bass){
   $("menuTitle").textContent="Track 2 · Bass";
   $("menuDetail").textContent="Live keys · Save stores Bass, Cutoff, and Resonance";
   $("chorusControls").hidden=$("scanControl").hidden=$("audition").hidden=true;
   if(displayedMenu!=="bass-live"){
     $("menuRows").replaceChildren();
     for(const [text,set] of [["K1 Cutoff",setBassCutoff],["K2 Resonance",setBassResonance]]){
       const label=el("label",$("menuRows"),"",text);
       const knob=el("input",label,"");knob.type="range";knob.min=0;knob.max=127;
       knob.oninput=()=>set(Number(knob.value));
     }
     displayedMenu="bass-live";
   }
   const [cutoffInput,resonanceInput]=$("menuRows").querySelectorAll("input");
   cutoffInput.value=bassCutoff;
   resonanceInput.value=bassResonance;
   return;
 }
 if(special){
  if(editPage==="fxrack"){
   $("menuInspector").style.setProperty("--section-accent",sectionColors.fxrack.accent);
   const ext=rig.fxRack.extendedView();
   const targetStep=heldFxStep()??{track:selectedTrack(),step:selected%stride};
   const stepParams=fxLocks.resolveStepParams(rig.fxRack,targetStep.track,targetStep.step);
   const lockBadge=stepParams.locked?` · Track ${targetStep.track+1} step ${targetStep.step+1} locked`:"";
   $("menuTitle").textContent="FM-1 FX Rack · "+ext.label;
   $("menuDetail").textContent="Supported browser insert route · "+ext.route+lockBadge;
   $("menuRows").replaceChildren();displayedMenu="";
   $("chorusControls").hidden=$("scanControl").hidden=true;
   $("fxRackRoute").textContent=ext.route+lockBadge;
   $("fxRackSelect").value=ext.effect;
   $("fxRackBypass").setAttribute("aria-pressed",String(ext.bypass));
   $("fxRackBypass").textContent=ext.bypass?"Bypassed":"Bypass";
   $("fxRackMix").value=stepParams.mix;
   $("fxRackChorusParams").hidden=ext.effect!=="chorus";
   $("fxRackTapeParams").hidden=ext.effect!=="tape";
   $("fxRackChorusMode").value=stepParams.chorus.mode;
   $("fxRackChorusTone").value=stepParams.chorus.tone;
   $("fxRackTapeDrive").value=stepParams.tape.drive;
   $("fxRackTapeWow").value=stepParams.tape.wow;
   $("fxRackTapeFlutter").value=stepParams.tape.flutter;
   clearStepFxLockBtn.hidden=!stepParams.locked;
   clearStepFxLockBtn.disabled=!stepParams.locked;
   $("audition").hidden=false;
   return;
  }
   const track=selectedTrack();
   $("menuTitle").textContent=editPage==="arp"?(bassFocused()?"Track 2 · Bass ARP":"FM-1 · Local Arpeggiator"):(editPage==="envelope"?"Envelope":"Track FX")+" · "+names[tracks[track].sound];
   $("menuDetail").textContent=editPage==="arp"?"Hold FM-1 keys or a chord (1/16 fixed, 72% gate). Uses the pattern tempo; does not rewrite steps. Hosted Rhythm ARP options (Random, lengths) are unavailable on local FM-1.":"These controls affect only track "+(track+1)+".";
   $("menuRows").replaceChildren();displayedMenu="";
   $("chorusControls").hidden=$("scanControl").hidden=true;
   $("arpControl").hidden=editPage!=="arp";
   $("slopeControl").hidden=editPage!=="envelope";
   $("audition").hidden=editPage!=="arp"&&!chordHeld;
   $("arpMode").value=arpMode;
   document.querySelectorAll("[data-track-fx]").forEach(el=>el.hidden=editPage!=="trackfx");
   for(const [id,i] of Object.entries(trackControls))$(id).value=tracks[track].macro[i];
   return;
 }

 if(!menu){displayedMenu="";$("audition").hidden=!chordHeld;return;}
 $("menuInspector").style.setProperty("--section-accent",sectionColors[editPage].accent);
 const index=choices[editPage];
 $("menuTitle").textContent=menu.title+" · "+menu.caption;
 const isUnavailableItem=(page,itemName)=>page==="engines"&&["Rayon","Knit"].includes(itemName)||page==="inserts"&&itemName==="Rackverb";
 if(displayedMenu!==editPage){
   $("menuRows").replaceChildren();
   menu.items.forEach(([name],i)=>{const b=el("button",$("menuRows"),"",isUnavailableItem(editPage,name)?name+" (Unavailable)":name);b.onclick=()=>chooseMenu(i);});
   displayedMenu=editPage;
 }
 Array.from($("menuRows").children).forEach((b,i)=>{b.setAttribute("aria-pressed",i===index);b.classList.toggle("active",i===index);});
 const [itemName,kind,detail]=menu.items[index];
 $("menuDetail").textContent=(isUnavailableItem(editPage,itemName)?"Unavailable · preview only · ":"")+kind+" · "+detail;
 $("scanControl").hidden=editPage!=="engines"||index!==0;
 $("scan").value=scan;
 const playable=editPage==="engines"&&[0,organIndex,ringsIndex].includes(index);
 $("organStops").value=organ.stops;$("organRotor").value=heardSpeed??organ.speed;
 $("audition").hidden=!(playable||editPage==="inserts"&&index===1||tapePage&&rig.engine==="WTS"||unisonPlayable||chordHeld);
 $("chorusControls").hidden=!((playable&&index===0)||menu.items[index][0]==="Juno chorus");
 $("chorusMode").value=chorus.mode;$("chorusTone").value=chorus.tone;
 $("chorusOn").setAttribute("aria-pressed",chorus.on);$("chorusOn").textContent=chorus.on?"Bypass Juno chorus":"Enable Juno chorus";
}
const selectedTrack=()=>Math.floor(selected/stride);
const trackControls={trackSlope:3,trackDrive:4,trackHigh:5,trackLow:6};
function trackControl(i,v){
 const track=tracks[selectedTrack()];
 if(i===0)delete track.sampleBeatMatch;
 track.macro[i]=clamp(v,0,127);dirty();render();
}
const index=i=>(Math.floor(tr/4)*4+(i>>3))*stride+page*8+i%8;
function msg(s){$("status").textContent=s;}
// A card acknowledgement belongs to the snapshot sent, not later live edits.
let unsaved=false,editSerial=0;
function dirty(){editSerial++;unsaved=true;msg(cardMode?"Unsaved changes · Simulated card":"Unsaved changes · Browser storage");}
function route(){rig.master(Number($("master").value),Number($("filter").value),line);rig.tempo(bpm());bloom.tempo(bpm());}
async function enable(){
 const audioReady=rig.enable(!!(organLoop.notes.length||Object.keys(organLoop.rotor).length));
 const ringsReady=rig.ctx && (rings.hasLane||rig.engine==="Rings") ? rings.enable(rig.ctx,rig.filter) : null;
 await Promise.all([audioReady,ringsReady]);
 route();
}
function nativeWtsScanView(){
  return trackTwoFocus&&trackTwoEngine==="WTS"&&editPage==="engines"&&choices.engines===0&&
    modulePanel?.heldWtsNote()?nativeWtsRoll.scanView(scan):null;
}
function sendState(force=false){
  const track=Math.floor(selected/stride),s=editorStep(selected),m=tracks[track].macro,start=m[1]/128,end=start+(1-start)*(m[2]+1)/128;
  if(rig.drums&&lastWaveTrack!==tracks[track].sound){
    const data=rig.drums[tracks[track].sound].getChannelData(0);peaks=[];
    for(let col=0;col<100;col++){let lo=1,hi=-1;for(let i=Math.floor(col*data.length/100);i<Math.floor((col+1)*data.length/100);i++){lo=Math.min(lo,data[i]);hi=Math.max(hi,data[i]);}peaks.push([lo,hi]);}lastWaveTrack=tracks[track].sound;
  }
  const menuIndex=choices[editPage]??0;
  const editingPad=padSelected()&&editPage==="padLoop";
  const showPad=padSelected()&&(["step","engines","padMotion","padRoll"].includes(editPage)||editingPad);
  const padNotes=showPad?[...new Set([...livePad.values()].map(n=>n.note).concat([...sequencedPad.values()]))].sort((a,b)=>a-b):[];
  const sounding=showPad?bloom.soundingTake:null;
  const padView=showPad?{notes:padNotes,step:cursor<0?-1:cursor%16,rr:sounding?.rr??null,
    status:padArmed?(clock===null?"ARMED":"REC"):livePad.size?"LIVE":clock!==null?"PLAY":"READY"}:null;
  const rackKey=[rig.fxRack.effect,rig.fxRack.bypass,rig.fxRack.mix,rig.fxRack.activeControl,rig.fxRack.chorus.mode,rig.fxRack.chorus.tone,rig.fxRack.tape.drive,rig.fxRack.tape.wow,rig.fxRack.tape.flutter].join(",");
  const nativeScan=nativeWtsScanView();
  const sKey=[JSON.stringify(nativeScan),nativeEmptyActive()?nativeEmptySlot:null,track,selected,s.velocity,s.repeats,midi,clock!==null,editPage,menuIndex,trackTwoEngine,stagedEngine,!!bassLoad,bassFocused(),bassArmed,bassCutoff,bassResonance,scan,organArmed,padArmed,rings.recording,organ.stops,heardSpeed??organ.speed,chorus.mode,chorus.tone,chorus.on,tapeBank,tape.on,...tapeParameters.map(key=>tape[key]),start,end,lastWaveTrack,arpMode,m[3],m[4],m[5],m[6],rackKey].join("/");
  const rollVisible=!$("organRoll").hidden;
  const ringsVisible=!$("ringsRoll").hidden;
  const region=editingPad?bloom.editor:null;
  if(padView && editPage==="padMotion"){
    const take=program.takes[motionTake];
    padView.motion={length:padLoop.length,lanes:motionLanes(),selection:motionSelection,
      takeLabel:"Root "+take.root+" / RR "+(take.rr+1),rate:take.samplerate,travel:bloom.slideTravel(motionTake),
      chords:[...new Set(padLoop.notes.map(n=>n.step))],head:padHead,armed:padArmed};
  }
  if(region)padView.editor=region;
  if(padView){padView.patch=panelPatch();padView.focus=padFocus;padView.program=program.name;padView.presetNotice=presetNotice;padView.factory=program!==stockProgram;padView.macros=program.macros;}
  const showRoll=padSelected()&&editPage==="padRoll";
  $("buddyPlayRoll").hidden=!showRoll;
  if(showRoll)padView.roll=padRoll.show(padLoop,program.name,padHead,padArmed,program.takes);
  $("buddyPlayPanel").hidden=!padSelected()||showRoll;
  if(!$("buddyPlayPanel").hidden)paintBuddyPanel(panelPatch(),padFocus,padNotes,Number($("master").value),program);
  const screenKey=padView?sKey+"/pad/"+program.id+"/"+padFocus+"/"+padView.patch+"/"+padView.notes+"/"+padView.rr+"/"+(editingPad?[region.index,region.midi,region.locked,region.loop,region.loopStart,region.loopEnd,!!region.peaks,region.playback?.startedAt,region.playback?.rate]:padView.step)+"/"+padView.status+(padView.motion?JSON.stringify(padView.motion):""):
    ringsVisible?sKey+"/rings/"+ringsVersion+"/"+ringsCursor:rollVisible?sKey+"/roll/"+rollRenderId+"/"+organCursor:sKey;
  let panelHeading;
  if(editPage==="arp" && bassFocused())panelHeading="BASS · TRACK 2";
  else if(trackTwoFocus && keyboardEngine()==="WTS"){
    if(editPage==="inserts")panelHeading="WTS · TRACK 2";
    if(editPage==="engines")panelHeading="ENGINE · TRACK 2";
  }else if(buddyPlayRack && keySound.value==="drums"){
    if(editPage==="trackfx")panelHeading="KIT FX · TRACK 1";
    if(editPage==="sample")panelHeading="KIT · TRACK 1";
  }
  const displayKey=padView?screenKey+"/"+presetNotice+(showRoll?JSON.stringify(padView.roll):""):screenKey+"/"+(panelHeading??"");
  if(!force&&lastScreen===displayKey)return;lastScreen=displayKey;
  const state={app:"CircuitBuddy",type:"state",track:buddyPlayRack&&keySound.value==="drums"?1:track+1,step:selected%stride+1,velocity:s.velocity,repeats:s.repeats,midi,playing:clock!==null,page:nativeEmptyActive()?"nativeEmpty":editPage,start,end,peaks,name:names[tracks[track].sound]};
  if(nativeEmptyActive())state.emptySlot=nativeEmptySlot;
  if(nativeScan)state.nativeWtsScan=nativeScan;
  if(editPage==="trackTwoPicker")state.trackTwoPicker={current:trackTwoEngine,staged:stagedEngine,loading:!!bassLoad};
  if(panelHeading)state.panelHeading=panelHeading;
  if(bassFocused()&&editPage==="engines"){state.bassCutoff=bassCutoff;state.bassResonance=bassResonance;}
  state.menuIndex=menuIndex;state.arpName=arpModes[arpMode];state.slots=m.slice();
  if(padView)state.buddyPlay=padView;
  state.scan=scan;state.chorus=chorus;state.tape=tape;state.tapeBank=tapeBank;state.organ={...organ,speed:heardSpeed??organ.speed};state.organArmed=organArmed||padArmed||rings.recording||bassArmed;
  if(editPage==="fxrack")state.fxRack=rig.fxRack.compactView();
  if(ringsVisible){
    state.ringsRoll=rings.snapshot(recordTick())??{length:16,notes:[]};
    state.ringsCursor=ringsCursor;
  }
  if(rollVisible){state.organRoll=organLoop.snapshot();state.organCursor=organCursor;}
  drawDisplay($("enlargedDisplay"),state,menus[editPage]);
  for(const peer of [$("fm").contentWindow,pop])if(peer&&!peer.closed)peer.postMessage(state,location.origin);
}
$("drumSound").replaceChildren(...names.map((name,i)=>new Option(name,String(i))));
$("drumSound").onchange=async e=>{
 const lane=tr,track=tracks[lane];selectStockSound(track,Number(e.target.value));dirty();render();
 await enable();
 const macro=rig.stockSampleTuning()&&stockSliceMode(track)
   ?track.macro.map((value,i)=>i===1?0:i===2?127:value):track.macro;
 rig.drum(track.sound,96,rig.ctx.currentTime,macro,lane,stockAudition(track));render();
};
function paintTransport(){
 $("ringsUndo").disabled=starting||clock!==null||!rings.canUndo;
 const label=starting?"Loading":clock===null?"Play":"Stop";
 if(label===paintedTransport)return;
 paintedTransport=label;
 for(const button of playButtons){
   const text=starting?label:button.id==="play"?(clock===null?"▶":"■"):
     button.id==="organPlay"?label+" pattern":label;
   if(button.textContent!==text)button.textContent=text;
   if(button.id==="play")button.setAttribute("aria-label",label);
   if(button.id==="backbeatKeysPlay")button.setAttribute("aria-label",label+" Buddy Backbeat");
   button.disabled=starting;
   button.setAttribute("aria-busy",String(starting));
 }
}
let stockFixedVelocity=false;
function render(){
 const stock=rig.stockSampleTuning();
 if(tempoPress&&(tempoPress.view!==view||tempoPress.mixer!==mixer.open||!stock||cuePads?.active()||packPicker?.active()))tempoPress=null;
 if(stockMixerRecordArmed&&(!stockMixerRecordAvailable()||stockMixerRecordMode!==stockMixerRecordContext()))disarmStockMixer();
 document.querySelector(".rhythm-case").dataset.stockPadDimmed=String(stock&&stockPadDimmed);
 if(!stock&&stickyShiftLatched){stickyShiftLatched=false;$("shiftKey").setAttribute("aria-pressed",String(panelShift||keyboardShifts.size>0));}
 if(stockMacroRecordArmed&&(!stockAutomationEditor()||mixer.open||cuePads?.active()||packPicker?.active()))disarmStockMacro();
 if((view==="DrumPads"||view==="SampleRec"||view==="Tempo"||view==="SideChain")&&!stock)view="Steps";
 tracks.forEach((track,lane)=>rig.setRhythmSideChain(lane,{source:track.sideChainSource??0,preset:stock?(track.sideChainPreset??0):0}));
 if((view==="ExpandedNote"||view==="KeyboardNote")&&!stockExpandedAvailable())leaveRhythmEffectView();
 if((view==="SliceNote"||view==="LiveSlicePoints")&&!stockSliceAvailable())leaveRhythmEffectView();
 if(view==="StockSample"&&!stockFlipAvailable())leaveRhythmEffectView();
 const tempoKey=$("tempoKey");
 tempoKey.classList.toggle("active",view==="Tempo"||!!tempoPress);
 if(stock)tempoKey.setAttribute("aria-pressed",String(view==="Tempo"||!!tempoPress));
 else tempoKey.removeAttribute("aria-pressed");
 const velocityKey=$("velocityKey");
 if(stock){
   velocityKey.setAttribute("aria-pressed",String(shiftHeld()?stockFixedVelocity:view==="Velocity"));
   velocityKey.title="Velocity editor · Shift toggles "+(stockFixedVelocity?"variable":"fixed")+" live velocity";
 }else{
   velocityKey.removeAttribute("aria-pressed");
   velocityKey.removeAttribute("title");
 }
 velocityKey.classList.toggle("active",view==="Velocity");
 if(stock&&shiftHeld())velocityKey.dataset.velocityMode=stockFixedVelocity?"fixed":"variable";
 else delete velocityKey.dataset.velocityMode;
 if(inStockStepEditor()&&!stockStepEditAvailable())leaveRhythmEffectView();
 paintTransport();
 const shortcuts=buddyShortcuts(),motion=inPadMotion();
 for(const [id,legend,action] of [["sampleRecKey","Drum Pads","Take editor"],["gateKey","Micro Step",motion?"Apply move":"Loop on / off"],["patternSettingsKey","Probability",motion?"Leave Motion":"Motion editor"]]){
   const button=$(id),caption=button.querySelector("small,em");button.disabled=!shortcuts;
   const text=shortcuts?action:legend;if(caption.textContent!==text)caption.textContent=text;
   button.dataset.unimplemented=String(!shortcuts);
   button.title=shortcuts?action:"Not implemented in the simulator";
   if(id==="sampleRecKey"&&stock){
     button.disabled=false;delete button.dataset.unimplemented;
     button.title="Sample Rec: resample playback · Shift + Sample Rec: Live Drum Pads";
   }
 }
 $("sampleRecKey").classList.toggle("active",view==="DrumPads"||view==="SampleRec");
 const probabilityKey=$("patternSettingsKey");
 const gateKey=$("gateKey");
 if(stockStepEditAvailable()){
   probabilityKey.disabled=false;delete probabilityKey.dataset.unimplemented;
   probabilityKey.title="Pattern Settings: loop start and end · Shift + Pattern Settings: Step Probability";
   gateKey.disabled=false;delete gateKey.dataset.unimplemented;
   gateKey.title="Gate: Step Gate · Shift + Gate: Micro Step";
 }
 probabilityKey.classList.toggle("active",view==="Probability"||view==="PatternSettings");
 gateKey.classList.toggle("active",view==="MicroStep"||view==="Gate");
 $("sampleKey").classList.toggle("active",view==="SampleMode"||view==="StockSample");
 if(stockMixerArrows()){
   $("first").setAttribute("aria-label","Mixer Pan page");
   $("second").setAttribute("aria-label","Mixer Level page");
 }else if(view==="ExpandedNote"||view==="KeyboardNote"){
   $("first").setAttribute("aria-label","Octave down");
   $("second").setAttribute("aria-label","Octave up");
 }else if(view==="SideChain"){
   $("first").setAttribute("aria-label","Previous Side Chain tracks");
   $("second").setAttribute("aria-label","Next Side Chain tracks");
 }else if(view==="DrumPads"){
   $("first").setAttribute("aria-label","Left-handed Drum Pads");
   $("second").setAttribute("aria-label","Right-handed Drum Pads");
 }else if(shortcuts&&(motion||editPage==="padLoop")){
   $("first").setAttribute("aria-label","Next take");$("second").setAttribute("aria-label","Previous take");
 }else{
   $("first").setAttribute("aria-label","Show sounds 5 to 8");$("second").setAttribute("aria-label","Show sounds 1 to 4");
 }
 const patterns=$("patternsKey");
 if(stock){
   patterns.setAttribute("aria-description","View Lock "+(stockViewLocked?"on":"off"));
   if(shiftHeld())patterns.dataset.stockViewLock=stockViewLocked?"on":"off";
   else delete patterns.dataset.stockViewLock;
 }else{patterns.removeAttribute("aria-description");delete patterns.dataset.stockViewLock;}
 const pageKey=$("pageSelect");
 if(stockStepPageAvailable()&&page<4){
   const length=stockLength(tr),state=length<=16?"short":page<2?"one":"two";
   pageKey.dataset.stepPage=state;
   pageKey.title=(length<=16?"Extend track to 32 steps":"Switch step page · Hold Clear to shorten without erasing")+" · Hold Duplicate to copy page 1 over page 2";
   pageKey.setAttribute("aria-label","Step Page · "+(state==="short"?"16 steps":state==="one"?"1–16":"17–32"));
 }else if(!modulePanel){
   delete pageKey.dataset.stepPage;
   pageKey.title="Switch the visible group of eight steps";
   pageKey.removeAttribute("aria-label");
 }
 const clear=$("clearKey");
 clear.title=motion?"Clear this motion point":stockMixerArrows()&&mixerMacroPage==="pan"?"Hold Clear · clockwise centers Pan; anticlockwise clears its automation":stockMixerArrows()&&stockMixerPersistence()?"Hold Clear and turn a Level knob to erase that track's automation":stockSendClearAvailable()?"Hold Clear and turn a send knob to erase that track's automation":stock?"Hold Clear and press a step pad · Shift + Clear: metronome":"Hold Clear and press a step pad";
 if(stock&&shiftHeld())clear.dataset.clickState=stockClickEnabled?"on":"off";
 else delete clear.dataset.clickState;
 $("duplicateKey").title=motion?"Copy this point to the selected empty destination":"Hold Duplicate, then press a source and destination steps on the same lane";
 const isOrgan=rig.engine==="Organ"&&editPage==="engines";
 const isRings=rig.engine==="Rings"&&editPage==="engines";
 $("ringsRoll").hidden=!isRings;
 $("viewRingsRoll").setAttribute("aria-pressed",isRings);
 $("viewOrganRoll").setAttribute("aria-pressed",isOrgan&&rollOpen);
 if(isRings){
   rings.draw(ringsCursor);
   $("ringsRec").textContent=rings.recording?"Finish recording":"Record Rings";
   $("ringsRec").setAttribute("aria-pressed",rings.recording);
 }
 $("openOrganRoll").hidden=!isOrgan||rollOpen;$("organRoll").hidden=!isOrgan||!rollOpen;
 if(!$("organRoll").hidden){
   const rotor=JSON.stringify(organLoop.rotor);
   if(previousLoop!==organLoop||previousRollNotes!==organLoop.notes||previousRotor!==rotor){
     previousLoop=organLoop;previousRollNotes=organLoop.notes;previousRotor=rotor;rollRenderId++;
   }
   drawOrganRoll(organLoop,organCursor);
 }
 $("recordOrgan").disabled=!padSelected()&&!bassFocused()&&!["Rings","Organ"].includes(rig.engine);
 $("recordOrgan").setAttribute("aria-label","Record "+(padSelected()?program.name:bassFocused()?"Bass":rig.engine));
 for(const id of ["recordOrgan","organRec"])$(id).setAttribute("aria-pressed",String(id==="recordOrgan"?organArmed||rings.recording||padArmed||bassArmed:organArmed));
 const padEditing=padSelected()&&editPage==="padLoop";
 $("padEditControls").hidden=!padEditing;
 if(padEditing){
   const take=bloom.editor;
   $("padTake").value=String(take.index);
   $("padTakeInfo").hidden=program===stockProgram;
   if(program!==stockProgram){
     const note=take.midi==null?"":("MIDI "+take.midi+" · ");
     organText("padTakeInfo",note+"Zone "+take.noteStart+"–"+take.noteEnd+" · root "+take.root+
       " · RR "+(take.rr+1)+" · "+(take.samplerate/1000)+" kHz · "+(take.loop?take.loopStart+"–"+take.loopEnd+" frames":"one-shot")+" · "+take.name);
   }
   $("padLoopToggle").setAttribute("aria-pressed",String(!!bloom.editor.loop));
   organText("padLoopToggle",bloom.editor.loop?"Loop on":"Loop off");
 }
 $("padProgramLabel").hidden=!padSelected();
 $("padSweeps").hidden=!padSelected();
 $("padRec").hidden=$("padRecState").hidden=!padSelected();
 $("padRec").setAttribute("aria-pressed",String(padArmed));
 organText("padRecState",padArmed?(clock===null?"Armed · press Play":"Recording · overdub"):
   [padLoop.notes.length?padLoop.notes.length+" pad notes":"",hasPadMotion()?"Motion recorded":""].filter(Boolean).join(" · "));
 $("organRec").textContent=organArmed?"Finish recording":"Record Organ";
 $("organUndo").disabled=organArmed||clock!==null||!organLoop.canUndo;
 organText("organRecState",organArmed?(clock===null?"Armed · press Play":"Recording · overdub"):
   organLoop.notes.length?"Recorded notes play with the pattern.":
   "Play starts the drums. Hold a chord or play the keys to hear Organ.");
 updateOrganPanel();
 $("drumChoice").hidden=editPage!=="sample";$("drumSound").value=tracks[tr].sound;
 const s=editorStep(selected);$("track").textContent=midi?"TRACK "+(buddyPlayRack?1:Math.floor(selected/stride)+1)+" / "+names[tracks[Math.floor(selected/stride)].sound].toUpperCase():"USB MIDI disconnected";
 $("step").textContent=midi?"STEP "+String(selected%stride+1).padStart(2,"0"):"Offline";
 $("muteHit").hidden=editPage!=="step";
 $("muteHit").disabled=!midi||!s.on;
 $("muteHit").textContent=s.on&&s.muted?"Unmute hit":"Mute hit";
 for(const [field,out] of [["velocity","vel"],["repeats","rep"]]){$(field).disabled=!midi;$(field).value=s[field];$(out).value=s[field];}
 const choosingEngine=view!=="Setup"&&$("shiftKey").getAttribute("aria-pressed")==="true";
 trackKeys.forEach((p,i)=>{
   if(buddyPlayRack&&!choosingEngine){
     p.disabled=kitPages?(editingFill&&i>=2):!rehearsalSlots[i];
     p.setAttribute("aria-pressed",String(kitPages?page===i:rehearsalSlots[i]===keyboardEngine()));
     p.setAttribute("aria-label",(kitPages?"Page ":"Track ")+(i+1));
     p.title=kitPages?"Steps "+(i*8+1)+"–"+(i*8+8):(rehearsalSlots[i]??"Empty engine slot");
     return;
   }
   const engine=menus.engines.items[i];
   p.disabled=choosingEngine&&!engine;
   p.setAttribute("aria-pressed",choosingEngine?i===choices.engines:i===tr);
   p.title=choosingEngine?(engine?engine[0]+(i&&i!==organIndex&&i!==ringsIndex?" · preview":""):"Unassigned"):"Track "+(i+1);
   p.setAttribute("aria-label",p.title);
 });
 dials.forEach(dial=>dial.paint());


 const samplePads=view==="StockSample"&&!cuePads?.active()&&!packPicker?.active();
 const tempoPads=view==="Tempo"&&!cuePads?.active()&&!packPicker?.active(),tempoCells=tempoPads?tempoGrid(bpm()):null;
 const grid=$("grid");
 if(!tempoPads&&grid.hasAttribute("data-tempo-display")){delete grid.dataset.tempoDisplay;grid.removeAttribute("role");grid.setAttribute("aria-label","Pattern steps");}
 if(samplePads){
   grid.dataset.stockSample="";grid.setAttribute("role","group");
   grid.setAttribute("aria-label","Rhythm Sample pads");
 }else if(grid.hasAttribute("data-stock-sample")){
   delete grid.dataset.stockSample;grid.removeAttribute("role");
   grid.setAttribute("aria-label","Pattern steps");
 }
 if(tempoPads){grid.dataset.tempoDisplay="true";grid.setAttribute("role","img");grid.setAttribute("aria-label","Tempo "+bpm()+" BPM");}
 pad.forEach((p,i)=>{
   if(p.hasAttribute("data-tempo-digit")){delete p.dataset.tempoDigit;p.disabled=false;}
   if(p.hasAttribute("data-setup-unused")){delete p.dataset.setupUnused;p.disabled=false;}
   if(p.hasAttribute("data-setup-brightness")){delete p.dataset.setupBrightness;p.disabled=false;}
   if(view==="Setup"){
     p.textContent="";p.style.outline="";
     p.classList.remove("on","head","hit-muted","fx-locked","held");
     if(i===23){
       p.dataset.setupBrightness="true";p.disabled=false;
       p.setAttribute("aria-label","Pad 24 · Grid brightness "+(stockPadDimmed?"Half":"Full"));
       p.setAttribute("aria-pressed",String(stockPadDimmed));
     }else{
       p.dataset.setupUnused="true";p.disabled=true;
       p.setAttribute("aria-label","Setup pad "+(i+1)+" · unavailable");
       p.setAttribute("aria-pressed","false");
     }
     return;
   }
   if(p.hasAttribute("data-sample-step")||p.hasAttribute("data-sample-choice")){
     delete p.dataset.sampleStep;delete p.dataset.sampleChoice;
     delete p.dataset.sampleFlipped;delete p.dataset.sampleFlipHeld;
     p.disabled=false;p.textContent="";
   }
   if(tempoPads){
     p.dataset.tempoDigit=tempoCells[i];p.disabled=true;p.textContent="";p.style.outline="";
     p.classList.remove("on","head","hit-muted","fx-locked","held");
     delete p.dataset.mixer;delete p.dataset.mutePending;
     p.setAttribute("aria-pressed","false");p.setAttribute("aria-label","Tempo display pad "+(i+1));
     p.title="Tempo "+bpm()+" BPM";return;
   }
   if(samplePads&&i>=16){
     const sound=i-16,t=tracks[tr],used=sound<names.length;
     p.dataset.sampleChoice=sound;p.disabled=!used;
     p.textContent=used?names[sound]:"";
     p.style.setProperty("--ink",t.color);
     p.classList.remove("hit-muted","head","fx-locked");p.style.outline="";
     p.classList.toggle("on",used&&sound===t.sound);
     p.dataset.sampleFlipHeld=String(sampleFlipHold?.sound===sound||
       [...gesture.values()].some(g=>g.held&&editorStep(g.n).sampleFlip===sound));
     p.setAttribute("aria-pressed",String(used&&sound===t.sound));
     p.title=used?"Sample "+names[sound]:"Unused sample pad";p.setAttribute("aria-label",p.title);
     return;
   }
   const n=samplePads?sampleViewIndex(i):index(i),r=Math.floor(n/stride);
   const cell=editorStep(n);
   if(samplePads){
     const step=n%stride+1;
     p.dataset.sampleStep=step;p.textContent=step;
     p.disabled=step>stockLength(r);
     p.dataset.sampleFlipped=String(cell.on&&cell.sampleFlip!==undefined);
     p.dataset.sampleFlipHeld=String(cell.on&&cell.sampleFlip===sampleFlipHold?.sound&&sampleFlipHold!==null);
   }
   p.style.setProperty("--ink",tracks[r].color);p.classList.toggle("on",cell.on);
   p.classList.toggle("hit-muted",cell.on&&cell.muted&&!cuePads?.active());
   p.classList.toggle("head",(editingFill?(activeSection()==="Fill"?ringsCursor:-1):laneCursor(r))===n%stride);p.setAttribute("aria-pressed",cell.on);
   const copying=duplicateSource?.index===n;
   const fxLocked=fxLocks.hasLock(r,n%stride);
   p.classList.toggle("fx-locked",fxLocked);
   p.style.outline=copying?"2px solid #8ce5a6":n===selected&&midi?"2px dashed #c5e4da":"";
   p.style.outlineOffset=copying||(n===selected&&midi)?"2px":"";
   p.title=(editingFill?"Fill · ":"")+names[stockStepSound(r,cell)]+" step "+(n%stride+1)+(cell.on&&cell.muted?" · Muted":"")+(fxLocked?" · FX lock":"")+(copying?" · Copy source":"");p.setAttribute("aria-label",p.title);
   delete p.dataset.mixer;delete p.dataset.mutePending;
   if(!mixerPads())return;
   const t=i<8?tracks[i]:null;
   p.dataset.mixer=t?(t.mute?"muted":"playing"):"idle";
   p.classList.remove("hit-muted","head","fx-locked");p.style.outline="";
   if(t)p.style.setProperty("--ink",t.color);
   p.classList.toggle("on",Boolean(t&&!t.mute));
   p.setAttribute("aria-pressed",String(Boolean(t?.mute)));
   p.title=t?"Track "+(i+1)+" "+names[t.sound]+(t.mute?" · Muted":" · Playing"):"Mixer";
   const pending=pendingMixerMutes.get(i);
   const cue=t&&pending?.track===t && t.mute!==pending.next
     ? (pending.next?"mute":"unmute") : "";
   if(cue)p.dataset.mutePending=cue;
   p.setAttribute("aria-label",t?"Mute track "+(i+1)+" "+names[t.sound]+(cue?" · Pending "+cue:""):"Unused in Mixer");});
 if(mixer.open){
   syncMuteRows();
   const hint=mixer.querySelector("p"),next=mixerHint();
   if(hint.textContent!==next)hint.textContent=next;
 }
 const down=$("first"),up=$("second");
 if(stockMixerArrows()){
   down.removeAttribute("aria-pressed");up.removeAttribute("aria-pressed");
   down.dataset.mixerArrowLit=String(mixerMacroPage==="volume");
   up.dataset.mixerArrowLit=String(mixerMacroPage==="pan");
 }else{
   delete down.dataset.mixerArrowLit;delete up.dataset.mixerArrowLit;
   const left=view==="DrumPads"?leftHandedDrums:tr>=4;
   down.setAttribute("aria-pressed",left);up.setAttribute("aria-pressed",!left);
 }
 $("soundColor").value=tracks[tr].color;
 const cueOverlay=cuePads?.active();
 if(sections){
   const native=nativeSections();
   $("cuePadsShortcut").hidden=native;
   $("nativeCueControls").hidden=!native;
   $("editSection").options[1].textContent=native?"Fill":"Fill · one bar";
   if(native)paintNativeCueStatus();
   else cuePads?.paint(pad,sections.live,sections.pending,cursor>=0&&cursor%4<2,clock!==null);
   paintNativeWtsStatus();
 }
 $("mute").textContent=(tracks[tr].mute?"Unmute ":"Mute ")+names[tr];
 $("grid").hidden=view!=="Steps"&&view!=="Setup"&&!samplePads&&!tempoPads&&!cueOverlay;
 $("grid").style.display=$("grid").hidden?"none":"grid";
 $("fxpad").hidden=view!=="FX"||cueOverlay;trackFxPads.hidden=view!=="TrackFX"||cueOverlay;
 paintGridMutes();
 liveDrumGrid.hidden=view!=="DrumPads"||Boolean(cueOverlay)||Boolean(packPicker?.active());
 if(liveDrumGrid.hidden){delete $("recordOrgan").dataset.recordQuantise;stockDrumRecordArmed=false;cancelLiveDrumRepeat();}
 else{paintLiveDrumRepeat();paintDrumPadRecord();}
 $("seqView").classList.toggle("active",view==="Steps"||view==="ExpandedNote"||view==="SliceNote"||view==="LiveSlicePoints"||view==="KeyboardNote");$("mixerKey").classList.toggle("active",view==="FX"||mixer.open);
 const stockFxView=view==="TrackFX"||view==="SideChain";
 $("fxView").classList.toggle("active",stockFxView);$("fxView").setAttribute("aria-pressed",stockFxView);
 const recState=(organArmed||padArmed||rings.recording||bassArmed)?" · REC ARMED":"";
 $("viewInfo").textContent=(view==="Tempo"?`Tempo/Swing · ${bpm()} BPM · Swing ${stockSwing}% · Click ${stockClickLevel}%`:view==="DrumPads"?"Live Drum Pads · "+(stockFixedVelocity?"Fixed at 96":"Variable velocity")+(stockDrumRecordArmed?(clock===null?" · Armed · Press Play":" · Recording taps and repeats"):" · Audition only"):view==="TrackFX"?"Track FX · "+(sendFamily==="delay"?"Delay":"Reverb")+" sends · "+(stockMixerRecordArmed?(clock===null?"Armed · Press Play":"Recording send automation"):rig.stockSampleTuning()?"Saved with project":"Session only"):view==="FX"?(stockGridFxControls()?stockGridMapInfo():"Demo pack: hold pads 25–28 for 1/4–1/32 Gater. Latest hold wins. Pad 16 latches for this view only. Other effects are not implemented."): (buddyPlayRack?"Buddy Grid · Track 1 Drum Kit · Sounds ":"Tracks ")+(Math.floor(tr/4)*4+1)+"–"+(Math.floor(tr/4)*4+4)+" · Steps "+(page*8+1)+"–"+(page*8+8)+(buddyPlayRack?(kitFollow?" · Follow ON":" · Pinned (tap Patterns to follow)"):""))+recState;
 paintSideChain(cueOverlay||packPicker?.active());
 if(samplePads){
   const base=Math.floor(page/2)*16;
   $("viewInfo").textContent="Track "+(tr+1)+" · Sample · Steps "+(base+1)+"–"+(base+16)+" · "+(stockSampleFlipRecordArmed?(clock===null?"Armed · Press Play":"Recording sample flips"):"Hold a sound, tap a step");
   paintSampleFlipRecord();
 }else if(stockSampleFlipRecordArmed)disarmSampleFlipRecord();
 paintExpandedNote(cueOverlay||packPicker?.active());
 paintKeyboardNote(cueOverlay||packPicker?.active());
 paintSliceNote(cueOverlay||packPicker?.active());
 paintStockStepEditor(cueOverlay||packPicker?.active());
 paintStockSampleMode(cueOverlay||packPicker?.active());
 paintSampleRec(cueOverlay||packPicker?.active());
 if(stockMixerRecordAvailable())paintStockMixerRecord();
 if(view==="FX")paintGridPerformance();else{gridPackSaveButton.hidden=true;gridPackDiscardButton.hidden=true;}
 if(view!=="Setup"&&$("grid").getAttribute("aria-label")==="Setup pads")$("grid").setAttribute("aria-label","Pattern steps");
 if(view==="Setup"){
   $("viewInfo").textContent="Setup · Sticky Shift "+(stockStickyShift?"On":"Off")+" · Pad 24 brightness "+(stockPadDimmed?"Half":"Full")+" · Play to exit. Other setup controls unavailable.";
   $("grid").setAttribute("aria-label","Setup pads");$("play").setAttribute("aria-label","Exit Setup");
 }
 if(view==="TrackFX")paintTrackSendPads();
 demoStepPage.value=page;
 if(packPicker?.active()){
   $("grid").hidden=false;$("grid").style.display="grid";
   $("fxpad").hidden=true;trackFxPads.hidden=true;
   packPicker.draw(pad,$("viewInfo"));
 }
 modulePanel?.picker(Boolean(packPicker?.active()));
 modulePanel?.gridFx?.(view==="FX");
 modulePanel?.recording(padArmed||bassArmed);
 if(modulePanel){
   let target=null;
   if(view==="Steps"&&!mixer.open&&!$("panelSettings").open&&!padArmed&&!shiftHeld()&&!cardBusy&&
      !cuePads?.active()&&!packPicker?.active()){
     const engine=keyboardEngine();
     if(engine==="WTS"&&editPage==="engines"&&choices.engines===0)
       target={slot:9,label:"WTS Scan",value:scan};
     if(engine==="Drums"&&editPage==="sample"&&selectedTrack()===0)
       target=nativeKitStartTarget();
   }
   modulePanel.startTarget(target);
 }
 modulePanel?.hostTransport(clock!==null);
 paintTempoPeek();showMenu();sendState();
}
function cancelAll(){
 cancelSampleFlip();
 stockStepPreviewEpoch++;stockStepPress=null;
 for(const i of [...gesture.keys()])release(i,true);
 fxLockSession.releaseStep();
 if(cancelMixerMutes())render();
}
function selectTrack(i){
 if(i!==tr){finishStockMacroLive();disarmSampleFlipRecord();disarmKeyboardRecord();}
 cancelStepModifiers();cancelAll();
 if(tr!==i){
   if(view==="KeyboardNote")cancelKeyboardNote();
   if(view==="ExpandedNote")cancelExpandedNote();
   if(view==="SliceNote"||view==="LiveSlicePoints")cancelSliceNote();
 }
 tr=i;selected=tr*stride+page*8+selected%8;render();
}
function setPage(p){if(view==="KeyboardNote")clearHeldKeyboardSteps();if(buddyPlayRack&&clock!==null)kitFollow=false;cancelStepModifiers();cancelAll();page=editingFill?p%2:p;selected=tr*stride+page*8+selected%8;render();}
const stockStepSound=(lane,step)=>rig.stockSampleTuning()?(step.sampleFlip??tracks[lane].sound):tracks[lane].sound;
const sampleViewIndex=i=>tr*stride+Math.floor(page/2)*16+i;
function cancelSampleFlip(){
 sampleFlipHold=null;samplePreviewEpoch++;
}
function playSampleChoice(sound,lane,velocity=96){
 const track=tracks[lane],token=samplePreviewEpoch;
 const patch=track.sampleNoteMode==="slice"
   ?track.macro.map((v,i)=>i===1?0:i===2?127:v):track.macro;
 enable().then(()=>{
   if(token===samplePreviewEpoch)rig.drum(sound,velocity,rig.ctx.currentTime,patch,lane,stockAudition(track));
 }).catch(()=>msg("Audio unavailable"));
}
function startSampleChoice(i,owner,pressure=0){
 if(cardBusy||sampleFlipHold||i-16>=names.length)return;
 const sound=i-16,lane=tr,record=stockSampleFlipRecordArmed;
 const velocity=record?(stockFixedVelocity?96:pressure>0?clamp(Math.round(pressure*127),1,127):127):96;
 sampleFlipHold={i,owner,sound,lane,since:performance.now(),used:record};
 if(record&&clock!==null&&sampleFlipRecordAvailable()&&sections?.live!=="Fill"&&rig.ctx)
   recordStockTap(lane,velocity,sound);
 playSampleChoice(sound,lane,velocity);render();
}
// The stock editor owns whole sparse step records and separate FX locks.
// Compare canonical snapshots so a copied lock can overwrite a stale one
// even if the destination's note/velocity already match.
const duplicateSnapshotKey=value=>JSON.stringify(value,(_,v)=>v&&typeof v==="object"&&!Array.isArray(v)?
 Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
// Sparse automation carries across steps while playing. Erasing its last
// reachable point must not leave an orphaned override sounding forever.
// Only inspect the playback range; hidden points stay saved for later.
function resetOrphanedStockAutomation(lane,removed){
 if(!rig.stockSampleTuning()||editingFill||clock===null)return;
 const {start,end}=stockRange(lane);
 const row=steps.slice(lane*stride+start,lane*stride+end+1);
 const orphaned=(field,key)=>!row.some(step=>Object.hasOwn(step[field]??{},key));
 for(const key of Object.keys(removed.stockMacroAutomation??{}))
   if(orphaned("stockMacroAutomation",key)&&!Object.hasOwn(stockMacroLivePoints(lane),key)&&stockAutomationState)
     delete stockAutomationState[lane][key];
 if(!stockMixerPersistence())return;
 for(const key of Object.keys(removed.stockMixerAutomation??{})){
   if(!orphaned("stockMixerAutomation",key)||Object.hasOwn(liveStockMixerPoints(lane),key)||
      !Object.hasOwn(stockMixPlayback?.[lane]??{},key))continue;
   delete stockMixPlayback[lane][key];
   // Reset only the erased field and cancel any scheduled mixer lookahead.
   if(key==="delay"||key==="reverb")rig.setRhythmSends(lane,{[key]:laneMix[lane][key]});
   else rig.setRhythmMix(lane,stockMixerAudioPoint({[key]:laneMix[lane][key]}));
 }
}
function handleStepModifiers(n,track){
 if(!mixer.open&&(duplicateHeld||duplicateArmed)){
   if(duplicateBlocked||cardBusy)return true;
   const step=editorStep(n),complete=stockMixerPersistence()&&!editingFill;
   if(!duplicateSource){
     const locks=complete?fxLocks.getLocks(track,n%stride):null;
     if(step.on||complete&&(step.stockMacroAutomation||step.stockMixerAutomation||Object.keys(locks).length)){
       duplicateSource={index:n,track,step:complete?structuredClone(step):{...step},locks};render();
     }
   }else if(track===duplicateSource.track&&n!==duplicateSource.index){
     const source=duplicateSource.step,locks=complete?duplicateSource.locks:null;
     const stepChanged=complete?duplicateSnapshotKey(step)!==duplicateSnapshotKey(source):
       !step.on||step.velocity!==source.velocity||step.repeats!==source.repeats||!!step.muted!==!!source.muted||probabilityLevel(step)!==probabilityLevel(source)||step.microSteps!==source.microSteps||step.gate!==source.gate||step.samplePitch!==source.samplePitch||step.sampleFlip!==source.sampleFlip||step.sampleSlice?.index!==source.sampleSlice?.index||step.sampleSlice?.count!==source.sampleSlice?.count||JSON.stringify(step.stockMacroAutomation)!==JSON.stringify(source.stockMacroAutomation)||JSON.stringify(step.stockMixerAutomation)!==JSON.stringify(source.stockMixerAutomation);
     const locksChanged=locks!==null&&duplicateSnapshotKey(fxLocks.getLocks(track,n%stride))!==duplicateSnapshotKey(locks);
     if(stepChanged||locksChanged){
       if(stepChanged)writeEditorStep(n,complete?structuredClone(source):{...source});
       if(locksChanged){
         fxLocks.clearLock(track,n%stride);
         for(const [effect,params] of Object.entries(locks))
           for(const [param,value] of Object.entries(params))fxLocks.setLock(track,n%stride,effect,param,value);
       }
       dirty();render();
     }
   }
   return true;
 }
 if(!mixer.open&&(clearHeld||clearNext)){
   clearNext=false;paintClear();
   const step=editorStep(n);
   const clearedLock=fxLocks.clearLock(track,n%stride);
   if(step.on||step.velocity!==96||step.repeats!==1||probabilityLevel(step)!==8||step.microSteps!==undefined||step.gate!==undefined||step.samplePitch!==undefined||step.sampleFlip!==undefined||step.sampleSlice!==undefined||step.stockMacroAutomation!==undefined||step.stockMixerAutomation!==undefined||clearedLock){
     if(clearedLock)rig.applyFxRack();
     writeEditorStep(n,{on:false,velocity:96,repeats:1});
     resetOrphanedStockAutomation(track,step);dirty();
   }
   render();return true;
 }
 return false;
}
function press(i,owner,pressure=0){
 if(view==="Setup"){if(i===23)toggleStockPadBrightness();return;}
 if(packPicker?.press(i))return;
 if(cuePads?.consume(i))return;
 if(view==="Tempo")return;
 const sampleView=view==="StockSample";
 if(sampleView&&i>=16){
   // Step modifiers address only the upper sequencer pads, never sample choices.
   if(!(clearHeld||clearNext||duplicateHeld||duplicateArmed))startSampleChoice(i,owner,pressure);
   return;
 }
 if(gesture.has(i)||(view!=="Steps"&&!sampleView))return;
 if(mixerPads()){
   if(i<tracks.length){
     const track=tracks[i];
     if(modulePanel){track.mute=!track.mute;syncMuteRows();dirty();}
     else if(!pendingMixerMutes.has(i))pendingMixerMutes.set(i,{owner,track,next:!track.mute});
   }
   render();return;
 }
 const n=sampleView?sampleViewIndex(i):index(i),track=Math.floor(n/stride);
 if(sampleView&&(n%stride>=stockLength(track)||cardBusy))return;
 if(handleStepModifiers(n,track))return;
 if(sampleView&&sampleFlipHold?.lane===track){
   const step=editorStep(n),sound=sampleFlipHold.sound;
   sampleFlipHold.used=true;
   if(!step.on||step.sampleFlip!==sound){
     writeEditorStep(n,{...step,on:true,sampleFlip:sound});dirty();
   }
   render();return;
 }
 tr=track;if(midi){
   selected=n;
   if(!buddyPlayRack||keySound.value==="drums")editPage="sample";
 }
 const step=editorStep(n),sound=stockStepSound(track,step);
 enable().then(()=>{rig.drum(sound,step.velocity,rig.ctx.currentTime,tracks[track].macro,track,stockAudition(tracks[track]));render();}).catch(()=>msg("Audio unavailable"));
 if(buddyPlayRack&&!kitPages){render();return;}
 const g={n,held:false,since:performance.now()};gesture.set(i,g);
 g.timer=setTimeout(()=>{g.held=true;tr=Math.floor(n/stride);fxLockSession.holdStep(tr,n%stride);if(midi){selected=n;if(editPage!=="fxrack")editPage="step";}render();},350);pad[i].classList.add("held");
}
function release(i,cancel=false,owner){
 if(sampleFlipHold?.i===i){
   const {sound,lane,since,used,owner:heldBy}=sampleFlipHold;
   if(owner!==undefined&&owner!==heldBy)return;
   sampleFlipHold=null;
   if(!cancel&&!used&&view==="StockSample"&&lane===tr&&performance.now()-since<350&&tracks[lane].sound!==sound){
     selectStockSound(tracks[lane],sound);dirty();
   }
   render();return;
 }
 const pending=pendingMixerMutes.get(i);
 if(pending){
   if(owner!==undefined && owner!==pending.owner)return;
   pendingMixerMutes.delete(i);
   if(!cancel && mixerPads() && !modulePanel && tracks[i]===pending.track && pending.track.mute!==pending.next){
     pending.track.mute=pending.next;
     dirty();
   }
   render();return;
 }
 const g=gesture.get(i);if(!g)return;gesture.delete(i);clearTimeout(g.timer);pad[i].classList.remove("held");
 if(gesture.size===0)fxLockSession.releaseStep();
 if(!cancel){if(g.held||performance.now()-g.since>=350){tr=Math.floor(g.n/stride);if(midi)selected=g.n;}
 else{
   const step=editorStep(g.n);
   const toggled={...step,on:!step.on};
   delete toggled.muted;
   if(!toggled.on&&rig.stockSampleTuning())delete toggled.sampleFlip;
   writeEditorStep(g.n,toggled);
   if(!editingFill&&!step.on)growDemoPattern(g.n);
   dirty();
 }}render();
}
function el(tag,container,cls,label){const e=document.createElement(tag);container.append(e);if(cls)e.className=cls;if(label)e.textContent=label;return e;}
$("bank").setAttribute("aria-label","Track selectors");
const demoPageLabel=el("label",document.querySelector(".rhythm-side > .controls"),"","Demo step page ");
const demoStepPage=el("select",demoPageLabel);
demoStepPage.setAttribute("aria-label","Demo step page");
for(let i=0;i<8;i++)demoStepPage.add(new Option((i*8+1)+"–"+(i*8+8),i));
demoStepPage.onchange=()=>setPage(Number(demoStepPage.value));
$("editSection").onchange=()=>{
 cuePads?.cancel();cancelAll();cancelStepModifiers();closeMixer();leaveRhythmEffectView();
 editingFill=$("editSection").value==="Fill";
 for(const option of demoStepPage.options)option.disabled=editingFill&&Number(option.value)>1;
 setPage(page);
};
function pressTrack(i,event){
 if(trackPress)return;
 cancelStepModifiers();
 if(event.shiftKey||$("shiftKey").getAttribute("aria-pressed")==="true"){
   if(menus.engines.items[i])trackPress={i,engine:true};
   return;
 }
 if(buddyPlayRack){
   trackPress={i,rack:true,shortcut:sampleHeld};return;
 }
 trackPress={i,at:performance.now(),prior:{tr,selected,editPage,view,page}};
 leaveRhythmEffectView();
 tr=i;selected=tr*stride+page*8+selected%8;editPage="sample";
 // A stock Track gesture opens the actual Sample pad bank, not just the
 // old demo inspector. An assigned hosted engine keeps its existing route.
 if(stockMixerPersistence()&&stockFlipAvailable()){
   trackPress.stockSample=true;view="StockSample";
   // Track preview is navigation, never a request to extend a short pattern.
   // The explicitly separate 64-step demo still has its own page picker.
   if(Math.floor(page/2)*16>=stockLength(tr)){
     page=Math.max(0,Math.floor((stockLength(tr)-1)/16)*2);
     selected=tr*stride+page*8+selected%8;
   }
 }
 render();
}
function releaseTrack(i,cancelled){
 if(trackPress?.i!==i)return;
 const {rack,engine,at,prior,shortcut,stockSample}=trackPress;trackPress=null;
 if(rack){
   if(cancelled)return;
   if(kitPages)setPage(i);
   else if(rehearsalSlots[i]){
     selectKeyboardEngine(rehearsalSlots[i]);
     if(shortcut)openSequencer();
   }
   return;
 }
 if(engine){
   if(cancelled)return;
   openPage("engines");chooseMenu(i);
   msg(menus.engines.items[i][0]+(i&&i!==organIndex&&i!==ringsIndex?" · unavailable (preview only)":" · playable synth"));
 }else if(cancelled||performance.now()-at>=trackHoldMS){
   const returningSample=stockSample&&view==="StockSample";
   if(returningSample){leaveRhythmEffectView();page=prior.page;}
   ({tr,selected,editPage}=prior);
   // Restore the view, not a latched or held performance effect. Leaving
   // Grid FX released those on press; don't silently reapply them.
   if(view==="Steps"||returningSample)view=prior.view;
   render();
 }
}
function adjustPadMarker(which,frame){
 if(!bloom.editor.loop)return;
 const step=which==="loopPosition"&&padArmed&&clock!==null?recordTick()%padLoop.length:undefined;
 bloom.setMarker(which,frame,step);dirty();render();
}
resetTakeMenu();
function markerUnit(){return Math.max(1,Math.round(bloom.editor.samplerate*.05));}
function lastLoopPosition(){const e=bloom.editor;return e.frames-(e.loopEnd-e.loopStart);}
async function loadSelectedTake(){
 const player=bloom;
 try{await enable();await player.load(rig.ctx,[],player.editor.index);if(player===bloom)sendState(true);}
 catch(error){if(player===bloom)msg("Could not load waveform · "+error.message);}
}
function selectTake(i){bloom.select(i);render();loadSelectedTake();}
$("padTake").onchange=()=>selectTake(Number($("padTake").value));
$("padTakeLock").onchange=()=>{bloom.setLocked($("padTakeLock").checked);render();};
$("padLoopToggle").onclick=()=>{bloom.toggleLoop();dirty();render();};
function stockAutomationEditor(){return stockSampleNoteAvailable()&&["Velocity","Gate","Probability"].includes(view);}
function writeStockMacroAt(n,points){
 const old=editorStep(n),next=writeStockMacroPoints(old,points);
 if(next===old)return;
 writeEditorStep(n,next);dirty();
}
function syncStockMacroLive(){
 const take=stockMacroLive;
 if(!take?.active||clock===null||!rig.ctx)return;
 for(const column of take.due(drumPadStepClock.lanes[take.lane],rig.ctx.currentTime))
   writeStockMacroAt(take.lane*stride+column,take.points);
}
function finishStockMacroLive(){syncStockMacroLive();stockMacroLive=null;}
function disarmStockMacro(){finishStockMacroLive();stockMacroRecordArmed=false;}
function stockMacroLivePoints(lane){return stockMacroLive?.lane===lane?stockMacroLive.points:{};}
const stockGridMixerPage=()=>stockGridFxControls()&&["volume","pan"].includes(gridMacroSelection());
const stockMixerRecordContext=()=>view==="TrackFX"?"FX sends":stockMixerArrows()?"Mixer":stockGridMixerPage()?"Grid FX Mixer":null;
const stockMixerRecordKind=kind=>stockMixerRecordMode==="FX sends"?["delay","reverb"].includes(kind):["volume","pan"].includes(kind);
function stockMixerRecordAvailable(){
 return stockMixerRecordContext()!==null&&stockMixerPersistence()&&!editingFill&&sections?.live!=="Fill"&&!cuePads?.active()&&!packPicker?.active();
}
function paintStockMixerRecord(){
 const record=$("recordOrgan");
 record.disabled=cardBusy;record.setAttribute("aria-pressed",String(stockMixerRecordArmed));
 record.setAttribute("aria-label",(stockMixerRecordArmed?"Disarm ":"Arm ")+stockMixerRecordContext()+" automation");
}
function toggleStockMixerRecord(){
 if(!stockMixerRecordAvailable()||cardBusy)return;
 cancelDials();const mode=stockMixerRecordContext();
 if(stockMixerRecordArmed)disarmStockMixer();else{stockMixerRecordArmed=true;stockMixerRecordMode=mode;}
 render();msg(mode+(stockMixerRecordArmed?" automation armed · Turn "+(mode==="FX sends"?"Delay or Reverb":"Level or Pan")+" during Play":" automation disarmed"));
}
function writeStockMixerAt(lane,column,points){
 const n=lane*stride+column,old=steps[n],next=writeStockMixerPoints(old,points);
 if(old===next)return;writeEditorStep(n,next);dirty();
}
function syncStockMixerLive(){
 if(!stockMixerLive.size||clock===null||!rig.ctx)return;
 for(const [lane,take] of stockMixerLive){
   if(!take.active)continue;
   const columns=take.due(drumPadStepClock.lanes[lane],rig.ctx.currentTime);
   if(!tracks[lane].mute&&sections?.live!=="Fill")for(const column of columns)writeStockMixerAt(lane,column,take.points);
 }
}
function disarmStockMixer(){syncStockMixerLive();stockMixerLive.clear();stockMixerRecordArmed=false;stockMixerRecordMode=null;}
function liveStockMixerPoints(lane){return stockMixerLive.get(lane)?.points??{};}
function changeStockMixerLive(target,value){
 const {lane,kind}=target;
 if(!stockMixerRecordAvailable()||cardBusy||clock===null||tracks[lane].mute||sections?.live==="Fill"||!rig.ctx){
   msg("Unmuted Verse track and Play required to record "+(stockMixerRecordContext()??"Mixer")+" automation");render();return;
 }
 syncStockMixerLive();
 const now=rig.ctx.currentTime;
 let take=stockMixerLive.get(lane);
 if(!take){take=new StockMacroLiveCapture(lane,now);stockMixerLive.set(lane,take);}
 take.turn(kind,value);
 const col=drumPadStepClock.columnAt(lane,now);
 if(col!==undefined)writeStockMixerAt(lane,col,{[kind]:value});
 if(stockMixPlayback)stockMixPlayback[lane][kind]=value;
 rig.scheduleRhythmMix(lane,stockMixerAudioPoint({[kind]:value}),now,{replace:true});
 render();
}
function stockEditorPoints(n){
 const lane=Math.floor(n/stride),column=n%stride;
 const order=stockPlayingOrders?.[lane]??tracks[lane].stockPlayOrder??"forward";
 return stockPreviewMacroPoints(c=>editorStep(lane*stride+c),column,stockRange(lane),order);
}
function stockAutomationPlayback(playback,points){
 return Object.hasOwn(points??{},0)?{...playback,automatedTune:true}:playback;
}
function dialTarget(i,shift=false){
 if(view==="Setup")return {kind:"unused",min:0,max:127};
 if(stockAutomationEditor()&&stockMacroRecordArmed){
   const n=stockStepPress?.n;
   const limits={lane:tr,min:i===0?-60:0,max:i===0?60:127,step:i===0&&(shiftHeld()||shift)?5:1};
   if(n===undefined&&clock!==null)return {kind:"stockAutomationLive",...limits};
   if(n===undefined||!editorStep(n).on)return {kind:"stockAutomationIdle",min:0,max:127};
   return {kind:"stockAutomation",n,...limits};
 }
 if(stockGridFxControls()){
   const page=gridMacroSelection();
   if(typeof page==="number"){
     const family=gridFamilies[page],pad=family.activePad,preset=presetForGridFamily(page,pad);
     if(i===1){
       const options=gridAudition.available(page,pad);
       return {kind:"gridType",family,pad,preset,index:page,options,min:0,max:Math.max(0,options.length-1)};
     }
     const triplets=family===repeatFX||family===performanceFX;
     if(((triplets||family===reverserFX)&&i===0)||(triplets&&i===2))return {kind:"gridRate",family,pad,preset,param:i===0?"Rate":"Triplets",min:0,max:i===0?3:1};
     if(family===repeatFX&&i===4)return {kind:"gridParameter",family,pad,preset,param:"Wet/Dry",key:"mix",min:0,max:100};
     if(family===digitiseFX&&(i===0||i===2))return {kind:"gridParameter",family,pad,preset,param:i===0?"Sample Reduction":"Bitcrush",key:i===0?"sampleReduction":"bitcrush",min:0,max:100};
     if(family===vinylFX&&gridVinylMacros[i]){
       const [key,param]=gridVinylMacros[i];
       return {kind:"gridParameter",family,pad,preset,param,key,min:0,max:100};
     }
     if(family===phaserFX&&gridPhaserMacros[i]){
       const [key,param,options]=gridPhaserMacros[i];
       return {kind:"gridParameter",family,pad,preset,param,key,options,min:0,max:gridPhaserSpecs[key].max};
     }
     if(family===autoFilterFX&&gridFilterMacros[i]){
       const [key,param,options]=gridFilterMacros[i];
       return {kind:"gridParameter",family,pad,preset,param,key,options,min:0,max:gridFilterSpecs[key].max};
     }
     return {kind:"gridUnused",preset,min:0,max:1};
   }
   return {kind:page,lane:i,min:page==="pan"?-100:0,max:page==="pan"?100:127};
 }
 if(view==="SampleRec"&&i===7)return {kind:"monitorLevel",min:-60,max:12};
 if(view==="SampleRec"&&(i===1||i===2)){
   const clip=editableSampleRecClip();
   if(!clip)return {kind:"unused",min:0,max:100};
   const {audio}=clip,[start,end]=sampleRecWindow(clip),frames=audio.sampleRate/1000;
   return {kind:"sampleRecTrim",clip,step:10,min:i===1?0:1,
     max:i===1?Math.floor(Math.max(0,end-frames)/frames):Math.ceil((audio.length-start)/frames)};
 }
 if(view==="SliceNote"&&(i===1||i===2)&&stockSliceAvailable()&&!mixer.open&&!packPicker?.active()&&!cuePads?.active()){
   const track=tracks[tr],target={kind:"sliceTrim",lane:tr,sound:track.sound,count:stockSliceCount(track),
     index:Math.min(stockSliceCount(track)-1,Math.max(0,sliceSelected)),step:32};
   return {...target,min:i===1?0:1,max:sliceUnits-dialSliceTrim(target)[2-i]};
 }
 if(view==="Tempo"&&rig.stockSampleTuning())
   return i===0?{kind:"tempo",min:40,max:240}:i===1?{kind:"swing",min:20,max:80}:i===4?{kind:"clickLevel",min:0,max:100}:{kind:"unused",min:0,max:100};
 if(inPadMotion()&&view==="Steps")return {kind:"motion",min:0,max:motionMax(i)};
 if(editPage==="padLoop"&&padSelected()&&!mixer.open&&(i===1||i===2))
   return {kind:i===1?"loopStart":"loopEnd",min:0,max:Math.ceil(bloom.editor.frames/markerUnit())};
 if(editPage==="padLoop"&&padSelected()&&!mixer.open&&i===3)
   return {kind:"loopPosition",min:0,max:Math.ceil(lastLoopPosition()/markerUnit())};
 if(buddyShortcuts()&&editPage==="padLoop")return {kind:"padMacro",min:0,max:100};
 if(padPerformance()&&view==="Steps")return {kind:"padMacro",min:0,max:100};
 const kind=view==="TrackFX"?sendFamily:mixer.open?(shiftHeld()||shift||stockMixerArrows()&&mixerMacroPage==="pan"?"pan":"volume"):"macro";
 if(kind==="macro"&&i===0&&rig.stockSampleTuning())
   return {kind:"stockTune",lane:tr,min:-60,max:60,step:shiftHeld()||shift?5:1};
 return {kind,lane:kind==="macro"?tr:i,min:kind==="pan"?-100:0,max:kind==="pan"?100:127};
}
// Preserve saved macro bytes; Shift changes only the stock trim gesture.
const stockTrimDial=(i,target)=>target.kind==="sampleRecTrim"||target.kind==="sliceTrim"||target.kind==="macro"&&(i===1||i===2)&&rig.stockSampleTuning();
const STOCK_TRIM_FINE_RATIO=4;
function dialValue(i,target){
 const {kind,lane}=target;
 if(kind==="stockAutomationIdle")return 0;
 if(kind==="stockAutomation"||kind==="stockAutomationLive"){
   const live=kind==="stockAutomationLive",track=tracks[lane];
   const points=live?{...stockAutomationState?.[lane],...stockMacroLivePoints(lane)}:stockEditorPoints(target.n);
   if(i===0&&!Object.hasOwn(points,0)){
     const match=activeBeatMatch(track,live?track.sound:stockStepSound(lane,editorStep(target.n)));
     if(match)return clamp(Math.round(Math.log2(match.rate)*60),-60,60);
   }
   const v=stockMacroAt(track.macro,points)[i];return i===0?stockTuneStep(v):v;
 }
 if(kind==="gridType"){return Math.max(0,target.options.indexOf(gridMacroSelection()));}
 if(kind==="gridRate"){
   const division=target.family.activeDivision,triplet=gridTripletDivisions.includes(division);
   return target.param==="Triplets"?Number(triplet):Math.max(0,(triplet?gridTripletDivisions:gridStraightDivisions).indexOf(division));
 }
 if(kind==="gridParameter")return target.family.activeParameters[target.key];
 if(kind==="gridUnused")return 0;
 if(kind==="monitorLevel")return sampleRecMonitorDb;
 if(kind==="sampleRecTrim"){
   const [start,end]=sampleRecWindow(target.clip),rate=target.clip.audio.sampleRate;
   return i===1?Math.round(start*1000/rate):Math.max(1,(end===target.clip.audio.length?Math.ceil:Math.round)((end-start)*1000/rate-1e-9));
 }
 if(kind==="sliceTrim")return dialSliceTrim(target)[i-1];
 if(kind==="tempo")return bpm();
 if(kind==="clickLevel")return stockClickLevel;
 if(kind==="swing")return stockSwing;
 if(kind==="unused")return 0;
 if(kind==="motion")return motionDialValue(i);
 if(kind==="padMacro")return panelPatch()[i];
 if(kind==="loopStart"||kind==="loopEnd")return bloom.editor[kind]/markerUnit();
 if(kind==="loopPosition")return bloom.editor.loopStart/markerUnit();
 if(kind==="stockTune"){
   const match=activeBeatMatch(tracks[lane]);
   return match?Math.round(Math.log2(match.rate)*60):stockTuneStep(tracks[lane].macro[0]);
 }
 if(["volume","pan","delay","reverb"].includes(kind)&&stockMixerPersistence()&&clock!==null)
   return liveStockMixerPoints(lane)[kind]??stockMixPlayback?.[lane]?.[kind]??laneMix[lane][kind];
 return kind==="macro"?tracks[lane].macro[i]:laneMix[lane][kind];
}
function changeDial(i,target,value){
 const {kind,lane,min,max}=target;
 const v=clamp(Math.round(value),min,max);
 if(kind==="unused"||kind==="gridUnused"||kind==="stockAutomationIdle")return;
 if(kind==="stockAutomation"||kind==="stockAutomationLive"){
   if(!stockAutomationEditor()||!stockMacroRecordArmed||cardBusy||target.lane!==tr)return;
   const value=i===0?stockTuneByte(v):v;
   if(kind==="stockAutomationLive"){
     if(clock===null||stockStepPress)return;
     syncStockMacroLive();
     stockMacroLive??=new StockMacroLiveCapture(tr,rig.ctx.currentTime);
     stockMacroLive.turn(i,value);
     const col=drumPadStepClock.columnAt(tr,rig.ctx.currentTime);
     if(col!==undefined)writeStockMacroAt(tr*stride+col,{[i]:value});
     if(stockAutomationState)stockAutomationState[tr][i]=value;
   }else{
     if(stockStepPress?.n!==target.n||!editorStep(target.n).on)return;
     syncStockMacroLive();stockMacroLive?.release(i);
     writeStockMacroAt(target.n,{[i]:value});
   }
   render();return;
 }
 if(kind==="gridType"){
   const active=gridMacroSelection(),choice=target.options[v];
   if(!stockGridFxControls()||typeof active!=="number"||gridFamilies[active].activePad!==target.pad)return;
   if(gridAudition.current&&gridAudition.current.pad!==target.pad)gridAudition.finish(false);
   if(gridEditMode&&gridPackWritable&&active!==choice&&gridAudition.commitHeld(active,target.pad,choice)){
     gridDraftSlots=gridDraftSlots.slice();gridDraftSlots[target.pad-17]=GRID_TYPE_CODES[choice];
     gridTypeRedirect.set(target.pad,gridFamilies[choice]);
     gridMacroPage=choice;saveGridPackDraft();render();return;
   }
   if(!gridAudition.choose(active,target.pad,choice)){msg("That effect type is already held or latched.");render();return;}
   gridMacroPage=choice;
   if(gridEditMode)msg(gridPackWritable?"Type audition only · unlatch, then hold the pad to keep a type.":"Type audition only · enable simulator Pack Save to edit type.");
   render();return;
 }
 if(kind==="gridRate"||kind==="gridParameter"){
   // A held/latched effect can change while a dial is being dragged.
   // Never redirect its stale gesture to another effect or a mixer lane.
   if(!stockGridFxControls()||gridFamilies[gridMacroSelection()]!==target.family||target.family.activePad!==target.pad)return;
   const remember=gridEditMode&&!(gridAudition.current?.target===gridMacroSelection()&&gridAudition.current.pad===target.pad);
   if(kind==="gridParameter"){if(target.family.editParameter(target.pad,target.key,v,remember)&&remember)saveGridPackDraft();render();return;}
   const division=target.family.activeDivision,triplet=gridTripletDivisions.includes(division);
   const index=Math.max(0,(triplet?gridTripletDivisions:gridStraightDivisions).indexOf(division));
   const next=target.param==="Triplets"?(v?gridTripletDivisions:gridStraightDivisions)[index]:(triplet?gridTripletDivisions:gridStraightDivisions)[v];
   if(target.family.editDivision(target.pad,next,remember)&&remember)saveGridPackDraft();render();return;
 }
 if(kind==="monitorLevel"){
   if(view==="SampleRec"){sampleRecMonitorDb=v;setSampleRecMonitorGain();render();}
   return;
 }
 if(kind==="sampleRecTrim"){changeSampleRecTrim(i,target.clip,v);return;}
 if(kind==="sliceTrim"){changeSliceTrim(i,target,v);return;}
 if(kind==="tempo"){
   if(v!==bpm()){$("tempo").value=v;$("tempo").onchange();}
   return;
 }
 if(kind==="swing"){
   if(stockSwing!==v){stockSwing=v;dirty();render();}
   return;
 }
 if(kind==="clickLevel"){
   if(v!==stockClickLevel){
     stockClickLevel=v;
     if(!v)stockMetronome.stop();
     try{localStorage.setItem(clickLevelKey,String(v));}catch{/* Keep the session value. */}
     render();
   }
   return;
 }
 if(kind==="motion"){changeMotionDial(i,v);return;}
 if(kind==="padMacro"){changePad(i,v);return;}
 if(kind==="loopStart"||kind==="loopEnd"||kind==="loopPosition"){adjustPadMarker(kind,v*markerUnit());return;}
 if(kind==="stockTune"){
   const next=stockTuneByte(v);
   if(tracks[lane].macro[0]!==next||tracks[lane].sampleBeatMatch){
     delete tracks[lane].sampleBeatMatch;
     tracks[lane].macro[0]=next;if(stockAutomationState)delete stockAutomationState[lane][0];dirty();
   }
 }else if(kind==="macro"){tracks[lane].macro[i]=v;if(stockAutomationState)delete stockAutomationState[lane][i];dirty();}
 else{
   if(stockMixerRecordArmed&&stockMixerRecordKind(kind)){changeStockMixerLive(target,v);return;}
   laneMix[lane][kind]=v;
   if(kind==="delay"||kind==="reverb"){
     if(rig.stockSampleTuning()){
       const field=stockSendFields[kind],track=tracks[lane];
       if((track[field]??0)!==v){
         if(v===0)delete track[field];else track[field]=v;
         dirty();
       }
     }
     if(stockMixPlayback)delete stockMixPlayback[lane][kind];
     rig.setRhythmSends(lane,{[kind]:v});
   }else{
     if(stockMixerPersistence()){
       const field=stockMixFields[kind],track=tracks[lane],fallback=stockMixDefaults[kind];
       if((track[field]??fallback)!==v){
         if(v===fallback)delete track[field];else track[field]=v;
         dirty();
       }
     }
     if(stockMixPlayback)delete stockMixPlayback[lane][kind];
     rig.setRhythmMix(lane,{[kind]:kind==="pan"?v/100:v});
   }
 }
 render();
}
// Level Clear removes just its lane's automation. In Pan, anticlockwise
// deletes the pattern points, clockwise centers the base without deleting.
const stockMixerClearFeedback=new Map();
const stockGridClearAvailable=()=>stockGridMixerPage()&&!editingFill&&sections?.live!=="Fill"&&!cardBusy&&!cuePads?.active()&&!packPicker?.active();
const stockSendClearAvailable=()=>view==="TrackFX"&&stockMixerPersistence()&&!editingFill&&sections?.live!=="Fill"&&!cardBusy&&!cuePads?.active()&&!packPicker?.active();
const stockClearMixer=target=>clearHeld&&(stockMixerArrows()&&
  (mixerMacroPage==="pan"&&target.kind==="pan"||stockMixerPersistence()&&!editingFill&&mixerMacroPage==="volume"&&target.kind==="volume")||
  stockSendClearAvailable()&&target.kind===sendFamily||stockGridClearAvailable()&&target.kind===gridMacroSelection());
function clearMixerTurn(i,target,direction){
 if(!direction)return;
 if(stockMixerRecordArmed){msg("Disarm "+(stockMixerRecordMode??"Mixer")+" automation before Clear");return;}
 if(stockMixerClearFeedback.has(i))return;
 const {lane,kind}=target,send=kind==="delay"||kind==="reverb",name=({pan:"Pan",volume:"Level",delay:"Delay",reverb:"Reverb"})[kind];
 if(kind==="pan"&&direction>0){
   if(dialValue(i,target)!==0||laneMix[lane].pan!==0){
     stockMixerClearFeedback.set(i,"center");
     changeDial(i,target,0);msg("Track "+(lane+1)+" pan centered");
   }
   return;
 }
 if(!stockMixerPersistence()||editingFill){msg("Mixer automation deletion is only available for stock patterns");return;}
 let changed=false;
 for(let column=0;column<stride;column++){
   const n=lane*stride+column,old=steps[n],next=clearStockMixerPoint(old,kind);
   if(next!==old){steps[n]=next;changed=true;}
 }
 const playing=Object.hasOwn(stockMixPlayback?.[lane]??{},kind);
 if(changed||playing){
   stockMixerClearFeedback.set(i,"automation");
   if(stockMixPlayback)delete stockMixPlayback[lane][kind];
   // Restores only this field and cancels its already-scheduled lookahead.
   if(send)rig.setRhythmSends(lane,{[kind]:laneMix[lane][kind]});
   else rig.setRhythmMix(lane,stockMixerAudioPoint({[kind]:laneMix[lane][kind]}));
   if(changed)dirty();
   msg("Track "+(lane+1)+" "+name+" automation cleared");
   render();
 }else msg("No "+name+" automation on Track "+(lane+1));
}
const stockMacroClearGestures=new Map();
function stockClearMacro(target){
 return clearHeld&&!cardBusy&&!stockMacroRecordArmed&&stockStepPageAvailable()&&stockSampleNoteAvailable()&&
   ["macro","stockTune"].includes(target.kind)&&target.lane===tr;
}
function clearMacroTurn(i,target,delta){
 if(!stockClearMacro(target)||!delta)return;
 let gesture=stockMacroClearGestures.get(i);
 if(!gesture){gesture=new StockMacroClearGesture(target.max-target.min);stockMacroClearGestures.set(i,gesture);}
 const result=gesture.turn(delta);
 if(result==="default"){
   changeDial(i,target,i===0?stockTuneStep(defaults[i]):defaults[i]);msg(macros[i]+" restored to default.");
 }else if(result==="automation"){
   const lane=target.lane;
   let changed=false;
   // All pages in the selected pattern, not just the visible/playback window.
   for(let column=0;column<stride;column++){
     const n=lane*stride+column,old=editorStep(n),next=clearStockMacroPoint(old,i);
     if(old!==next){writeEditorStep(n,next);changed=true;}
   }
   if(stockAutomationState)delete stockAutomationState[lane][i];
   if(changed)dirty();
   msg(macros[i]+" automation cleared for Track "+(lane+1));render();
 }
}
function cancelDials(){for(const dial of dials)dial.cancel();}
for(let i=0;i<8;i++){
 const label=el("label",$("macros"),"dial"),pointer=el("i",label),range=el("input",label);range.type="range";
 label.style.gridArea=(i%2===0?2:1)+"/"+(i+2);
 const title=el("span",label),read=el("span",label,"mix-dial-value");
 read.setAttribute("aria-hidden","true");
 let drag=null;
 const paint=()=>{
   const target=drag?.target??dialTarget(i),{kind,min,max}=target,v=dialValue(i,target);
   const loop=kind==="loopStart"||kind==="loopEnd"||kind==="loopPosition";
   const mix=kind!=="macro"&&kind!=="stockTune",send=kind==="delay"||kind==="reverb";
   const parameter=send?kind+" send":kind==="pan"?"pan":"level";
   const valueText=kind==="pan"?(v===0?"Center":(v<0?"Left ":"Right ")+Math.abs(v)):(send?Math.round(v*100/127):v)+"%";
   range.disabled=stockMixerRecordArmed&&stockMixerRecordAvailable()&&stockMixerRecordKind(kind)&&clock===null||kind==="unused"||kind==="gridUnused"||kind==="stockAutomationIdle"||kind==="gridType"&&max===0||loop&&(!bloom.editor.loop||max===0);
   range.min=min;range.max=max;range.value=v;
   range.setAttribute("aria-label",mix?"Track "+(i+1)+" "+parameter:macros[i]);
   if(mix)range.setAttribute("aria-valuetext",valueText);else range.removeAttribute("aria-valuetext");
   label.dataset.send=send?kind:"";
   title.textContent=(i+1)+" "+(send?kind.toUpperCase():mix?parameter.toUpperCase():macros[i]);
   read.hidden=!mix;read.textContent=kind==="pan"?(v===0?"CTR":(v<0?"L ":"R ")+Math.abs(v)):valueText;
   if(kind==="swing")label.dataset.tempoSwing="true";else delete label.dataset.tempoSwing;
   if(kind==="tempo"||kind==="swing"||kind==="clickLevel"||kind==="unused"){
     const name=kind==="tempo"?"Tempo":kind==="swing"?"Swing":kind==="clickLevel"?"Click level":view==="Setup"?"Unassigned in Setup":"Unassigned in Tempo/Swing";
     const result=kind==="tempo"?v+" BPM":kind==="unused"?"":v+"%";
     range.setAttribute("aria-label",name);
     range.setAttribute("aria-valuetext",result);
     title.textContent=(i+1)+" "+(kind==="unused"?"":name);
     read.hidden=kind==="unused";read.textContent=result;
   }
   if(kind==="stockAutomation"||kind==="stockAutomationLive"||kind==="stockAutomationIdle"){
     const live=kind==="stockAutomationLive",assigned=kind!=="stockAutomationIdle",name="Automate "+macros[i];
     range.setAttribute("aria-label",name);range.setAttribute("aria-valuetext",assigned?(i===0?v*20+" cents":String(v)):"Hold a programmed step");
     title.textContent=(i+1)+" "+macros[i];read.textContent=assigned?(i===0?v*20+"c":String(v)):"Hold step";
     const recorded=live?Object.hasOwn(stockMacroLivePoints(target.lane),i):assigned&&Object.hasOwn(editorStep(target.n).stockMacroAutomation??{},i);
     read.hidden=false;label.dataset.stockMacroRecord=recorded?"recorded":"armed";
   }else delete label.dataset.stockMacroRecord;
   if(stockMixerRecordAvailable()&&stockMixerRecordArmed&&stockMixerRecordKind(kind))
     label.dataset.stockMixerRecord=Object.hasOwn(liveStockMixerPoints(target.lane),kind)?"recorded":"armed";
   else delete label.dataset.stockMixerRecord;
   if(stockClearMixer(target)&&stockMixerClearFeedback.has(i))label.dataset.stockMixerClear=stockMixerClearFeedback.get(i);
   else delete label.dataset.stockMixerClear;
   const cleared=stockMacroClearGestures.get(i);
   if(stockClearMacro(target)&&cleared?.done)label.dataset.stockMacroClear=cleared.direction<0?"automation":"default";
   else delete label.dataset.stockMacroClear;
   if(kind==="gridType"){
     const selected=gridPreset(GRID_TYPE_CODES[target.options[v]])??target.preset;
     range.setAttribute("aria-label","Grid FX Type");range.setAttribute("aria-valuetext",selected.name);
     title.textContent=(i+1)+" Type";read.textContent=selected.name;read.hidden=false;
     label.dataset.gridFamily=selected.family;label.dataset.gridParam="active";
   }else if(kind==="gridRate"||kind==="gridParameter"||kind==="gridUnused"){
     const assigned=kind!=="gridUnused",name=assigned?target.preset.name+" "+target.param:"Unassigned · "+target.preset.name;
     const value=kind==="gridRate"?target.param==="Triplets"?(v?"On":"Off"):"1/"+(4*gridStraightDivisions[v]):kind==="gridParameter"?(target.options?.[v]??v+"%"+(target.key==="mix"?" Wet":"")):"";
     range.setAttribute("aria-label",name);range.setAttribute("aria-valuetext",value);
     title.textContent=(i+1)+" "+(assigned?target.param:"");read.textContent=value;read.hidden=!assigned;
     label.dataset.gridFamily=target.preset.family;label.dataset.gridParam=assigned?"active":"unused";
   }else{delete label.dataset.gridFamily;delete label.dataset.gridParam;}
   if(kind==="monitorLevel"){
     const value=v===-60?"Muted":(v>0?"+":"")+v+" dB";
     range.setAttribute("aria-label","Monitor level");range.setAttribute("aria-valuetext",value);
     title.textContent="8 Monitor";read.textContent=value;
   }
   if(kind==="sampleRecTrim"){
     const name=i===1?"Take Start":"Take Length",value=v+" ms";
     range.setAttribute("aria-label",name);range.setAttribute("aria-valuetext",value);
     title.textContent=(i+1)+" "+name;read.textContent=value;
   }
   if(kind==="sliceTrim"){
     const name=i===1?"Slice Start":"Slice Length",percent=(100*v/sliceUnits).toFixed(1)+"%";
     range.setAttribute("aria-label",name);range.setAttribute("aria-valuetext",percent);
     range.disabled=cardBusy;
     title.textContent=(i+1)+" "+name;read.textContent=percent;
   }
   if(kind==="stockTune"){
     const cents=v===0?"Center":(v>0?"+":"")+v*20+" cents";
     range.setAttribute("aria-valuetext",cents);
     read.hidden=false;read.textContent=cents;
   }
   if(kind==="padMacro"){
     range.setAttribute("aria-label","Rhythm "+program.macros[i]);range.setAttribute("aria-valuetext",controlValue(i,v,program!==stockProgram));
     title.textContent=(i+1)+" "+program.macros[i];read.textContent=controlValue(i,v,program!==stockProgram);
   }
   if(kind==="motion"){
     const value=i===0?laneLabel(motionNames[v]):i===6?"Root "+program.takes[v].root+" / RR "+(program.takes[v].rr+1):
       i===1||i===2?"Step "+(v+1):v+"%";
     range.setAttribute("aria-label","Motion "+motionDials[i]);range.setAttribute("aria-valuetext",value);
     title.textContent=(i+1)+" "+motionDials[i];read.textContent=value;
   }
   if(loop){
     const name={loopStart:"Loop start",loopEnd:"Loop end",loopPosition:"Move loop"}[kind],seconds=(v*.05).toFixed(2)+" s";
     range.setAttribute("aria-label",name);range.setAttribute("aria-valuetext",seconds);
     title.textContent=(i+1)+" "+name;read.textContent=seconds;
   }
   pointer.style.transform="rotate("+(-125+250*(v-min)/Math.max(1,max-min))+"deg)";
 };
 range.oninput=()=>{
   const target=drag?.target??dialTarget(i),value=Number(range.value);
   if(stockClearMixer(target)){
     clearMixerTurn(i,target,Math.sign(value-dialValue(i,target)));paint();return;
   }
   if(stockClearMacro(target)){clearMacroTurn(i,target,value-dialValue(i,target));paint();return;}
   changeDial(i,target,value);
 };
 range.onkeydown=e=>{
   const target=dialTarget(i,e.shiftKey);
   if(stockClearMixer(target)){
     const direction=["ArrowUp","ArrowRight","PageUp","End"].includes(e.key)?1:
       ["ArrowDown","ArrowLeft","PageDown","Home"].includes(e.key)?-1:0;
     if(direction){e.preventDefault();e.stopPropagation();clearMixerTurn(i,target,direction);}
     return;
   }
   if(stockClearMacro(target)){
     const span=target.max-target.min,delta={"ArrowUp":1,"ArrowRight":1,"ArrowDown":-1,"ArrowLeft":-1,
       "PageUp":Math.ceil(span/10),"PageDown":-Math.ceil(span/10),"Home":-span,"End":span}[e.key];
     if(delta){e.preventDefault();e.stopPropagation();clearMacroTurn(i,target,delta);paint();}
     return;
   }
   const trim=stockTrimDial(i,target);
   if(target.kind!=="stockTune"&&!trim)return;
   const direction=["ArrowUp","ArrowRight"].includes(e.key)?1:["ArrowDown","ArrowLeft"].includes(e.key)?-1:0;
   if(!direction)return;
   e.preventDefault();e.stopPropagation();
   const step=trim?(shiftHeld()||e.shiftKey?1:target.step??STOCK_TRIM_FINE_RATIO):target.step;
   changeDial(i,target,dialValue(i,target)+direction*step);
 };
 const cancel=e=>{
   if(!drag||(e&&e.pointerId!==drag.id))return;
   const {id}=drag;if(drag.clearMacro)stockMacroClearGestures.delete(i);drag=null;
   if(pointer.hasPointerCapture(id))pointer.releasePointerCapture(id);
   paint();
 };
 pointer.style.touchAction="none";
 pointer.onpointerdown=e=>{
   if(e.button!==0||drag)return;
   const target=dialTarget(i,e.shiftKey);
   if(target.kind==="unused"||target.kind==="gridUnused"||target.kind==="stockAutomationIdle")return;
   e.preventDefault();pointer.setPointerCapture(e.pointerId);
   const fine=stockTrimDial(i,target)&&(shiftHeld()||e.shiftKey);
   drag={id:e.pointerId,target,y:e.clientY,lastY:e.clientY,v:dialValue(i,target),fine,clearMixer:stockClearMixer(target),clearMacro:stockClearMacro(target)};paint();
 };
 pointer.onpointermove=e=>{
   if(drag?.id!==e.pointerId)return;
   const travel=drag.lastY-e.clientY,direction=Math.sign(travel);
   drag.lastY=e.clientY;
   if(stockClearMacro(drag.target))drag.clearMacro=true;
   if(drag.clearMacro){
     if(stockClearMacro(drag.target))clearMacroTurn(i,drag.target,travel);
     return;
   }
   if(stockClearMixer(drag.target))drag.clearMixer=true;
   if(drag.clearMixer){
     if(stockClearMixer(drag.target))clearMixerTurn(i,drag.target,direction);
     return; // Do not resume the original absolute drag after releasing Clear.
   }
   const dy=drag.y-e.clientY;
   const delta=drag.fine?Math.trunc(dy/STOCK_TRIM_FINE_RATIO):dy*(drag.target.step??1);
   const next=drag.v+delta;
   if(!drag.fine||clamp(next,drag.target.min,drag.target.max)!==dialValue(i,drag.target))
     changeDial(i,drag.target,next);
 };
 pointer.onpointerup=pointer.onpointercancel=pointer.onlostpointercapture=cancel;
 dials.push({paint,cancel});const button=el("button",$("bank"),"",String(i+1));
 button.type="button";trackKeys.push(button);
 cancelTrackKeys.push(bindHeldButton(button,{
   press:event=>pressTrack(i,event),
   release:cancelled=>releaseTrack(i,cancelled)
 }));
}

for(let i=0;i<32;i++){
 const p=el("button",$("grid"),"pad");pad.push(p);
 p.onclick=e=>{if(e.detail===0){if(view==="Setup"&&i===23)toggleStockPadBrightness();else cuePads?.consume(i);}};
 p.onpointerdown=e=>{
   if(e.button!==0)return;
   if(view==="StockSample"&&sampleFlipHold)e.preventDefault();
   p.setPointerCapture(e.pointerId);press(i,e.pointerId,e.pointerType==="mouse"?0:e.pressure);
 };
 p.onpointerup=e=>release(i,false,e.pointerId);
 p.onpointercancel=p.onlostpointercapture=e=>release(i,true,e.pointerId);
 p.oncontextmenu=e=>e.preventDefault();p.onkeydown=e=>{if(["Space","Enter"].includes(e.code)){e.preventDefault();if(!e.repeat)press(i,e.code);}};
 p.onkeyup=e=>{if(["Space","Enter"].includes(e.code)){e.preventDefault();release(i,false,e.code);}};p.onblur=()=>{if(sampleFlipHold?.i!==i||typeof sampleFlipHold.owner!=="number")release(i,true);};
}
// First stock Sample Rec page. The demo's original sounds are protected; the
// other eight slots hold audition-only clips for this browser tab.
const sampleRecGrid=el("div",$("grid").parentElement,"grid stock-sample-rec");
sampleRecGrid.hidden=true;
sampleRecGrid.setAttribute("role","group");
sampleRecGrid.setAttribute("aria-label","Sample Rec slots");
const sampleRecSlots=Array(16).fill(null),sampleRecPads=[];
function editableSampleRecClip(){
 return view==="SampleRec"&&!sampleRecTake&&!packPicker?.active()&&!cuePads?.active()?
   sampleRecSlots[sampleRecSlot]:null;
}
function sampleRecWindow(clip){return clip.trim??[0,clip.audio.length];}
function changeSampleRecTrim(i,clip,ms){
 if(clip!==editableSampleRecClip())return;
 const [start,end]=sampleRecWindow(clip),framesPerMs=clip.audio.sampleRate/1000;
 const frames=Math.round(ms*framesPerMs);
 const trim=i===1?[clamp(frames,0,Math.max(0,end-1)),end]:
   [start,clamp(start+frames,start+1,clip.audio.length)];
 if(trim[0]===start&&trim[1]===end)return;
 clip.trim=trim;
 sampleRecEpoch++;stopSampleRecPreview();render();
}
function paintSampleRecTrim(clip){
 sampleRecTrimRow.hidden=!clip;
 if(!clip)return;
 const [start,end]=sampleRecWindow(clip),{sampleRate,length}=clip.audio;
 const ms=n=>Math.round(n*1000/sampleRate);
 sampleRecTrimRow.setAttribute("aria-label","Take trim: "+ms(start)+" ms start, "+ms(end-start)+" ms length");
 for(const [i,pad] of sampleRecTrimPads.entries()){
   const low=i*length/8,high=(i+1)*length/8;
   const fraction=clamp((Math.min(end,high)-Math.max(start,low))/(high-low),0,1);
   pad.style.setProperty("--trim-fill",String(fraction));
 }
}
const sampleRecSource=$("sampleRecSource"),sampleRecDevice=$("sampleRecDevice");
function sampleRecExternal(){return sampleRecSource.value==="external";}
async function refreshSampleRecDevices(){
 try{
   const devices=await navigator.mediaDevices?.enumerateDevices?.();
   if(!devices||sampleRecGrid.hidden||(!sampleRecExternal()&&!sampleRecMonitor))return;
   const previous=sampleRecDevice.value;
   const inputs=devices.filter(device=>device.kind==="audioinput"&&device.deviceId&&device.deviceId!=="default");
   sampleRecDevice.replaceChildren(new Option("System default",""),...inputs.map((device,i)=>
     new Option(device.label||"Audio input "+(i+1),device.deviceId)));
   if(inputs.some(device=>device.deviceId===previous))sampleRecDevice.value=previous;
 }catch{ /* The system default remains available when listing devices is blocked. */ }
}
sampleRecSource.onchange=()=>{
 // Source selection is independent of explicitly enabled monitoring.
 cancelSampleRec(true);render();
 if(sampleRecExternal())refreshSampleRecDevices();
};
navigator.mediaDevices?.addEventListener("devicechange",()=>{
 if(!sampleRecGrid.hidden&&(sampleRecExternal()||sampleRecMonitor))refreshSampleRecDevices();
});
// One input permission and stream can serve the raw recording and the
// explicitly enabled monitor. Each consumer owns only its own audio nodes.
let sampleRecInputSession=null,sampleRecMonitor=null,sampleRecMonitorDb=0;
function disposeSampleRecStream(session){
 for(const track of session.stream?.getTracks()??[]){
   if(session.onEnded)track.removeEventListener("ended",session.onEnded);
   track.stop();
 }
 session.stream=null;
}
function acquireSampleRecInput(owner,deviceId){
 if(!navigator.mediaDevices?.getUserMedia)throw Error("External input needs HTTPS or localhost in a supported browser");
 let session=sampleRecInputSession;
 if(session&&session.deviceId!==deviceId)throw Error("Turn off input monitoring before changing devices");
 if(!session){
   session=sampleRecInputSession={deviceId,owners:new Set(),stream:null,onEnded:null,ready:null};
   let request;
   try{request=navigator.mediaDevices.getUserMedia({video:false,audio:{
     echoCancellation:false,autoGainControl:false,noiseSuppression:false,
     ...(deviceId?{deviceId:{exact:deviceId}}:{}),
   }});}catch(error){sampleRecInputSession=null;throw error;}
   session.ready=Promise.resolve(request).then(stream=>{
     session.stream=stream;
     if(session!==sampleRecInputSession||!session.owners.size){
       disposeSampleRecStream(session);return null;
     }
     const tracks=stream.getAudioTracks();
     if(!tracks.some(track=>track.readyState==="live"))throw Error("Audio input disconnected");
     session.onEnded=()=>{
       if(session!==sampleRecInputSession)return;
       cancelSampleRec();render();msg("Audio input disconnected · slot unchanged");
     };
     for(const track of tracks)track.addEventListener("ended",session.onEnded,{once:true});
     refreshSampleRecDevices();
     return stream;
   });
 }
 session.owners.add(owner);owner.inputSession=session;
 return session.ready;
}
function releaseSampleRecInput(owner){
 if(!owner)return;
 owner.input?.disconnect();owner.input=null;
 owner.gain?.disconnect();owner.gain=null;
 const session=owner.inputSession;owner.inputSession=null;
 if(!session)return;
 session.owners.delete(owner);
 if(session.owners.size)return;
 if(sampleRecInputSession===session)sampleRecInputSession=null;
 disposeSampleRecStream(session);
}
function stopSampleRecMonitor(){
 const monitor=sampleRecMonitor;sampleRecMonitor=null;releaseSampleRecInput(monitor);
}
function setSampleRecMonitorGain(){
 const gain=sampleRecMonitor?.gain?.gain;if(!gain)return;
 gain.setTargetAtTime(sampleRecMonitorDb===-60?0:10**(sampleRecMonitorDb/20),rig.ctx.currentTime,.004);
}
async function toggleSampleRecMonitor(){
 if(sampleRecGrid.hidden)return;
 if(sampleRecMonitor){stopSampleRecMonitor();render();return;}
 const monitor=sampleRecMonitor={pending:true};
 render();
 try{
   const [stream]=await Promise.all([acquireSampleRecInput(monitor,sampleRecDevice.value),enable()]);
   if(sampleRecMonitor!==monitor||!stream)return;
   monitor.input=rig.ctx.createMediaStreamSource(stream);
   monitor.gain=rig.ctx.createGain();
   monitor.gain.gain.value=sampleRecMonitorDb===-60?0:10**(sampleRecMonitorDb/20);
   // Monitor is a separate stereo branch before the master filter and Grid FX.
   // Resample hears it through rig.output; the raw capture does not.
   monitor.input.connect(monitor.gain);monitor.gain.connect(rig.input);
   monitor.pending=false;render();
 }catch(error){
   if(sampleRecMonitor!==monitor)return;
   stopSampleRecMonitor();render();msg(externalSampleError(error));
 }
}
function externalSampleError(error){
 if(error.name==="NotAllowedError"||error.name==="SecurityError")return "Microphone permission denied · slot unchanged";
 if(error.name==="NotFoundError"||error.name==="OverconstrainedError")return "Audio input not found · try System default";
 if(error.name==="NotReadableError")return "Audio input unavailable · check the device or close other audio apps";
 return "Could not record external input · "+error.message;
}
let sampleRecSlot=8,sampleRecTake=null,sampleRecPreview=null,sampleRecEpoch=0,exportingResample=false;
let sampleRecThresholdEnabled=false;
let sampleRecPadEnabled=false;
let sampleRecGateEnabled=false,sampleRecLoopEnabled=false,sampleRecReverseEnabled=false,sampleRecLoopOwner=null;
function stopSampleRecPreview(){
 sampleRecLoopOwner=null;
 if(sampleRecPreview){sampleRecPreview.stop();sampleRecPreview=null;}
}
function releaseSampleRecLoop(owner){
 if(!owner||sampleRecLoopOwner!==owner)return;
 sampleRecEpoch++;stopSampleRecPreview();
}
window.addEventListener("blur",()=>releaseSampleRecLoop(sampleRecLoopOwner));
// Do not keep an audible input monitor running in a background tab. Raw
// recording, if separately armed, retains its own stream ownership.
document.addEventListener("visibilitychange",()=>{
 if(document.hidden&&sampleRecMonitor){stopSampleRecMonitor();render();}
});
function cancelSampleRec(keepMonitor=false){
 sampleRecEpoch++;
 stopSampleRecPreview();
 const take=sampleRecTake;sampleRecTake=null;
 take?.capture?.cancel();releaseSampleRecInput(take);
 if(!keepMonitor)stopSampleRecMonitor();
}
const sampleRecInputMeter=$("sampleRecInputMeter"),sampleRecInputLevel=$("sampleRecInputLevel");
const sampleRecInputDb=$("sampleRecInputDb"),sampleRecInputClip=$("sampleRecInputClip");
function resetSampleRecMeter(){
 sampleRecInputLevel.value=-60;
 sampleRecInputDb.textContent="−∞ dBFS";
 sampleRecInputClip.textContent="";
}
function updateSampleRecMeter(take,peak){
 if(sampleRecTake!==take||sampleRecInputMeter.hidden||!Number.isFinite(peak))return;
 const db=Math.min(0,20*Math.log10(peak));
 sampleRecInputLevel.value=Math.max(-60,db);
 sampleRecInputDb.textContent=db<-60?"< −60 dBFS":Math.round(db)+" dBFS";
 // Latch a near-full-scale warning until this take ends, even for one transient.
 if(peak>=.999&&!sampleRecInputClip.textContent)sampleRecInputClip.textContent="Clipping · lower input gain";
}
let sampleRecProgressState="";
let sampleRecFixed=false,sampleRecLength=16;
const sampleRecLimit=()=>sampleRecFixed?fixedResampleSeconds(sampleRecLength,bpm()):resampleSeconds;
const showSampleRecSeconds=seconds=>String(Number(seconds.toFixed(2)));
function paintSampleRecProgress(count){
 const limit=sampleRecTake?.limit??resampleSeconds,state=count+"/"+limit;
 if(state===sampleRecProgressState)return;
 sampleRecProgressState=state;
 sampleRecProgress.setAttribute("aria-valuenow",String(count));
 sampleRecProgress.setAttribute("aria-valuetext",
   showSampleRecSeconds(count*limit/16)+" of "+showSampleRecSeconds(limit)+" seconds recorded");
 sampleRecProgressPads.forEach((pad,i)=>pad.toggleAttribute("data-filled",i<count));
}
function paintSampleRec(covered){
 sampleRecGrid.hidden=view!=="SampleRec"||Boolean(covered);
 const download=$("downloadResample"),external=sampleRecExternal();
 $("sampleRecControls").hidden=sampleRecGrid.hidden;
 $("sampleRecDeviceLabel").hidden=!external&&!sampleRecMonitor;
 const metering=!sampleRecGrid.hidden&&external&&!!sampleRecTake?.capture&&!sampleRecTake.finishing;
 if(!metering&&!sampleRecInputMeter.hidden)resetSampleRecMeter();
 sampleRecInputMeter.hidden=!metering;
 sampleRecProgress.hidden=sampleRecGrid.hidden||!sampleRecTake?.capture||sampleRecTake.armed||sampleRecTake.finishing;
 if(sampleRecProgress.hidden||sampleRecProgressState==="")paintSampleRecProgress(0);
 paintSampleRecTrim(sampleRecGrid.hidden?null:editableSampleRecClip());
 sampleRecSource.disabled=!!sampleRecTake;
 sampleRecDevice.disabled=!!sampleRecTake||!!sampleRecMonitor;
 download.hidden=sampleRecGrid.hidden;
 download.disabled=sampleRecGrid.hidden||exportingResample||!!sampleRecTake||!sampleRecSlots[sampleRecSlot];
 download.title=sampleRecSlots[sampleRecSlot]?"Save the selected take as a mono WAV in its original direction":"Record and select a take first";
 for(const [id,enabled] of [["sampleRecGate",sampleRecGateEnabled],["sampleRecLoop",sampleRecLoopEnabled],["sampleRecReverse",sampleRecReverseEnabled]]){
   $(id).disabled=!!sampleRecTake;
   $(id).setAttribute("aria-pressed",String(enabled));
 }
 if(sampleRecGrid.hidden){
   if(sampleRecTake||sampleRecPreview||sampleRecLoopOwner||sampleRecMonitor)cancelSampleRec();
   return;
 }
 const take=sampleRecTake,record=$("recordOrgan");
 const empty=sampleRecSlot>=names.length&&!sampleRecSlots[sampleRecSlot];
 const limit=sampleRecLimit();
 sampleRecFixedPanel.hidden=!empty||!!take;
 sampleRecInputPads.hidden=false;
 sampleRecThresholdPad.hidden=sampleRecAttenuator.hidden=!external||!empty||!!take;
 sampleRecSourcePad.hidden=!!take;
 sampleRecSourcePad.setAttribute("aria-pressed",String(!external));
 sampleRecMonitorPad.setAttribute("aria-pressed",String(!!sampleRecMonitor));
 sampleRecMonitorPad.dataset.monitorState=sampleRecMonitor?(sampleRecMonitor.pending?"permission":"active"):"off";
 sampleRecThresholdPad.setAttribute("aria-pressed",String(sampleRecThresholdEnabled));
 sampleRecAttenuator.setAttribute("aria-pressed",String(sampleRecPadEnabled));
 sampleRecFixedToggle.setAttribute("aria-pressed",String(sampleRecFixed));
 for(const [index,button] of sampleRecLengthPads.entries()){
   const length=fixedResampleSteps[index],seconds=fixedResampleSeconds(length,bpm());
   button.hidden=!sampleRecFixed;
   button.disabled=seconds===null;
   button.setAttribute("aria-pressed",String(sampleRecLength===length));
   button.title=seconds===null?"Exceeds the demo’s eight-second limit at this tempo":showSampleRecSeconds(seconds)+" seconds";
 }
 sampleRecPads.forEach((button,i)=>{
   const clip=sampleRecSlots[i];
   const label=names[i]??(clip?(clip.external?"External take ":"Resample ")+(i+1):"Empty");
   button.dataset.slotState=names[i]||sampleRecSlots[i]?"occupied":"empty";
   button.setAttribute("aria-label","Slot "+(i+1)+": "+label);
   button.title=i<names.length?"Bundled factory sound · protected":clip?"Browser recording · hold Clear and press this pad to remove it":"Empty browser slot";
   button.setAttribute("aria-pressed",String(sampleRecSlot===i));
   button.disabled=!!take;
 });
 record.disabled=take?(take.pending&&!take.external)||take.finishing:!empty||limit===null;
 record.setAttribute("aria-pressed",String(!!take));
 record.setAttribute("aria-label",external?(take?.pending?"Cancel external recording":
    take?.armed?"Cancel waiting for input":take?"Stop external recording":"Record external input"):(take?"Stop resampling":"Start resampling"));
 const detail=take?.pending?(external?"Allow access to the audio input · press Record to cancel":"Preparing…"):
   take?.armed?"Armed · waiting for input above −54 dBFS · press Record to cancel":
   take?.finishing?"Finishing…":take?"Recording"+(take.attenuate?" · input pad −12 dB":"")+" · press Record to stop":
   !empty?((sampleRecLoopEnabled||sampleRecGateEnabled)&&sampleRecSlots[sampleRecSlot]?
     (sampleRecLoopEnabled?"Hold this pad to audition the loop":"Hold this pad to audition until release"):
     "Audition · select an empty slot to record"):
   limit===null?"Fixed take exceeds eight seconds · choose fewer steps":
   sampleRecFixed?"Fixed · "+sampleRecLength+" steps · "+showSampleRecSeconds(limit)+" seconds":
   "Empty slot · up to "+resampleSeconds+" seconds";
 $("viewInfo").textContent="Sample Rec · "+(external?"External input":"Resample")+" · Slot "+(sampleRecSlot+1)+" · "+detail+
   (sampleRecMonitor?(sampleRecMonitor.pending?" · Monitor waiting for permission":" · Input monitor on"):"");
}
// Clear in this browser view only frees a transient capture. Bundled
// sounds, any ongoing capture/export, and the actual Rhythm are untouched.
function clearSampleRecSlot(i){
 if(!clearHeld||sampleRecGrid.hidden||sampleRecTake||exportingResample)return;
 if(i<names.length){msg("Factory sample protected · only browser takes can be cleared");return;}
 if(!sampleRecSlots[i])return;
 if(sampleRecSlot===i){sampleRecEpoch++;stopSampleRecPreview();}
 sampleRecSlots[i]=null;
 render();msg("Slot "+(i+1)+" cleared · ready to record");
}
async function selectSampleRecSlot(i,owner=null){
 if(sampleRecGrid.hidden||sampleRecTake)return;
 const token=++sampleRecEpoch;
 stopSampleRecPreview();sampleRecLoopOwner=owner;sampleRecSlot=i;render();
 if(i>=names.length&&!sampleRecSlots[i])return;
 try{
   await enable();
   if(token!==sampleRecEpoch||sampleRecGrid.hidden)return;
   const source=rig.ctx.createBufferSource();
   const clip=sampleRecSlots[i];
   const original=clip?.audio??rig.drums[i],rate=original.sampleRate;
   source.buffer=sampleRecReverseEnabled?rig.reverseDrum(original):original;
   source.loop=!!owner&&sampleRecLoopEnabled;
   const [start,end]=clip?sampleRecWindow(clip):[0,original.length];
   // Reverse the same source interval, not a different window of the full take.
   const from=sampleRecReverseEnabled?original.length-end:start,to=sampleRecReverseEnabled?original.length-start:end;
   if(source.loop){source.loopStart=from/rate;source.loopEnd=to/rate;}
   const gain=rig.ctx.createGain();
   gain.gain.value=sampleRecSlots[i]?1:.55;
   source.connect(gain);gain.connect(rig.ctx.destination);
   source.onended=()=>{
     source.disconnect();gain.disconnect();
     if(sampleRecPreview===source)sampleRecPreview=null;
   };
   sampleRecPreview=source;
   if(source.loop)source.start(0,from/rate);
   else source.start(0,from/rate,(to-from)/rate);
 }catch(error){if(token===sampleRecEpoch)msg("Could not audition sample · "+error.message);}
}
function sampleRecAuditionMode(change){
 if(sampleRecGrid.hidden||sampleRecTake)return;
 change();sampleRecEpoch++;stopSampleRecPreview();render();
}
$("sampleRecGate").onclick=()=>sampleRecAuditionMode(()=>{
 sampleRecGateEnabled=!sampleRecGateEnabled;if(sampleRecGateEnabled)sampleRecLoopEnabled=false;
});
$("sampleRecLoop").onclick=()=>sampleRecAuditionMode(()=>{
 sampleRecLoopEnabled=!sampleRecLoopEnabled;if(sampleRecLoopEnabled)sampleRecGateEnabled=false;
});
$("sampleRecReverse").onclick=()=>sampleRecAuditionMode(()=>{sampleRecReverseEnabled=!sampleRecReverseEnabled;});
$("downloadResample").onclick=async ()=>{
 const slot=sampleRecSlot,clip=sampleRecSlots[slot];
 if(sampleRecGrid.hidden||!clip||sampleRecTake||exportingResample)return;
 exportingResample=true;render();
 try{
   const wav=await rhythmResampleWav(clip.audio,...sampleRecWindow(clip));
   const url=URL.createObjectURL(new Blob([wav],{type:"audio/wav"}));
   const link=document.createElement("a");
   link.href=url;link.download="CircuitBuddy-"+(clip.external?"External-":"Resample-")+String(slot+1).padStart(2,"0")+".wav";
   document.body.append(link);
   try{link.click();}finally{link.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);}
   msg("WAV download started · slot "+(slot+1));
 }catch(error){msg("Could not export WAV · "+error.message);}
 finally{exportingResample=false;render();}
};
async function toggleSampleRec(){
 if(sampleRecGrid.hidden)return;
 if(sampleRecTake){
   if(sampleRecTake.external&&(sampleRecTake.pending||sampleRecTake.armed)){cancelSampleRec(true);render();return;}
   if(!sampleRecTake.capture||sampleRecTake.finishing)return;
   sampleRecTake.finishing=true;
   sampleRecTake.capture.stop();render();return;
 }
 const slot=sampleRecSlot,limit=sampleRecLimit();
 if(slot<names.length||sampleRecSlots[slot]||limit===null)return;
 cancelSampleRec(true);
 const external=sampleRecExternal(),deviceId=sampleRecDevice.value;
 const take=sampleRecTake={pending:true,external,limit,armed:external&&sampleRecThresholdEnabled,attenuate:external&&sampleRecPadEnabled};
 render();
 try{
   const inputReady=external?acquireSampleRecInput(take,deviceId):null;
   const [stream]=await Promise.all([inputReady,enable()]);
   if(sampleRecTake!==take)return;
   await prepareRhythmResample(rig.ctx);
   if(sampleRecTake!==take)return;
   if(external)take.input=rig.ctx.createMediaStreamSource(stream);
   // Capture the raw external stream, or the processed master mix including
   // the explicitly enabled monitor. The capture worklet itself is silent.
   take.capture=startRhythmResample(rig.ctx,take.input??rig.output,(clip,message)=>{
     releaseSampleRecInput(take);
     if(sampleRecTake!==take)return;
     sampleRecTake=null;
     if(clip){
       if(take.attenuate)attenuateSampleRecInput(clip);
       sampleRecSlots[slot]={audio:clip,external};
     }
     render();msg(clip?(external?"External take":"Resample")+" captured in slot "+(slot+1)+" · This tab only":
       external&&message.startsWith("Resample")?"External recording interrupted · slot unchanged":message);
   },external?peak=>updateSampleRecMeter(take,peak):undefined,(frames,maxFrames)=>{
     if(sampleRecTake!==take||sampleRecProgress.hidden||!Number.isFinite(frames))return;
     paintSampleRecProgress(Math.max(0,Math.min(16,Math.floor(16*frames/maxFrames))));
   },limit,{threshold:take.armed,onStarted:()=>{
     if(sampleRecTake!==take)return;
     take.armed=false;render();
   }});
   take.pending=false;render();
 }catch(error){
   if(sampleRecTake!==take)return;
   cancelSampleRec();render();msg(external?externalSampleError(error):"Could not resample · "+error.message);
 }
}
for(let i=0;i<sampleRecSlots.length;i++){
 const button=el("button",sampleRecGrid,"pad",String(i+1));
 button.type="button";sampleRecPads.push(button);
 const canHold=()=>(sampleRecLoopEnabled||sampleRecGateEnabled)&&!sampleRecGrid.hidden&&!sampleRecTake&&!!sampleRecSlots[i];
 let pointer=null,key=null,owner=null,heldPointerClick=false;
 const begin=()=>{owner={};void selectSampleRecSlot(i,owner);};
 const end=()=>{releaseSampleRecLoop(owner);owner=null;};
 button.addEventListener("pointerdown",event=>{
   if(event.button!==0||pointer!==null||key!==null)return;
   heldPointerClick=false;
   if(clearHeld){
     heldPointerClick=true;event.preventDefault();clearSampleRecSlot(i);return;
   }
   if(!canHold())return;
   heldPointerClick=true;
   event.preventDefault();button.setPointerCapture(event.pointerId);pointer=event.pointerId;begin();
 });
 for(const eventName of ["pointerup","pointercancel","lostpointercapture"])button.addEventListener(eventName,event=>{
   if(pointer!==event.pointerId)return;
   pointer=null;end();
 });
 button.addEventListener("keydown",event=>{
   if(!["Enter","Space"].includes(event.code))return;
   if(clearHeld){event.preventDefault();if(!event.repeat)clearSampleRecSlot(i);return;}
   if(!canHold())return;
   event.preventDefault();
   if(!event.repeat&&key===null&&pointer===null){key=event.code;begin();}
 });
 button.addEventListener("keyup",event=>{
   if(event.code!==key)return;
   event.preventDefault();key=null;end();
 });
 button.addEventListener("blur",()=>{if(key!==null){key=null;end();}});
 button.onclick=event=>{
   // The click following a held-pad release is part of that same gesture,
   // even if another finger changed the audition mode while it was held.
   if(event.detail>0&&heldPointerClick){heldPointerClick=false;return;}
   if(clearHeld){clearSampleRecSlot(i);return;}
   if(!canHold())void selectSampleRecSlot(i);
 };
}
const sampleRecLower=el("div",sampleRecGrid,"sample-rec-lower");
const sampleRecProgress=el("div",sampleRecLower,"grid sample-rec-progress");
sampleRecProgress.hidden=true;
sampleRecProgress.setAttribute("role","progressbar");
sampleRecProgress.setAttribute("aria-label","Sample recording progress");
sampleRecProgress.setAttribute("aria-valuemin","0");
sampleRecProgress.setAttribute("aria-valuemax","16");
const sampleRecProgressPads=Array.from({length:16},()=>{
 const pad=el("span",sampleRecProgress,"pad");pad.setAttribute("aria-hidden","true");return pad;
});
const sampleRecTrimRow=el("div",sampleRecLower,"grid sample-rec-trim");
sampleRecTrimRow.hidden=true;
sampleRecTrimRow.setAttribute("role","img");
const sampleRecTrimPads=Array.from({length:8},()=>{
 const pad=el("span",sampleRecTrimRow,"pad");pad.setAttribute("aria-hidden","true");return pad;
});
const sampleRecInputPads=el("div",sampleRecLower,"grid sample-rec-input-pads");
sampleRecInputPads.hidden=true;
const sampleRecThresholdPad=el("button",sampleRecInputPads,"pad","Thr");
sampleRecThresholdPad.type="button";sampleRecThresholdPad.dataset.sampleRecThreshold="";
sampleRecThresholdPad.setAttribute("aria-label","Recording threshold");
sampleRecThresholdPad.title="Start when external input reaches −54 dBFS";
sampleRecThresholdPad.onclick=()=>{
 if(sampleRecGrid.hidden||sampleRecInputPads.hidden||sampleRecThresholdPad.hidden)return;
 sampleRecThresholdEnabled=!sampleRecThresholdEnabled;render();
};
const sampleRecAttenuator=el("button",sampleRecInputPads,"pad","−12");
sampleRecAttenuator.type="button";sampleRecAttenuator.dataset.sampleRecPad="";
sampleRecAttenuator.setAttribute("aria-label","Input pad −12 dB");
sampleRecAttenuator.title="Reduce the recorded take by 12 dB; input clipping is unchanged";
sampleRecAttenuator.onclick=()=>{
 if(sampleRecGrid.hidden||sampleRecInputPads.hidden||sampleRecAttenuator.hidden)return;
 sampleRecPadEnabled=!sampleRecPadEnabled;render();
};
const sampleRecSourcePad=el("button",sampleRecInputPads,"pad","RSP");
sampleRecSourcePad.type="button";sampleRecSourcePad.dataset.sampleRecSource="";
sampleRecSourcePad.setAttribute("aria-label","Pad 31 · Resample source");
sampleRecSourcePad.title="Internal Resample (on) or external input (off); no microphone request until Record";
sampleRecSourcePad.onclick=()=>{
 if(sampleRecGrid.hidden||sampleRecTake)return;
 sampleRecSource.value=sampleRecExternal()?"resample":"external";sampleRecSource.onchange();
};
const sampleRecMonitorPad=el("button",sampleRecInputPads,"pad","Mn");
sampleRecMonitorPad.type="button";sampleRecMonitorPad.dataset.sampleRecMonitor="";
sampleRecMonitorPad.setAttribute("aria-label","Pad 32 · Input monitor");
sampleRecMonitorPad.title="Explicitly monitor external audio through the master mix; headphones recommended";
sampleRecMonitorPad.onclick=toggleSampleRecMonitor;
const sampleRecFixedPanel=el("div",sampleRecLower,"grid sample-rec-fixed");
sampleRecFixedPanel.hidden=true;
sampleRecFixedPanel.setAttribute("role","group");
sampleRecFixedPanel.setAttribute("aria-label","Sample recording length");
const sampleRecFixedToggle=el("button",sampleRecFixedPanel,"pad","Fix");
sampleRecFixedToggle.type="button";
sampleRecFixedToggle.setAttribute("aria-label","Fixed recording length");
sampleRecFixedToggle.onclick=()=>{if(!sampleRecFixedPanel.hidden){sampleRecFixed=!sampleRecFixed;render();}};
const sampleRecLengthPads=fixedResampleSteps.map(steps=>{
 const pad=el("button",sampleRecFixedPanel,"pad",String(steps));pad.type="button";
 pad.setAttribute("aria-label",steps+" steps");
 pad.onclick=()=>{
   if(sampleRecFixed&&!sampleRecFixedPanel.hidden&&fixedResampleSeconds(steps,bpm())!==null){
     sampleRecLength=steps;render();
   }
 };
 return pad;
});
const liveDrumGrid=document.createElement("div");
liveDrumGrid.className="grid stock-drum-pads";
$("grid").after(liveDrumGrid);
liveDrumGrid.hidden=true;
liveDrumGrid.setAttribute("role","group");liveDrumGrid.setAttribute("aria-label","Live Drum Pads");
const liveRepeat=new RhythmNoteRepeat({now:()=>rig.ctx?.currentTime??0,bpm:()=>bpm()});
const liveDrumPads=[],liveRatePads=[],heldLiveDrums=new Map();
let liveLatchPad,liveDrumEpoch=0,leftHandedDrums=false,stockDrumRecordArmed=false;
const drumPadStepClock=new DrumPadStepClock();
let stockRecordQuantised=true;
const pendingDrumRecord=new Map();
function commitDrumPadTap(lane,column,slot,velocity,sample,pitch){
 const {start,end}=stockRange(lane);
 if(column<start||column>end)return;
 const n=lane*stride+column,hit=steps[n];
 const next=pitch!==undefined?writeKeyboardRecordTap(hit,velocity,slot,pitch):
   sample===undefined?writeDrumRecordTap(hit,velocity,slot):writeSampleFlipRecordTap(hit,velocity,slot,sample);
 if(next!==hit){writeEditorStep(n,next);dirty();}
}
function settleDrumPadTap(lane,column,at){
 const pending=pendingDrumRecord.get(lane);
 if(!pending||at<=pending.awaitAfter)return;
 pendingDrumRecord.delete(lane);
 if(tracks[lane]===pending.track)
   commitDrumPadTap(lane,column,0,pending.velocity,pending.sample,pending.pitch);
}
function finishPendingDrumTaps(){
 for(const [lane,pending] of pendingDrumRecord)
   if(tracks[lane]===pending.track)commitDrumPadTap(lane,pending.column,0,pending.velocity,pending.sample,pending.pitch);
 pendingDrumRecord.clear();
}
function sampleFlipRecordAvailable(){return view==="StockSample"&&stockFlipAvailable()&&!cardBusy&&!mixer.open&&!cuePads?.active()&&!packPicker?.active();}
function disarmSampleFlipRecord(){
 stockSampleFlipRecordArmed=false;
 for(const [lane,pending] of pendingDrumRecord){
   if(pending.sample===undefined)continue;
   pendingDrumRecord.delete(lane);
   if(tracks[lane]===pending.track)commitDrumPadTap(lane,pending.column,0,pending.velocity,pending.sample,pending.pitch);
 }
}
function paintSampleFlipRecord(){
 const record=$("recordOrgan"),shift=shiftHeld();
 record.disabled=!sampleFlipRecordAvailable();
 record.setAttribute("aria-pressed",String(shift?stockRecordQuantised:stockSampleFlipRecordArmed));
 record.setAttribute("aria-label",shift?(stockRecordQuantised?"Disable":"Enable")+" Record Quantise":
   stockSampleFlipRecordArmed?"Disarm Sample Flip recording":"Arm Sample Flip recording");
 if(shift)record.dataset.recordQuantise=stockRecordQuantised?"on":"off";
}
function toggleSampleFlipRecord(shift=false){
 if(!sampleFlipRecordAvailable())return;
 if(shift){stockRecordQuantised=!stockRecordQuantised;render();msg(stockRecordQuantised?"Record Quantise on · nearest step":"Record Quantise off · micro timing");return;}
 if(stockSampleFlipRecordArmed)disarmSampleFlipRecord();else stockSampleFlipRecordArmed=true;
 render();
}
function paintDrumPadRecord(){
 const record=$("recordOrgan");
 record.disabled=!stockStepEditAvailable()||cardBusy;
 const shift=shiftHeld();
 record.setAttribute("aria-pressed",String(shift?stockRecordQuantised:stockDrumRecordArmed));
 const change=stockRecordQuantised?"Disable":"Enable";
 record.setAttribute("aria-label",shift?change+" Record Quantise":
   stockDrumRecordArmed?"Disarm Drum Pads recording":"Arm Drum Pads recording");
 if(shift)record.dataset.recordQuantise=stockRecordQuantised?"on":"off";
 else delete record.dataset.recordQuantise;
}
function toggleDrumPadRecord(shift=false){
 if(liveDrumGrid.hidden||!stockStepEditAvailable()||cardBusy)return;
 if(shift){
   stockRecordQuantised=!stockRecordQuantised;
   render();msg(stockRecordQuantised?"Record Quantise on · nearest step":"Record Quantise off · micro timing");
   return;
 }
 stockDrumRecordArmed=!stockDrumRecordArmed;
 render();
}
function recordDrumPadHit(lane,velocity){
 if(!stockDrumRecordArmed||clock===null||!stockStepEditAvailable()||cardBusy||
    liveRepeat.rate!==null||sections?.live==="Fill"||(rhythmFixture&&rhythmAssigned===lane+1)||!rig.ctx)return;
 recordStockTap(lane,velocity);
}
function recordStockTap(lane,velocity,sample,pitch){
 const ctx=rig.ctx,renderTime=ctx.currentTime,audible=ctx.getOutputTimestamp?.().contextTime;
 const heard=Number.isFinite(audible)&&audible>0&&audible<=renderTime?audible:renderTime;
 const position=drumRecordPosition(drumPadStepClock.lanes[lane],heard,stockRecordQuantised);
 if(!position)return;
 if(position.awaitAfter!==undefined)
   pendingDrumRecord.set(lane,{...position,track:tracks[lane],velocity,sample,pitch});
 else commitDrumPadTap(lane,position.column,position.slot,velocity,sample,pitch);
}
const repeatTakes=new Map();
function finishRepeatTake(lane,at){
 const take=repeatTakes.get(lane);
 if(!take)return;
 repeatTakes.delete(lane);
 applyRepeatTake(lane,take,at);
}
function applyRepeatTake(lane,take,at,checkpoint=false){
 if(tracks[lane]!==take.track)return;
 const base=lane*stride;
 const attacks=take.attacks.filter(hit=>!hit.cancelled&&(!checkpoint||hit.at<at));
 const edits=repeatWindowEdits(take.visits,attacks,take.start,at,col=>steps[base+col]);
 if(!edits.size)return;
 for(const [col,step] of edits){if(!step.on)clearNativeKitLocks(step);steps[base+col]=step;}
 dirty();
}
function checkpointRepeatTakes(now){
 // Long rolls keep only the outstanding window. Split at an actual lane
 // boundary so a rounded attack cannot migrate to the next write.
 for(const [lane,take] of repeatTakes){
   if(take.visits.length<=64||take.visits[32].at>now)continue;
   const boundary=take.visits[32].at;
   applyRepeatTake(lane,take,boundary,true);
   take.visits.splice(0,32);take.start=boundary;
   take.attacks=take.attacks.filter(hit=>!hit.cancelled&&hit.at>=boundary);
 }
}
function syncRepeatTakes(now){
 const owners=new Map();
 if(stockDrumRecordArmed&&clock!==null&&!liveDrumGrid.hidden&&stockStepEditAvailable()&&
    !cardBusy&&sections?.live!=="Fill"&&liveRepeat.rate!==null){
   for(const owner of liveRepeat.voices.keys()){
     const lane=heldLiveDrums.get(owner)?.lane;
     if(lane!==undefined&&!(rhythmFixture&&rhythmAssigned===lane+1)&&!owners.has(lane))owners.set(lane,owner);
   }
 }
 for(const [lane,take] of repeatTakes)if(owners.get(lane)!==take.owner)finishRepeatTake(lane,now);
 for(const [lane,owner] of owners)if(!repeatTakes.has(lane))
   repeatTakes.set(lane,{owner,track:tracks[lane],start:now,visits:drumPadStepClock.lanes[lane].slice(),attacks:[]});
}
function queueRepeatCapture(lane,owner,at,velocity){
 const take=repeatTakes.get(lane);
 if(!take||take.owner!==owner||at<take.start)return;
 const hit={at,velocity};take.attacks.push(hit);
 return ()=>{hit.cancelled=true;};
}
function finishRepeatTakes(){
 const now=rig.ctx?.currentTime??0;
 for(const lane of repeatTakes.keys())finishRepeatTake(lane,now);
}
const queuedStockDrums=new Set();
const stockRepeatOverrides=new Set();
function syncStockRepeatOverrides(now=rig.ctx?.currentTime??0){
 syncRepeatTakes(now);
 const active=new Set();
 if(rig.stockSampleTuning()&&liveRepeat.rate!==null)
   for(const owner of liveRepeat.voices.keys()){
     const hit=heldLiveDrums.get(owner);
     if(hit)active.add(hit.lane);
   }
 if(active.size===stockRepeatOverrides.size&&[...active].every(lane=>stockRepeatOverrides.has(lane)))return;
 stockRepeatOverrides.clear();
 for(const lane of active)stockRepeatOverrides.add(lane);
 for(const hit of queuedStockDrums){
   if(hit.at<=now){queuedStockDrums.delete(hit);continue;}
   // Cancel only future attacks, not the tail of a note that already played.
   // Keep the event until its deadline in case the player releases in time.
   if(active.has(hit.lane)){
     if(hit.source)rig.cancelDrum(hit.source);
     hit.source=null;
   }else if(!hit.source)hit.source=rig.drum(...hit.args);
 }
}
function scheduleStockDrum(args){
 const at=args[2],lane=args[4];
 const source=stockRepeatOverrides.has(lane)?null:rig.drum(...args);
 if(at>rig.ctx.currentTime)queuedStockDrums.add({at,lane,args,source});
}
function releaseManualDrumGate(hit){
 if(!hit?.gateSource)return;
 rig.releaseLiveDrum(hit.gateSource);hit.gateSource=null;
}
function releaseManualDrumGates(){
 for(const hit of heldLiveDrums.values())releaseManualDrumGate(hit);
}
function cancelManualDrumGates(){
 // Escape cancels only manually held gated/loop sources, including a
 // press still awaiting audio. It does not change a repeat rate or latch.
 if(liveRepeat.rate!==null)return;
 for(const [owner,hit] of heldLiveDrums){
   if(!hit.gateMode)continue;
   releaseManualDrumGate(hit);heldLiveDrums.delete(owner);liveRepeat.release(owner);
 }
 paintLiveDrumRepeat();
}
function cancelLiveDrumRepeat(force=false){
 if(force||heldLiveDrums.size||liveRepeat.latch||liveRepeat.held.size){
   liveDrumEpoch++;releaseManualDrumGates();heldLiveDrums.clear();liveRepeat.reset();syncStockRepeatOverrides();
 }
}
function paintLiveDrumRepeat(){
 // Selecting a repeat rate hands a held manual voice to the existing roll.
 // Never keep a sustained loop underneath the timed triggers.
 if(liveRepeat.rate!==null)releaseManualDrumGates();
 syncStockRepeatOverrides();
 for(const [lane,button] of liveDrumPads.entries()){
   button.style.setProperty("--ink",tracks[lane].color);
   button.title=names[tracks[lane].sound];
   button.classList.toggle("on",[...heldLiveDrums.values()].some(hit=>hit.lane===lane));
 }
 for(const [rate,pad] of liveRatePads.entries())pad.setAttribute("aria-pressed",String(liveRepeat.rate===rate));
 liveLatchPad.setAttribute("aria-pressed",String(liveRepeat.latch));
}
const heldPadKeys=new Map();
function bindLiveDrumHold(button,press,release){
 function releaseKey(cancelled){
   const key=heldPadKeys.get(button);
   if(!key)return;
   heldPadKeys.delete(button);
   release(key.owner,cancelled);
 }
 button.onpointerdown=e=>{
   if(e.button!==0)return;
   if(e.isTrusted){e.preventDefault();button.setPointerCapture(e.pointerId);}
   press(e.pointerId,e.pointerType==="mouse"?0:e.pressure,e.timeStamp);
 };
 button.onpointerup=button.onpointercancel=button.onlostpointercapture=e=>release(e.pointerId,e.type!=="pointerup");
 button.onkeydown=e=>{
   if(!["Space","Enter"].includes(e.code))return;
   e.preventDefault();
   if(e.repeat||heldPadKeys.has(button))return;
   const owner=Symbol(e.code);
   heldPadKeys.set(button,{code:e.code,owner});
   press(owner,0,e.timeStamp);
 };
 button.onkeyup=e=>{
   if(!["Space","Enter"].includes(e.code))return;
   e.preventDefault();
   if(heldPadKeys.get(button)?.code===e.code)releaseKey(false);
 };
 button.onblur=()=>releaseKey(true);
}
for(let i=0;i<32;i++){
 const button=el("button",liveDrumGrid,"pad");
 button.type="button";
 const row=i>>3,col=i%8;
 if(row<2&&col<4){
   const rate=row*4+col,label=rhythmRepeatRates[rate].label;
   liveRatePads[rate]=button;button.dataset.repeatRate=rate;
   button.textContent=label.replace(" triplet","T");button.setAttribute("aria-label",label);
   bindLiveDrumHold(button,owner=>{
     if(liveDrumGrid.hidden)return;
     liveRepeat.holdRate(owner,rate);paintLiveDrumRepeat();
   },owner=>{liveRepeat.releaseRate(owner);paintLiveDrumRepeat();});
   button.onclick=e=>{
     if(e.detail===0&&liveRepeat.latch&&!liveDrumGrid.hidden){
       const owner=Symbol();liveRepeat.holdRate(owner,rate);liveRepeat.releaseRate(owner);paintLiveDrumRepeat();
     }
   };
 }else if(i===4){
   liveLatchPad=button;button.dataset.repeatLatch="";button.textContent="Latch";
   button.setAttribute("aria-label","Latch repeat rate");
   button.onclick=()=>{if(!liveDrumGrid.hidden){liveRepeat.toggleLatch();paintLiveDrumRepeat();}};
 }else if(row>=2&&col>=4){
   const lane=(3-row)*4+col-4;
   liveDrumPads[lane]=button;
   button.setAttribute("aria-label","Play Track "+(lane+1));button.textContent=String(lane+1);
   const hit=(owner,pressure)=>{
     if(view!=="DrumPads"||liveDrumGrid.hidden||heldLiveDrums.has(owner))return;
     const velocity=stockFixedVelocity?96:pressure>0?clamp(Math.round(pressure*127),1,127):127;
     const track=tracks[lane],{sound,macro}=track,patch=[...macro],mode=track.sampleMode,epoch=liveDrumEpoch;
     const gateMode=mode==="gated"||mode==="loop",token={lane,gateMode,gateSource:null};
     const playback=stockAudition(track);
     if(owner!==null)heldLiveDrums.set(owner,token);
     recordDrumPadHit(lane,velocity);
     selectTrack(lane);
     enable().then(()=>{
       if(epoch!==liveDrumEpoch||liveDrumGrid.hidden)return;
       const held=heldLiveDrums.get(owner)===token;
       if(gateMode&&owner!==null&&!held)return;
       const at=rig.ctx.currentTime,manualGate=gateMode&&liveRepeat.rate===null;
       const source=rig.drum(sound,velocity,at,patch,lane,manualGate?
         {...playback,mode,...(held?{liveHold:true}:{gateSeconds:.125})}:playback);
       if(manualGate&&held)token.gateSource=source;
       if(held)liveRepeat.start(owner,when=>{
         const source=rig.drum(sound,velocity,when,patch,lane,playback);
         const discard=queueRepeatCapture(lane,owner,when,velocity);
         return ()=>{discard?.();rig.cancelDrum(source);};
       },at);
       syncStockRepeatOverrides(at);
       queueRepeatCapture(lane,owner,at,velocity);
     }).catch(()=>msg("Audio unavailable"));
   };
   bindLiveDrumHold(button,hit,owner=>{
     const token=heldLiveDrums.get(owner);
     if(token){releaseManualDrumGate(token);heldLiveDrums.delete(owner);liveRepeat.release(owner);paintLiveDrumRepeat();}
   });
   button.onclick=e=>{if(e.detail===0)hit(null,0);};
 }else{
   button.disabled=true;button.setAttribute("aria-hidden","true");
 }
}
const rightHandedDrumOrder=Array.from(liveDrumGrid.children);
function setDrumPadHand(left){
 if(leftHandedDrums===left)return;
 leftHandedDrums=left;
 // Moving a held pad must not leave a repeating voice behind. Keep the
 // selected latched rate and fixed-velocity mode, but require a fresh hit.
 liveDrumEpoch++;releaseManualDrumGates();
 for(const owner of heldLiveDrums.keys())liveRepeat.release(owner);
 heldLiveDrums.clear();
 for(const owner of liveRepeat.held.keys())liveRepeat.releaseRate(owner);
 // The manual swaps half-rows without reversing rates or track numbers.
 // The latch crosses the center line, from column 5 to column 4.
 const order=left?rightHandedDrumOrder.map((_,i)=>rightHandedDrumOrder[i===3?4:i===0?7:i^4]):rightHandedDrumOrder;
 liveDrumGrid.replaceChildren(...order);
 render();
}
const effects=document.createElement("div");effects.id="fxpad";$("grid").after(effects);
function setEffect(name){
 const index=name?menus.effects.items.findIndex(([item])=>item===name):0;
 const old=menus.effects.items.find(([item])=>item===fx);
 if(old)rig.controlChange(0xbf,old[3],0);
 if(index)rig.controlChange(0xbf,menus.effects.items[index][3],1);
 fx=name;choices.effects=index;
 route();
}
effects.setAttribute("role","group");effects.setAttribute("aria-label","Grid FX demo performance pads");
const performanceFX=new GridPerformance((active,division)=>rig.setGridGater(active,division));
const repeatFX=new GridPerformance((active,division)=>rig.setGridBeatRepeat(active,division),BEAT_REPEAT_DIVISIONS,BEAT_REPEAT_PAD,
 {mix:{default:100,min:0,max:100}},params=>rig.setGridRepeatMix(params.mix));
const reverserFX=new GridPerformance((active,division)=>rig.setGridReverser(active,division),REVERSER_DIVISIONS,REVERSER_PAD);
const gridVinylSpecs={wobble:{default:v=>v===2?80:25,min:0,max:100},crackle:{default:v=>v===2?100:25,min:0,max:100},
 hiss:{default:v=>v===2?90:20,min:0,max:100},filter:{default:v=>v===2?70:30,min:0,max:100}};
const gridVinylMacros={0:["wobble","Wobble"],2:["crackle","Crackle"],4:["hiss","Hiss"],6:["filter","Filter"]};
const vinylFX=new GridPerformance((active,variant)=>rig.setGridVinyl(active,variant),VINYL_VARIANTS,VINYL_PAD,gridVinylSpecs,params=>rig.setGridVinylParameters(params));
const gridPhaserSpecs={rate:{default:3,min:0,max:6},depth:{default:v=>v===2?80:45,min:0,max:100},
 feedback:{default:v=>v===2?20:0,min:0,max:100},centre:{default:60,min:0,max:100}};
const gridPhaserMacros={
 0:["rate","Rate",["1/16 bar","1/8 bar","1/4 bar","1/2 bar","1 bar","2 bars","4 bars"]],
 2:["depth","Depth"],4:["feedback","Feedback"],6:["centre","Centre"]
};
const phaserFX=new GridPerformance((active,variant)=>rig.setGridPhaser(active,variant),PHASER_VARIANTS,PHASER_PAD,gridPhaserSpecs,params=>rig.setGridPhaserParameters(params));
const digitiseFX=new GridPerformance(active=>rig.setGridDigitise(active),{},17,
 {sampleReduction:{default:50,min:0,max:100},bitcrush:{default:50,min:0,max:100}},params=>rig.setGridDigitiseParameters(params));
const gridFilterSpecs={rate:{default:4,min:0,max:6},shape:{default:0,min:0,max:3},depth:{default:40,min:0,max:100},
 type:{default:0,min:0,max:2},frequency:{default:80,min:0,max:100},resonance:{default:63,min:0,max:100}};
const gridFilterMacros={
 0:["rate","Rate",["1/16 bar","1/8 bar","1/4 bar","1/2 bar","1 bar","2 bars","4 bars"]],
 2:["shape","LFO Shape",["Triangle","Square","Ramp up","Ramp down"]],
 4:["depth","Depth"],5:["type","Filter Type",["Low-pass","Band-pass","High-pass"]],
 6:["frequency","Frequency"],7:["resonance","Resonance"]
};
const autoFilterFX=new GridPerformance(active=>rig.setGridAutoFilter(active),{},17,gridFilterSpecs,params=>rig.setGridAutoFilterParameters(params));
const gridFamilies=[repeatFX,reverserFX,performanceFX,phaserFX,vinylFX,digitiseFX,autoFilterFX];
const gridAudition=new GridTypeAudition(gridFamilies);
const gridTypeRedirect=new Map();
// Keep the established audio transition order when cancelling or resetting.
const gridLifecycle=[performanceFX,repeatFX,reverserFX,phaserFX,vinylFX,digitiseFX,autoFilterFX];
const gridStraightDivisions=[1,2,4,8],gridTripletDivisions=[1.5,3,6,12];
let gridMacroPage="volume";
function gridMacroPages(){return [...gridFamilies.flatMap((f,i)=>f.active?[i]:[]),"volume","pan"];}
function gridMacroSelection(){
 const pages=gridMacroPages();
 if(!pages.includes(gridMacroPage))gridMacroPage=pages[0];
 return gridMacroPage;
}
function paintGridMacroControls(){
 if(!stockGridFxControls())return;
 if(stockMixerRecordArmed&&stockMixerRecordMode!==stockMixerRecordContext())disarmStockMixer();
 const record=$("recordOrgan");
 if(stockMixerRecordAvailable())paintStockMixerRecord();
 else{record.disabled=true;record.setAttribute("aria-pressed","false");record.setAttribute("aria-label","Track automation unavailable on effect parameter page");}
 const pages=gridMacroPages(),page=gridMacroSelection(),index=pages.indexOf(page);
 const down=$("first"),up=$("second");
 for(const [button,lit] of [[down,index<pages.length-1],[up,index>0]]){
   button.removeAttribute("aria-pressed");button.dataset.mixerArrowLit=String(lit);
 }
 dials.forEach(dial=>dial.paint());
 $("viewInfo").textContent=stockGridMapInfo()+(stockMixerRecordArmed?(clock===null?" · Mixer automation armed · Press Play":" · Recording track automation"):"");
}
function moveGridMacroPage(delta){
 const pages=gridMacroPages(),index=pages.indexOf(gridMacroSelection()),next=pages[clamp(index+delta,0,pages.length-1)];
 if(next!==gridMacroPage){if(clearHeld)cancelClearState();cancelDials();gridMacroPage=next;render();}
}
let parkedStockGridLatch,stockGridSlots=DEFAULT_GRID_SLOTS,gridDraftSlots=DEFAULT_GRID_SLOTS,stockGridMapReady=!cardMode;
let gridEditMode=false,gridDraftStorageFailed=false,gridPackSaveBusy=false;
let gridPackRevision=null,gridPackWritable=false,gridPackCommittedEdits={};
const gridDraftCanonical=value=>JSON.stringify(value,(_,v)=>v&&typeof v==="object"&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(key=>[key,v[key]])):v);
const gridDraftKey=()=> "circuitbuddy.gridFx.sessionDraft.v1."+JSON.stringify([cardMode?packName:"browser",gridLayoutKey(stockGridSlots),gridPackRevision??gridDraftCanonical(gridPackCommittedEdits)]);
function gridDraftTypeChanged(){return gridLayoutKey(gridDraftSlots)!==gridLayoutKey(stockGridSlots);}
function gridDraftChanged(){return gridDraftTypeChanged()||gridDraftCanonical(gridPackDraftSnapshot())!==gridDraftCanonical(gridPackCommittedEdits);}
function gridAllowedDivisions(family){
 return family===repeatFX||family===performanceFX?[...gridStraightDivisions,...gridTripletDivisions]:family===reverserFX?gridStraightDivisions:[];
}
function gridPackDraftSnapshot(){return Object.assign({},...gridFamilies.map(family=>family.packEditSnapshot()));}
function saveGridPackDraft(){
 try{
   sessionStorage.setItem(gridDraftKey(),JSON.stringify({version:2,layout:gridLayoutKey(stockGridSlots),slots:gridDraftSlots,pads:gridPackDraftSnapshot()}));
   gridDraftStorageFailed=false;
 }catch{gridDraftStorageFailed=true;}
}
function validatedPackEdits(slots,edits){
 const byFamily=gridFamilies.map(()=>({})),divisions=gridFamilyDivisions(slots);
 if(!edits||typeof edits!=="object"||Array.isArray(edits)||Object.keys(edits).length>16)throw Error("Invalid Grid FX pack edits");
 for(const [key,edit] of Object.entries(edits)){
   const pad=Number(key),preset=gridPreset(slots[pad-17]),family=preset&&gridFamilies[preset.index];
   if(String(pad)!==key||!family||!family.validPackEdit(pad,edit,gridAllowedDivisions(family),divisions[preset.index]))
     throw Error("Invalid Grid FX pack edit slot");
   byFamily[preset.index][pad]=edit;
 }
 return byFamily;
}
function restoreGridPackDraft(){
 let slots=stockGridSlots,byFamily=stockMixerPersistence()?validatedPackEdits(slots,gridPackCommittedEdits):gridFamilies.map(()=>({}));
 gridDraftStorageFailed=false;
 try{
   if(stockMixerPersistence()&&stockGridMapReady){
     const raw=sessionStorage.getItem(gridDraftKey());
     if(raw){
       if(raw.length>20000)throw Error("Invalid draft");
       const draft=JSON.parse(raw);
       if(!draft||![1,2].includes(draft.version)||draft.layout!==gridLayoutKey(stockGridSlots)||
          Object.keys(draft).sort().join(",")!==(draft.version===1?"layout,pads,version":"layout,pads,slots,version"))throw Error("Invalid draft");
       const proposed=draft.version===2?draft.slots:stockGridSlots;
       if(!validGridSlots(proposed)||!gridPackWritable&&gridLayoutKey(proposed)!==gridLayoutKey(stockGridSlots))throw Error("Invalid type draft");
       const edits=validatedPackEdits(proposed,draft.pads);
       slots=proposed;byFamily=edits;
     }
   }
 }catch{gridDraftStorageFailed=true;}
 gridDraftSlots=slots;
 const divisions=gridFamilyDivisions(stockMixerPersistence()?gridDraftSlots:DEFAULT_GRID_SLOTS);
 gridFamilies.forEach((family,index)=>{family.divisions=divisions[index];family.restorePackEdits(byFamily[index]);});
}
function discardGridPackDraft(){
 if(!stockGridFxControls()||cardBusy||!gridDraftChanged())return;
 // Restore only latches whose slot still has the original type.
 const enabled=performanceFX.latch,oldPads=gridFamilies.map(f=>f.latchedPad).filter(p=>p!==null);
 const compatible=oldPads.filter(p=>gridDraftSlots[p-17]===stockGridSlots[p-17]);
 const key=gridDraftKey();
 try{sessionStorage.removeItem(key);}catch{/* Commit the in-memory discard anyway. */}
 clearGridPerformance();
 gridDraftSlots=stockGridSlots;
 const divisions=gridFamilyDivisions(stockGridSlots),byFamily=validatedPackEdits(stockGridSlots,gridPackCommittedEdits);
 gridFamilies.forEach((family,index)=>{
   family.divisions=divisions[index];family.restorePackEdits(byFamily[index]);
   family.restoreLatch(enabled,compatible.find(p=>family.divisions[p])??null);
 });
 if(compatible.length!==oldPads.length)dirty();
 gridDraftStorageFailed=false;render();msg("Discarded Grid FX pack draft · committed mapping restored");
}
async function saveGridFxPack(){
 if(!stockGridFxControls()||!gridPackWritable||!gridDraftChanged()||cardBusy||gridPackSaveBusy)return;
 const edits=gridPackDraftSnapshot(),slots=gridDraftSlots.slice(),changedLayout=gridDraftTypeChanged(),revision=gridPackRevision,oldKey=gridDraftKey();
 gridPackSaveBusy=true;gridEditMode=false;cancelDials();setCardBusy(true);render();msg("Saving simulator Grid FX pack…");
 try{
   const result=await cardRequest("POST",JSON.stringify({revision,edits,slots}),"/api/simulator/grid-fx-pack");
   const map=result.stockGridFxSlots;
   if(!map||map.version!==2||gridLayoutKey(map.slots)!==gridLayoutKey(slots)||
      gridDraftCanonical(map.edits)!==gridDraftCanonical(edits)||!/^[a-f0-9]{64}$/.test(result.stockGridFxPackRevision))throw Error("Invalid pack save acknowledgement");
   gridPackRevision=result.stockGridFxPackRevision;gridPackCommittedEdits=edits;stockGridSlots=slots;gridDraftSlots=slots;
   try{sessionStorage.removeItem(oldKey);}catch{/* Saved pack is authoritative. */}
   gridDraftStorageFailed=false;if(changedLayout)dirty();msg("Saved Grid FX pack · project unchanged"+(changedLayout?" · Save project to keep current latches":""));
 }catch(error){msg("Could not save Grid FX pack · "+error.message);}
 finally{gridPackSaveBusy=false;setCardBusy(false);render();}
}
const emptyStockGridLatch=()=>({version:1,enabled:false,pads:[]});
const defaultGridLayout=gridLayoutKey(DEFAULT_GRID_SLOTS);
function stockGridMapInfo(){
 if(!stockGridMapReady)return "Track mutes 1–8 · Macros: Level/Pan. Grid FX pack mapping unknown · load a project.";
 const layout=gridLayoutKey(gridDraftSlots)===defaultGridLayout?
   "Beat Repeat 17–22; Reverser 23–24; Gater 25–28; Phaser 29–30; Vinyl 31–32.":
   "Custom pack Grid FX map · empty slots do nothing.";
 const page=gridMacroSelection(),preset=typeof page==="number"?presetForGridFamily(page,gridFamilies[page].activePad):null;
 const controlLabels={repeat:"Rate/Triplets/Wet-Dry",gater:"Rate/Triplets",reverser:"Rate",digitise:"Sample Reduction/Bitcrush",autofilter:"Rate/Shape/Depth/Filter/Frequency/Resonance",phaser:"Rate/Depth/Feedback/Centre",vinyl:"Wobble/Crackle/Hiss/Filter"};
 const macros=preset?preset.name+" · "+(controlLabels[preset.family]?controlLabels[preset.family]+(gridEditMode?" (pack draft)":" (temporary)"):"Parameter editing unavailable"):page==="pan"?"Pan":"Level";
 return "Track mutes 1–8 · Macros: "+macros+". "+layout+" "+(gridEditMode&&gridPackWritable?"Macro 2 keeps a free type on a held unlatched pad.":"Macro 2 auditions available inactive effect types.")+" Up/Down pages active effects, Level and Pan. Pad 15 Edit "+(gridEditMode?"ON · pack draft":"OFF · performance")+"; pad 16 latches. Project SAVE stores pad choices; "+(gridPackWritable?"Save Grid FX Pack commits the simulator draft.":"pack draft stays in this tab.")+(gridDraftTypeChanged()?" Type draft · Save Grid FX Pack or discard before saving project.":"")+(gridAudition.current?" Type audition · pack unchanged.":"")+(gridDraftStorageFailed?" Session draft storage unavailable or invalid.":"");
}
function configureStockGridSlots(slots,edits={},revision=null,writable=false){
 stockGridSlots=slots;gridDraftSlots=slots;stockGridMapReady=true;gridPackCommittedEdits=edits;gridPackRevision=revision;gridPackWritable=writable;
 const divisions=gridFamilyDivisions(stockMixerPersistence()?slots:DEFAULT_GRID_SLOTS);
 gridFamilies.forEach((family,i)=>{family.divisions=divisions[i];});
 gridEditMode=false;restoreGridPackDraft();
}
function presetForGridFamily(index,number){
 const preview=gridAudition.current;
 if(preview?.target===index&&preview.pad===number)return gridPreset(GRID_TYPE_CODES[index]);
 return gridPreset((stockMixerPersistence()?gridDraftSlots:DEFAULT_GRID_SLOTS)[number-17]);
}
function presetOnGridPad(number){
 const stock=stockMixerPersistence();
 if(stock&&!stockGridMapReady)return null;
 const preview=gridAudition.current;
 const preset=stock&&preview?.pad===number?gridPreset(GRID_TYPE_CODES[preview.target]):gridPreset((stock?gridDraftSlots:DEFAULT_GRID_SLOTS)[number-17]);
 return stock||preset?.family==="gater"?preset:null;
}
function snapshotStockGridLatch(){
 if(!stockMixerPersistence())return parkedStockGridLatch;
 if(!stockGridMapReady)return undefined;
 const state=gridLatchSnapshot(stockGridSlots,performanceFX.latch,gridFamilies.map(f=>f.latchedPad).filter(p=>p!==null));
 return state.version===2||state.enabled||state.pads.length||parkedStockGridLatch!==undefined?state:undefined;
}
function restoreStockGridLatch(saved){
 parkedStockGridLatch=saved&&gridLatchMatchesMap(saved,stockGridSlots)?saved:undefined;
 if(!stockMixerPersistence())return;
 const state=parkedStockGridLatch??emptyStockGridLatch();
 for(const family of gridFamilies)family.restoreLatch(state.enabled,state.pads.find(p=>family.divisions[p]&&gridDraftSlots[p-17]===stockGridSlots[p-17])??null);
 paintGridPerformance();
}
function releaseGridFamily(family,cancelled,pad){
 const before=family.latchedPad;
 if(gridAudition.current?.pad===pad){cancelDials();gridAudition.finish(false);}
 if(stockGridFxControls()&&gridFamilies[gridMacroSelection()]===family&&family.activePad===pad)cancelDials();
 family.release(cancelled,pad);
 if(stockMixerPersistence()&&family.latchedPad!==before)dirty();
 paintGridPerformance();
}
const gridPackSaveButton=el("button",$("viewInfo").parentElement,"grid-pack-save","Save Grid FX Pack");
gridPackSaveButton.type="button";gridPackSaveButton.hidden=true;gridPackSaveButton.onclick=saveGridFxPack;
const gridPackDiscardButton=el("button",$("viewInfo").parentElement,"grid-pack-save","Discard Grid FX Draft");
gridPackDiscardButton.type="button";gridPackDiscardButton.hidden=true;gridPackDiscardButton.onclick=discardGridPackDraft;
let latchPad,gridEditPad;
const performancePads=new Map(),cancelPerformancePads=[],gridMutePads=[],cancelGridMutes=[];
for(let number=1;number<=32;number++){
 const b=el("button",effects,"pad",number===LATCH_PAD?"Latch":"");
 b.type="button";b.dataset.pad=number;
 if(number<=8){
   const lane=number-1,owner={gridMute:lane};
   gridMutePads.push(b);b.classList.add("grid-mute");
   cancelGridMutes.push(bindHeldButton(b,{
     press(){
       if(!stockGridFxControls()||effects.hidden||cardBusy||pendingMixerMutes.has(lane))return;
       const track=tracks[lane];
       pendingMixerMutes.set(lane,{owner,track,next:!track.mute});render();
     },
     release(cancelled){
       const pending=pendingMixerMutes.get(lane);
       if(pending?.owner!==owner)return;
       pendingMixerMutes.delete(lane);
       if(!cancelled&&stockGridFxControls()&&!effects.hidden&&!cardBusy&&tracks[lane]===pending.track&&pending.track.mute!==pending.next){
         pending.track.mute=pending.next;dirty();
       }
       render();
     }
   }));
 }else if(number===15){
   gridEditPad=b;b.classList.add("grid-edit-pad");
 }else if(number===LATCH_PAD){
   latchPad=b;b.classList.add("latch-pad");b.setAttribute("aria-label","Pad 16 · Latch");
 }else if(number>=17){
   performancePads.set(number,b);
   let pressedFamily=null;
   const cancel=bindHeldButton(b,{
     press(){
       if(effects.hidden||b.disabled)return;
       if(stockGridFxControls()){if(clearHeld)cancelClearState();cancelDials();gridAudition.finish(false);}
       const preset=presetOnGridPad(number);
       if(!preset)return;
       if(stockGridFxControls())gridMacroPage=preset.index;
       pressedFamily=gridFamilies[preset.index];pressedFamily.press(number);paintGridPerformance();
       enable().catch(()=>msg("Audio unavailable. Check browser audio permissions."));
     },
     release(cancelled){
       const owner=gridTypeRedirect.get(number)??pressedFamily;
       if(owner)releaseGridFamily(owner,cancelled,number);
       gridTypeRedirect.delete(number);pressedFamily=null;
     }
   });
   cancelPerformancePads.push({cancel,owner:()=>gridTypeRedirect.get(number)??pressedFamily});
 }else{b.disabled=true;b.setAttribute("aria-label","Pad "+number+" · Not implemented");}
}
function paintGridMutes(){
 const active=stockGridFxControls()&&!effects.hidden;
 for(const [lane,b] of gridMutePads.entries()){
   const track=tracks[lane],pending=pendingMixerMutes.get(lane);
   b.disabled=!active;b.textContent=active?String(lane+1):"";
   b.classList.toggle("on",active&&!track.mute);
   if(!active){
     delete b.dataset.mixer;delete b.dataset.mutePending;
     b.removeAttribute("aria-pressed");b.style.removeProperty("--ink");
     b.setAttribute("aria-label","Pad "+(lane+1)+" · Not implemented");continue;
   }
   b.style.setProperty("--ink",track.color);
   b.dataset.mixer=track.mute?"muted":"playing";
   b.setAttribute("aria-pressed",String(track.mute));
   const cue=pending?.track===track&&track.mute!==pending.next?(pending.next?"mute":"unmute"):"";
   if(cue)b.dataset.mutePending=cue;else delete b.dataset.mutePending;
   b.setAttribute("aria-label","Mute track "+(lane+1)+" "+names[track.sound]+(cue?" · Pending "+cue:""));
 }
}
function paintGridPerformance(){
 const stock=stockMixerPersistence();
 if(!stock){
   gridAudition.finish(false);gridEditMode=false;
   for(const family of gridFamilies){
     if(family.packEdits.size)family.restorePackEdits({});
     if(family!==performanceFX&&family.active){family.reset();family.latch=performanceFX.latch;}
   }
 }
 for(const [number,pad] of performancePads){
   const preset=presetOnGridPad(number),family=preset&&gridFamilies[preset.index];
   pad.classList.remove("repeat-pad","reverser-pad","gater-pad","phaser-pad","vinyl-pad","digitise-pad","autofilter-pad");
   if(preset)pad.classList.add(preset.css);
   pad.disabled=!preset;
   const audition=stock&&gridAudition.current?.pad===number;
   if(audition)pad.dataset.typeAudition="true";else delete pad.dataset.typeAudition;
   const edit=stock&&!audition&&family?.packEdits.get(number),division=edit?.division;
   const label=division!==undefined?(gridTripletDivisions.includes(division)?"1/"+(division/1.5*4)+"T":"1/"+(division*4)):preset?.label??"";
   const typeDraft=stock&&!audition&&gridDraftSlots[number-17]!==stockGridSlots[number-17];
   const draft=typeDraft||(edit&&gridDraftCanonical(edit)!==gridDraftCanonical(gridPackCommittedEdits[number]));
   if(draft)pad.dataset.packEdited="true";else delete pad.dataset.packEdited;
   if(edit&&!draft)pad.dataset.packSaved="true";else delete pad.dataset.packSaved;
   pad.textContent=label;
   pad.setAttribute("aria-label",preset?`Pad ${number} · ${label} ${preset.name}${audition?" · Audition":draft?" · Draft":edit?" · Pack preset":""}`:
     `Pad ${number} · ${stock?(stockGridMapReady?"Empty":"Pack map unavailable"):"Not implemented"}`);
   pad.setAttribute("aria-pressed",String(family?.activePad===number));
   pad.classList.toggle("held",Boolean(family?.isHeld(number)));
 }
 gridEditPad.disabled=!stock||!stockGridMapReady||gridPackSaveBusy;
 gridPackSaveButton.hidden=!stockGridFxControls()||!gridPackWritable;
 gridPackSaveButton.disabled=cardBusy||gridPackSaveBusy||!gridDraftChanged();
 gridPackDiscardButton.hidden=!stockGridFxControls()||!gridDraftChanged();
 gridPackDiscardButton.disabled=cardBusy||gridPackSaveBusy;
 gridEditPad.textContent=stock?"Edit":"";
 gridEditPad.setAttribute("aria-label",stock?"Pad 15 · Edit":"Pad 15 · Not implemented");
 gridEditPad.setAttribute("aria-pressed",String(stock&&gridEditMode));
 latchPad.disabled=stock&&!stockGridMapReady;
 latchPad.setAttribute("aria-pressed",String(performanceFX.latch));
 paintGridMacroControls();
}
function cancelPerformanceHolds(){
 gridAudition.finish(false);
 for(const family of gridLifecycle)
   for(const pad of cancelPerformancePads)if(pad.owner()===family)pad.cancel();
 // A disabled/unassigned pad can still have a cancelled physical gesture.
 for(const pad of cancelPerformancePads)pad.cancel();
 gridTypeRedirect.clear();
}
function cancelGridPerformanceHolds(){
 cancelPerformanceHolds();
 for(const state of gridFamilies)state.cancelHolds();
 cancelMixerMutes();for(const cancel of cancelGridMutes)cancel();
 paintGridPerformance();paintGridMutes();
}
function leaveGridPerformance(){
 gridEditMode=false;
 if(stockMixerPersistence())cancelGridPerformanceHolds();else clearGridPerformance();
}
gridEditPad.onclick=()=>{
 if(gridEditPad.disabled||effects.hidden||cardBusy)return;
 cancelDials();gridEditMode=!gridEditMode;paintGridPerformance();
};
latchPad.onclick=()=>{
 if(latchPad.disabled||effects.hidden)return;
 cancelDials();
 for(const family of gridLifecycle)family.toggleLatch(true);
 cancelPerformanceHolds();
 paintGridPerformance();if(stockMixerPersistence())dirty();
};
function clearGridPerformance(){
 gridAudition.finish(false);gridMacroPage="volume";gridEditMode=false;
 for(const family of gridLifecycle)family.reset();
 cancelPerformanceHolds();
 cancelMixerMutes();for(const cancel of cancelGridMutes)cancel();paintGridPerformance();paintGridMutes();
}
const trackFxPads=el("div",effects.parentElement,"track-fx-pads");
trackFxPads.hidden=true;
trackFxPads.setAttribute("role","group");
trackFxPads.setAttribute("aria-label","Rhythm Track FX pads");
const sendPads=[];
for(let number=1;number<=32;number++){
 const delay=DELAY_PRESETS[number-1],reverb=REVERB_PRESETS[number-17],kind=delay?"delay":reverb?"reverb":null;
 const name=delay?.name??reverb?.name??"Not implemented";
 const button=el("button",trackFxPads,"pad",delay?.label??reverb?.label??"");
 button.type="button";button.dataset.pad=number;button.disabled=!kind;
 button.setAttribute("aria-label","Pad "+number+" · "+name);
 if(kind){
   button.dataset.send=kind;sendPads.push({button,kind,preset:reverb?number-16:number});
   button.setAttribute("aria-pressed","false");
   button.onclick=()=>{
     if(cardBusy||button.disabled)return;
     cancelDials();sendFamily=kind;
     if(delay&&rig.stockSampleTuning()&&stockDelayPreset!==number){
       stockDelayPreset=number;rig.setRhythmDelayPreset(stockDelayPreset);dirty();
     }
     if(reverb&&rig.stockSampleTuning()&&stockReverbPreset!==number-16){
       stockReverbPreset=number-16;rig.setRhythmReverbPreset(stockReverbPreset);dirty();
     }
     render();
   };
 }
}
function paintTrackSendPads(){
 const stock=rig.stockSampleTuning();
 for(const {button,kind,preset} of sendPads){
   const fallback=kind==="delay"?DEFAULT_DELAY_PRESET:DEFAULT_REVERB_PRESET;
   const selected=stock?(kind==="delay"?stockDelayPreset:stockReverbPreset):fallback;
   button.disabled=!stock&&preset!==fallback;
   const current=preset===selected;
   button.setAttribute("aria-pressed",String(current&&kind===sendFamily));
   button.dataset.currentPreset=String(current);
 }
}
const sideChainGrid=el("div",effects.parentElement,"grid stock-side-chain");
sideChainGrid.hidden=true;
sideChainGrid.setAttribute("role","group");
sideChainGrid.setAttribute("aria-label","Rhythm Side Chain pads");
let sideChainTarget=0;
const sideChainPads=[];
for(let i=0;i<32;i++){
 const pad=el("button",sideChainGrid,"pad");
 pad.type="button";pad.dataset.pad=i+1;
 sideChainPads.push(pad);
 if(i>=8&&i<16){
   pad.disabled=true;pad.setAttribute("aria-hidden","true");continue;
 }
 pad.onclick=()=>{
   if(sideChainGrid.hidden||cardBusy)return;
   if(i<8){
     const track=tracks[sideChainTarget];
     if((track.sideChainSource??0)===i)return;
     if(i===0)delete track.sideChainSource;else track.sideChainSource=i;
   }else{
     const lane=(sideChainTarget&~1)+((i-16)>>3),track=tracks[lane],preset=i%8;
     sideChainTarget=lane;
     if((track.sideChainPreset??0)===preset){render();return;}
     if(preset===0)delete track.sideChainPreset;else track.sideChainPreset=preset;
   }
   dirty();render();
 };
}
function paintSideChain(covered){
 sideChainGrid.hidden=view!=="SideChain"||Boolean(covered);
 if(sideChainGrid.hidden)return;
 const selected=tracks[sideChainTarget],first=sideChainTarget&~1;
 sideChainPads.forEach((pad,i)=>{
   if(pad.disabled)return;
   if(i<8){
     pad.textContent=i+1;pad.dataset.sideSource="";
     pad.style.setProperty("--ink",tracks[i].color);
     pad.setAttribute("aria-label","Trigger track "+(i+1));
     pad.setAttribute("aria-pressed",String((selected.sideChainSource??0)===i));
   }else{
     const lane=first+((i-16)>>3),preset=i%8;
     pad.textContent=preset===0?"Off":preset;pad.dataset.sidePreset=preset;
     pad.style.setProperty("--ink",tracks[lane].color);
     pad.setAttribute("aria-label",`Track ${lane+1} ${preset===0?"Off":"preset "+preset}`);
     pad.setAttribute("aria-pressed",String((tracks[lane].sideChainPreset??0)===preset));
   }
 });
 $("viewInfo").textContent=`Side Chain · Tracks ${first+1}–${first+2} · Target ${sideChainTarget+1}`;
}
function openSideChain(){
 if(packPicker?.active())packPicker.close();
 cuePads?.cancel();
 cancelStepModifiers();closeMixer();leaveRhythmEffectView();cancelDials();cancelAll();
 sideChainTarget=tr;view="SideChain";render();
}
function leaveRhythmEffectView(){
 if(view==="Steps")return;
 if(view==="DrumPads"){stockDrumRecordArmed=false;cancelLiveDrumRepeat(true);}
 if(view==="SampleRec")cancelSampleRec();
 if(view==="ExpandedNote"){disarmKeyboardRecord();cancelExpandedNote();}
 if(view==="KeyboardNote"){disarmKeyboardRecord();cancelKeyboardNote();expandedArrows.clear();expandedReset=false;}
 if(view==="SliceNote"||view==="LiveSlicePoints")cancelSliceNote();
 if(view==="StockSample"){disarmSampleFlipRecord();cancelSampleFlip();cancelAll();}
 if(view==="FX")leaveGridPerformance();
 if(view==="TrackFX")cancelDials();
 if(inStockStepEditor()){stockStepPreviewEpoch++;stockStepPress=null;disarmStockMacro();}
 view="Steps";
}
const stockStepEditAvailable=()=>rig.stockSampleTuning()&&!editingFill;
const stockSampleNoteAvailable=()=>stockStepEditAvailable()&&!(rhythmFixture&&rhythmAssigned===tr+1);
const stockExpandedAvailable=()=>stockSampleNoteAvailable()&&!stockSliceMode(tracks[tr]);
const stockSliceAvailable=()=>stockSampleNoteAvailable()&&stockSliceMode(tracks[tr]);
const stockFlipAvailable=stockSampleNoteAvailable;
const expandedGrid=el("div",$("grid").parentElement,"grid stock-expanded-note");
$("grid").after(expandedGrid);expandedGrid.hidden=true;
expandedGrid.setAttribute("role","group");
expandedGrid.setAttribute("aria-label","Expanded Note keyboard");
const expandedBlack=[null,1,3,null,6,8,10,null],expandedWhite=[0,2,4,5,7,9,11,12];
const expandedNames=["C","C#","D","D#","E","F","F#","G","G#","A","A#","B"];
let expandedOctave=0,expandedEpoch=0,expandedSelected=null,expandedReset=false;
const expandedArrows=new Set(),expandedKeys=[];
const expandedHeldAudio=new Map(),keyboardHeldAudio=new Map();
function releaseStockNoteAudio(held,owner){
 const token=held.get(owner);
 if(!token)return;
 held.delete(owner);
 rig.releaseLiveDrum(token.source);
}
function cancelStockNoteAudio(held){
 for(const owner of held.keys())releaseStockNoteAudio(held,owner);
}
function playStockNoteAudio(held,owner,track,lane,velocity,semitones,valid,extraPlayback={}){
 const mode=track.sampleMode,gateMode=mode==="gated"||mode==="loop";
 const liveHold=gateMode&&owner!==null;
 if(liveHold)releaseStockNoteAudio(held,owner);
 const token={source:null};
 if(liveHold)held.set(owner,token);
 const playback={...stockAudition(track),...(semitones===undefined?{}:{semitones}),...extraPlayback,
   ...(gateMode?{mode,...(liveHold?{liveHold:true}:{gateSeconds:.125})}:{})};
 enable().then(()=>{
   if(!valid()||tracks[lane]!==track||liveHold&&held.get(owner)!==token)return;
   token.source=rig.drum(track.sound,velocity,rig.ctx.currentTime,track.macro,lane,playback);
 }).catch(()=>{
   if(held.get(owner)===token)held.delete(owner);
   msg("Audio unavailable");
 });
}
function cancelExpandedNote(){
 cancelStockNoteAudio(expandedHeldAudio);
 expandedEpoch++;expandedSelected=null;expandedArrows.clear();expandedReset=false;
}
for(let i=0;i<32;i++){
 const row=i>>3,col=i%8,black=row%2===0;
 const step=(black?expandedBlack:expandedWhite)[col];
 const key=el("button",expandedGrid,"pad");
 key.type="button";key.dataset.pad=i+1;
 if(step===null){key.disabled=true;key.setAttribute("aria-hidden","true");continue;}
 const offset=step+(row<2?12:0);
 key.dataset.noteRole=step%12===0?"root":black?"black":"white";
 expandedKeys.push({key,offset});
 function play(owner,pressure){
   if(expandedGrid.hidden)return;
   const lane=tr,track=tracks[lane],epoch=expandedEpoch,semitones=offset+expandedOctave*12;
   const velocity=stockFixedVelocity?96:pressure>0?clamp(Math.round(pressure*127),1,127):127;
   if(keyboardRecordArmed&&clock!==null&&keyboardRecordAvailable()&&sections?.live!=="Fill"&&rig.ctx){
     // Expanded upper octaves can audition higher than the saved step format.
     // Never write a pitch that the browser/card project would reject.
     if(semitones>=-36&&semitones<=48)recordStockTap(lane,velocity,undefined,semitones);
     else msg("Expanded Note is outside the saved pitch range · audition only");
   }
   expandedSelected=key;
   paintExpandedNote(false);
   playStockNoteAudio(expandedHeldAudio,owner,track,lane,velocity,semitones,
     ()=>epoch===expandedEpoch&&!expandedGrid.hidden&&lane===tr);
 }
 bindLiveDrumHold(key,play,owner=>releaseStockNoteAudio(expandedHeldAudio,owner));
 key.onclick=e=>{if(e.detail===0)play(null,0);};
}
function paintExpandedNote(covered){
 expandedGrid.hidden=view!=="ExpandedNote"||Boolean(covered);
 if(expandedGrid.hidden){cancelStockNoteAudio(expandedHeldAudio);return;}
 if(!keyboardRecordAvailable())disarmKeyboardRecord();
 paintKeyboardRecord();
 for(const {key,offset} of expandedKeys){
   const name=expandedNames[offset%12]+(4+expandedOctave+Math.floor(offset/12));
   if(key.textContent!==name)key.textContent=name;
   key.style.setProperty("--ink",tracks[tr].color);
   key.setAttribute("aria-label","Play "+name);
   key.setAttribute("aria-pressed",String(key===expandedSelected));
 }
 $("viewInfo").textContent="Track "+(tr+1)+" · Expanded Note · "+(keyboardRecordArmed?(clock===null?"Armed · Press Play":"Recording notes"):"Audition only");
}
function openExpandedNote(){
 if(stockSliceAvailable()){
   if(clock!==null||starting){msg("Stop the sequencer before recording slice points.");return;}
   if(view==="LiveSlicePoints"){openSequencer();return;}
   if(view!=="SliceNote"){msg("Open Note in Slice Mode, then hold Shift and press Note.");return;}
   if(packPicker?.active()||cuePads?.active()||cardBusy)return;
   cancelStepModifiers();closeMixer();cancelDials();cancelAll();cancelSliceNote();
   view="LiveSlicePoints";render();return;
 }
 if(!stockExpandedAvailable()){msg("Expanded Note is only available on stock sample tracks.");return;}
 if(view==="ExpandedNote"){leaveRhythmEffectView();render();return;}
 if(packPicker?.active())packPicker.close();
 cuePads?.cancel();
 cancelStepModifiers();closeMixer();leaveRhythmEffectView();cancelDials();cancelAll();
 view="ExpandedNote";render();
}
function changeExpandedOctave(delta){
 cancelStockNoteAudio(expandedHeldAudio);
 expandedOctave=delta?clamp(expandedOctave+delta,-3,3):0;
 expandedSelected=null;render();
}
const keyboardGrid=el("div",$("grid").parentElement,"grid stock-expanded-note stock-keyboard-note");
expandedGrid.after(keyboardGrid);keyboardGrid.hidden=true;
keyboardGrid.setAttribute("role","group");keyboardGrid.setAttribute("aria-label","Stock Note keyboard");
const keyboardSteps=[],keyboardKeys=[],heldPitches=new Map(),heldKeyboardSteps=new Map();
let keyboardOctave=0,keyboardSelected=0,keyboardEpoch=0,keyboardRecordArmed=false;
function keyboardRecordAvailable(){
 return (view==="KeyboardNote"||view==="ExpandedNote")&&stockExpandedAvailable()&&!cardBusy&&!mixer.open&&!cuePads?.active()&&!packPicker?.active();
}
function disarmKeyboardRecord(){
 keyboardRecordArmed=false;
 for(const [lane,pending] of pendingDrumRecord){
   if(pending.pitch===undefined)continue;
   pendingDrumRecord.delete(lane);
   if(tracks[lane]===pending.track)commitDrumPadTap(lane,pending.column,0,pending.velocity,undefined,pending.pitch);
 }
}
function paintKeyboardRecord(){
 const record=$("recordOrgan"),shift=shiftHeld();
 record.disabled=!keyboardRecordAvailable();
 record.setAttribute("aria-pressed",String(shift?stockRecordQuantised:keyboardRecordArmed));
 record.setAttribute("aria-label",shift?(stockRecordQuantised?"Disable":"Enable")+" Record Quantise":
   keyboardRecordArmed?"Disarm Note recording":"Arm Note recording");
 if(shift)record.dataset.recordQuantise=stockRecordQuantised?"on":"off";
 else delete record.dataset.recordQuantise;
}
function toggleKeyboardRecord(shift){
 if(!keyboardRecordAvailable())return;
 if(shift){stockRecordQuantised=!stockRecordQuantised;render();msg(stockRecordQuantised?"Record Quantise on · nearest step":"Record Quantise off · micro timing");return;}
 if(keyboardRecordArmed)disarmKeyboardRecord();else keyboardRecordArmed=true;
 render();
}
function noteLabel(semitones){
 return expandedNames[(semitones%12+12)%12]+(4+Math.floor(semitones/12));
}
function clearHeldKeyboardSteps(){
 for(const held of heldKeyboardSteps.values())clearTimeout(held.timer);
 heldKeyboardSteps.clear();
}
function cancelKeyboardNote(){
 cancelStockNoteAudio(keyboardHeldAudio);
 keyboardEpoch++;heldPitches.clear();clearHeldKeyboardSteps();keyboardSelected=keyboardOctave*12;
}
function keyboardStep(i){
 if(keyboardGrid.hidden||keyboardSteps[i].disabled||cardBusy)return;
 const col=Math.floor(page/2)*16+i,n=tr*stride+col;
 if(handleStepModifiers(n,tr))return;
 const hit=editorStep(n),held=[...heldPitches.values()].at(-1);
 const next={...hit,on:!hit.on||held!==undefined};
 if(next.on){
   next.samplePitch=held??keyboardSelected;
   if(!hit.on)delete next.muted;
   growDemoPattern(n);
 }else{
   delete next.samplePitch;delete next.muted;
 }
 writeEditorStep(n,next);selected=n;dirty();render();
}
for(let i=0;i<32;i++){
 const key=el("button",keyboardGrid,"pad");
 key.type="button";key.dataset.pad=i+1;
 if(i<16){
   key.dataset.noteStep=i;keyboardSteps.push(key);
   bindLiveDrumHold(key,owner=>{
     if(keyboardGrid.hidden||cardBusy||key.disabled||heldKeyboardSteps.has(owner))return;
     const lane=tr,col=Math.floor(page/2)*16+i,n=lane*stride+col;
     if(handleStepModifiers(n,lane))return;
     const held={n,lane,consumed:false,preview:false,epoch:keyboardEpoch};
     held.timer=setTimeout(()=>{
       held.preview=true;
       if(held.consumed||keyboardGrid.hidden||lane!==tr)return;
       selected=n;render();
       const hit=editorStep(n),track=tracks[lane];
       if(hit.on){
         const {sound,velocity,macro,playback}=stockStepPreviewData(n);
         enable().then(()=>{
           if(held.epoch===keyboardEpoch&&!keyboardGrid.hidden&&lane===tr&&tracks[lane]===track&&
              heldKeyboardSteps.get(owner)===held&&!held.consumed)
             rig.drum(sound,velocity,rig.ctx.currentTime,macro,lane,playback);
         }).catch(()=>msg("Audio unavailable"));
       }
     },350);
     heldKeyboardSteps.set(owner,held);
   },(owner,cancelled)=>{
     const held=heldKeyboardSteps.get(owner);
     if(!held)return;
     heldKeyboardSteps.delete(owner);clearTimeout(held.timer);
     if(!cancelled&&!held.preview&&!held.consumed&&held.lane===tr&&
        held.n%stride===Math.floor(page/2)*16+i)keyboardStep(i);
   });
   key.onclick=e=>{if(e.detail===0)keyboardStep(i);};
   continue;
 }
 const black=i<24,offset=(black?expandedBlack:expandedWhite)[i%8];
 if(offset===null){key.disabled=true;key.setAttribute("aria-hidden","true");continue;}
 key.dataset.noteRole=offset%12===0?"root":black?"black":"white";
 keyboardKeys.push({key,offset});
 function audition(owner,pressure){
   if(keyboardGrid.hidden||clearHeld||clearNext||duplicateHeld||duplicateArmed)return;
   const lane=tr,track=tracks[lane],epoch=keyboardEpoch,semitones=offset+keyboardOctave*12;
   const velocity=stockFixedVelocity?96:pressure>0?clamp(Math.round(pressure*127),1,127):127;
   keyboardSelected=semitones;
   const held=[...heldKeyboardSteps.values()].at(-1);
   if(held?.lane===lane&&!cardBusy){
     held.consumed=true;clearTimeout(held.timer);
     const hit=editorStep(held.n),next={...hit,on:true,samplePitch:semitones};
     if(!hit.on)delete next.muted;
     writeEditorStep(held.n,next);growDemoPattern(held.n);selected=held.n;dirty();
   }else if(keyboardRecordArmed&&clock!==null&&keyboardRecordAvailable()&&sections?.live!=="Fill"&&rig.ctx){
     recordStockTap(lane,velocity,undefined,semitones);
   }
   if(owner!==null)heldPitches.set(owner,semitones);
   paintKeyboardNote(false);
   playStockNoteAudio(keyboardHeldAudio,owner,track,lane,velocity,semitones,
     ()=>epoch===keyboardEpoch&&!keyboardGrid.hidden&&lane===tr);
 }
 bindLiveDrumHold(key,audition,owner=>{heldPitches.delete(owner);releaseStockNoteAudio(keyboardHeldAudio,owner);});
 key.onclick=e=>{if(e.detail===0)audition(null,0);};
}
function paintKeyboardNote(covered){
 keyboardGrid.hidden=view!=="KeyboardNote"||Boolean(covered);
 if(keyboardGrid.hidden){
   cancelStockNoteAudio(keyboardHeldAudio);
   if(view!=="ExpandedNote"||expandedGrid.hidden)disarmKeyboardRecord();
   heldPitches.clear();clearHeldKeyboardSteps();return;
 }
 if(!keyboardRecordAvailable())disarmKeyboardRecord();
 paintKeyboardRecord();
 const track=tracks[tr],base=Math.floor(page/2)*16;
 keyboardSteps.forEach((key,i)=>{
   const col=base+i,step=steps[tr*stride+col],n=step.on?noteLabel(step.samplePitch??0):"";
   key.disabled=cardBusy||col>=(track.stockStepLength??32);
   key.textContent=n;key.style.setProperty("--ink",track.color);
   key.dataset.hit=String(step.on&&!step.muted);
   key.dataset.cursor=String(laneCursor(tr)===col);
   key.dataset.copy=String(duplicateSource?.index===tr*stride+col);
   key.setAttribute("aria-pressed",String(step.on));
   key.setAttribute("aria-label","Step "+(col+1)+(n?" · "+n:""));
 });
 for(const {key,offset} of keyboardKeys){
   const pitch=offset+keyboardOctave*12,name=noteLabel(pitch);
   key.textContent=name;key.style.setProperty("--ink",track.color);
   key.setAttribute("aria-label","Play "+name);
   key.setAttribute("aria-pressed",String(pitch===keyboardSelected));
 }
 $("viewInfo").textContent="Track "+(tr+1)+" · Keyboard Note · "+(keyboardRecordArmed?(clock===null?"Armed · Press Play":"Recording notes"):"Tap steps to place a note");
}
function changeStockKeyboardOctave(delta){
 if(view!=="KeyboardNote"){changeExpandedOctave(delta);return;}
 keyboardOctave=delta?clamp(keyboardOctave+delta,-3,3):0;
 cancelKeyboardNote();render();
}
const visibleNoteKeyboard=()=>!keyboardGrid.hidden||!expandedGrid.hidden;
const sliceGrid=el("div",$("grid").parentElement,"grid stock-slice-note");
expandedGrid.after(sliceGrid);sliceGrid.hidden=true;
sliceGrid.setAttribute("role","group");
sliceGrid.setAttribute("aria-label","Slice Note pads");
const sliceKeys=[],sliceSteps=[],heldSlices=new Map(),sliceHeldAudio=new Map();
let sliceEpoch=0,sliceSelected=-1,liveSliceTake=null;
function cancelLiveSliceTake(){
 const take=liveSliceTake;
 liveSliceTake=null;
 if(!take?.source)return;
 clearTimeout(take.finishTimer);
 take.source.onended=null;take.source.stop();take.source.disconnect();take.gain.disconnect();
}
let sliceRecordArmed=false;
const sliceRecordPresses=new Map();
function disarmSliceRecord(){sliceRecordArmed=false;sliceRecordPresses.clear();}
function sliceRecordAvailable(){
 return view==="SliceNote"&&!sliceGrid.hidden&&!mixer.open&&!cardBusy&&stockSliceAvailable();
}
function toggleSliceRecord(){
 if(!sliceRecordAvailable())return;
 if(sliceRecordArmed)disarmSliceRecord();
 else sliceRecordArmed=true;
 render();
}
function startSliceRecord(index,velocity){
 if(!sliceRecordArmed||!sliceRecordAvailable()||clock===null||sections?.live==="Fill"||!rig.ctx)return;
 const lane=tr,track=tracks[lane],ctx=rig.ctx,now=ctx.currentTime;
 const audible=ctx.getOutputTimestamp?.().contextTime;
 const heard=Number.isFinite(audible)&&audible>0&&audible<=now?audible:now;
 const col=drumPadStepClock.columnAt(lane,heard);
 const {start,end}=stockRange(lane);
 if(col===undefined||col<start||col>end)return;
 return {lane,track,col,sound:track.sound,slice:{index,count:stockSliceCount(track)},velocity};
}
function finishSliceRecord(press){
 if(!press||!sliceRecordArmed||!sliceRecordAvailable()||clock===null||sections?.live==="Fill")return;
 const {lane,track,col,sound,slice,velocity}=press;
 if(tr!==lane||tracks[lane]!==track||track.sound!==sound||stockSliceCount(track)!==slice.count)return;
 const {start,end}=stockRange(lane);
 if(col<start||col>end)return;
 const n=lane*stride+col,hit=editorStep(n);
 if(hit.on&&hit.velocity===velocity&&hit.sampleSlice?.index===slice.index&&hit.sampleSlice.count===slice.count)return;
 writeEditorStep(n,hit.on?{...hit,velocity,sampleSlice:slice}:{...writeDrumRecordTap(hit,velocity,0),sampleSlice:slice});
 dirty();render();
}
function cancelSliceNote(){cancelStockNoteAudio(sliceHeldAudio);sliceEpoch++;sliceSelected=-1;heldSlices.clear();disarmSliceRecord();cancelLiveSliceTake();}
function validLiveSliceTake(take){
 return view==="LiveSlicePoints"&&liveSliceTake===take&&!sliceGrid.hidden&&
   clock===null&&!starting&&!cardBusy&&stockSliceAvailable()&&tr===take.lane&&
   tracks[tr]===take.track&&take.track.sound===take.sound&&stockSliceCount(take.track)===take.count;
}
async function tapLiveSlice(index,eventAt){
 if(view!=="LiveSlicePoints"||sliceGrid.hidden||clock!==null||starting||cardBusy)return;
 const take=liveSliceTake;
 if(take){
   if(!take.source||!validLiveSliceTake(take))return;
   const offset=liveSliceOffset(rig.ctx,take.at,eventAt,take.source.buffer.duration);
   if(recordLiveSliceMark(take.marks,index,offset,take.count))paintSliceNote(false);
   return;
 }
 const track=tracks[tr],count=stockSliceCount(track);
 const next={lane:tr,track,count,sound:track.sound,marks:[]};
 if(!recordLiveSliceMark(next.marks,index,0,count))return;
 liveSliceTake=next;paintSliceNote(false);
 try{
   await enable();
   if(!validLiveSliceTake(next))return;
   const ctx=rig.ctx,buffer=rig.drums[next.sound];
   if(!buffer?.duration)throw Error("sample unavailable");
   const source=ctx.createBufferSource(),gain=ctx.createGain();
   source.buffer=buffer;source.connect(gain);gain.gain.value=.75;gain.connect(rig.output);
   next.source=source;next.gain=gain;next.at=ctx.currentTime+.02;
   const finish=()=>{
     if(!validLiveSliceTake(next)){if(liveSliceTake===next)cancelLiveSliceTake();return;}
     source.disconnect();gain.disconnect();next.source=null;
     liveSliceTake=null;view="SliceNote";
     const trims=liveSliceTrims(next.marks);
     if(trims.length){
       const map={...next.track.sampleSliceTrims};
       for(const [pad,trim] of trims)map[sliceTrimKey(next.sound,next.count,pad)]=trim;
       next.track.sampleSliceTrims=map;sliceSelected=next.marks[0].index;
       dirty();msg(trims.length+" slices marked · save to keep them");
     }else msg("No new slice points · previous cuts unchanged");
     render();
   };
   // onended belongs to the render clock; let the audible tail reach the player.
   source.onended=()=>{next.finishTimer=setTimeout(finish,(ctx.outputLatency??0)*1000);};
   source.start(next.at);paintSliceNote(false);
 }catch(error){
   if(liveSliceTake!==next)return;
   cancelLiveSliceTake();render();msg("Could not play sample · "+error.message);
 }
}
function editSliceStep(i){
 if(sliceGrid.hidden||cardBusy||sliceSteps[i].disabled)return;
 const col=Math.floor(page/2)*16+i,n=tr*stride+col;
 // A held slice plus a step is manual programming, not a second live hit.
 if(heldSlices.size)sliceRecordPresses.clear();
 if(handleStepModifiers(n,tr))return;
 const hit=editorStep(n),held=[...heldSlices.values()].at(-1);
 const next={...hit,on:!hit.on||held!==undefined};
 if(next.on){
   next.sampleSlice={index:held??Math.max(0,sliceSelected),count:stockSliceCount(tracks[tr])};
   if(!hit.on)delete next.muted;
   growDemoPattern(n);
 }else{
   delete next.sampleSlice;delete next.muted;
 }
 writeEditorStep(n,next);selected=n;dirty();render();
}
for(let i=0;i<32;i++){
 const key=el("button",sliceGrid,"pad");
 key.type="button";key.dataset.pad=i+1;
 if(i<16){
   key.dataset.sliceStep=i;key.onclick=()=>editSliceStep(i);
   sliceSteps.push(key);continue;
 }
 const index=i-16;
 key.dataset.slice=index;key.textContent=index+1;
 key.setAttribute("aria-label","Slice "+(index+1));
 sliceKeys.push(key);
 function play(pressure,owner){
   if(sliceGrid.hidden||key.disabled||clearHeld||clearNext||duplicateHeld||duplicateArmed)return;
   const lane=tr,track=tracks[lane],sound=track.sound,count=stockSliceCount(track),epoch=sliceEpoch;
   const velocity=stockFixedVelocity?96:pressure>0?clamp(Math.round(pressure*127),1,127):127;
   const capture=startSliceRecord(index,velocity);
   if(owner!==undefined&&capture)sliceRecordPresses.set(owner,capture);
   const playback={slice:slicePlayback(track,sound,{index,count})};
   if(sliceSelected!==index)cancelDials();
   sliceSelected=index;
   paintSliceNote(false);dials[1].paint();dials[2].paint();
   playStockNoteAudio(sliceHeldAudio,owner??null,track,lane,velocity,undefined,
     ()=>epoch===sliceEpoch&&!sliceGrid.hidden&&view==="SliceNote"&&lane===tr&&track.sound===sound,playback);
   if(owner===undefined)finishSliceRecord(capture);
 }
 bindLiveDrumHold(key,(owner,pressure,eventAt)=>{
   if(sliceGrid.hidden||key.disabled)return;
   if(view==="LiveSlicePoints"){tapLiveSlice(index,eventAt);return;}
   if(clearHeld||clearNext||duplicateHeld||duplicateArmed)return;
   heldSlices.set(owner,index);play(pressure,owner);
 },(owner,cancelled)=>{
   heldSlices.delete(owner);releaseStockNoteAudio(sliceHeldAudio,owner);
   const capture=sliceRecordPresses.get(owner);sliceRecordPresses.delete(owner);
   if(!cancelled)finishSliceRecord(capture);
 });
 key.onclick=e=>{if(e.detail===0){if(view==="LiveSlicePoints")tapLiveSlice(index,e.timeStamp);else play(0);}};
}
function paintSliceNote(covered){
 const live=view==="LiveSlicePoints";
 sliceGrid.hidden=(!live&&view!=="SliceNote")||Boolean(covered);
 if(sliceGrid.hidden){cancelStockNoteAudio(sliceHeldAudio);heldSlices.clear();disarmSliceRecord();cancelLiveSliceTake();return;}
 if(live)cancelStockNoteAudio(sliceHeldAudio);
 if(live||!sliceRecordAvailable())disarmSliceRecord();
 if(!live){
   const record=$("recordOrgan");
   record.disabled=!sliceRecordAvailable();
   record.setAttribute("aria-pressed",String(sliceRecordArmed));
   record.setAttribute("aria-label",sliceRecordArmed?"Disarm Slice Note recording":"Arm Slice Note recording");
 }
 sliceGrid.dataset.liveSlice=String(live);
 sliceGrid.setAttribute("aria-label",live?"Live Slice Points":"Slice Note pads");
 if(liveSliceTake&&!validLiveSliceTake(liveSliceTake))cancelLiveSliceTake();
 const track=tracks[tr],count=stockSliceCount(track),base=Math.floor(page/2)*16;
 if(sliceSelected>=count)sliceSelected=-1;
 sliceSteps.forEach((key,i)=>{
   const step=steps[tr*stride+base+i],slice=step.on?step.sampleSlice:null;
   key.disabled=live||cardBusy||base+i>=(track.stockStepLength??32);
   key.textContent=slice?String(slice.index+1):"";
   key.setAttribute("aria-pressed",String(step.on));
   key.style.setProperty("--ink",track.color);
   key.dataset.hit=String(step.on&&!step.muted);
   key.dataset.cursor=String(laneCursor(tr)===base+i);
   key.dataset.copy=String(!live&&duplicateSource?.index===tr*stride+base+i);
   key.setAttribute("aria-label","Step "+(base+i+1)+(slice?" · Slice "+(slice.index+1)+" of "+slice.count:""));
 });
 sliceKeys.forEach((key,i)=>{
   const mark=live?liveSliceTake?.marks.find(item=>item.index===i):undefined;
   const active=live?mark===liveSliceTake?.marks.at(-1)&&!!mark:i===Math.max(0,sliceSelected);
   key.disabled=i>=count||Boolean(live&&(mark||cardBusy||clock!==null||starting));
   if(live&&i<count)key.dataset.liveMarker=active?"active":mark?"marked":"ready";
   else delete key.dataset.liveMarker;
   key.style.setProperty("--ink",track.color);
   key.setAttribute("aria-pressed",String(active));
 });
 $("viewInfo").textContent=live?"Track "+(tr+1)+" · Live Slice Points · "+
   (liveSliceTake?.source?"Tap another pad to cut":liveSliceTake?"Preparing sample…":"Tap a gold pad to start · Esc cancels"):
   "Track "+(tr+1)+" · Slice Note · "+count+" slices · "+
   (sliceRecordArmed?(clock===null?"Armed · Press Play":"Recording slices"):"Tap steps to place a slice");
}
const stockStepPageAvailable=()=>stockStepEditAvailable()&&!mixer.open&&!cuePads?.active()&&!packPicker?.active()&&
 (view==="Steps"||view==="StockSample"||view==="KeyboardNote"||view==="SliceNote"||inStockStepEditor());
const stockStepGrid=document.createElement("div");
stockStepGrid.className="grid stock-probability";stockStepGrid.hidden=true;
stockStepGrid.setAttribute("role","group");
$("grid").after(stockStepGrid);
const stockStepPageBase=()=>Math.floor(page/2)*16;
const stockStepPads=[],stockStepControls=[];
const sampleModeGrid=el("div",$("grid").parentElement,"grid stock-probability");
stockStepGrid.after(sampleModeGrid);sampleModeGrid.hidden=true;
sampleModeGrid.setAttribute("role","group");
sampleModeGrid.setAttribute("aria-label","Sample Playback Mode");
const sampleModePads=[],sampleSliceCountPads=[],sampleNoteModePads=[],beatMatchPads=[];
let sampleReversePad,sampleChokePad;
for(let i=0;i<32;i++){
 const mode=stockSampleModes[i-24],p=el("button",sampleModeGrid,"pad");
 p.type="button";p.disabled=!mode&&i!==27&&i!==28;
 if(i<2){
   const direction=i===0?"shorter":"longer";
   beatMatchPads.push({p,direction});p.dataset.pad=i+1;p.dataset.beatMatch=direction;
   p.textContent=i===0?"Match −":"Match +";p.setAttribute("aria-label","Beat Match "+direction);
   p.onclick=()=>{
     if(sampleModeGrid.hidden||cardBusy)return;
     const track=tracks[tr],match=matchesForTrack(track)[direction];
     if(!match)return;
     track.sampleBeatMatch={...match,sound:track.sound};dirty();render();
   };
   continue;
 }
 if(i>=21&&i<=23){
   const count=stockSliceCounts[i-21];
   sampleSliceCountPads.push(p);
   p.textContent=count+" slices";p.dataset.pad=i+1;p.dataset.sliceCount=count;
   p.hidden=true;
   p.onclick=()=>{
     const track=tracks[tr];
     if(sampleModeGrid.hidden||cardBusy||!stockSliceMode(track)||stockSliceCount(track)===count)return;
     if(count===16)delete track.sampleSliceCount;else track.sampleSliceCount=count;
     dirty();render();
   };
   continue;
 }
 if(i===30||i===31){
   const slice=i===31;
   sampleNoteModePads.push(p);p.disabled=false;
   p.textContent=slice?"Slice":"Keyboard";p.dataset.pad=i+1;p.dataset.noteMode="";
   p.onclick=()=>{
     const track=tracks[tr];
     if(sampleModeGrid.hidden||cardBusy||stockSliceMode(track)===slice)return;
     if(slice)track.sampleNoteMode="slice";else delete track.sampleNoteMode;
     dirty();render();
   };
   continue;
 }
 if(i===27){
   sampleReversePad=p;
   p.textContent="Reverse";p.dataset.pad=28;p.dataset.sampleReverse="";
   p.onclick=()=>{
     if(sampleModeGrid.hidden)return;
     if(tracks[tr].sampleReverse)delete tracks[tr].sampleReverse;
     else tracks[tr].sampleReverse=true;
     dirty();render();
   };
   continue;
 }
 if(i===28){
   sampleChokePad=p;
   p.textContent="Choke";p.dataset.pad=29;p.dataset.sampleChoke="";
   p.onclick=()=>{
     if(sampleModeGrid.hidden||cardBusy)return;
     if(tracks[tr].sampleChoke)delete tracks[tr].sampleChoke;
     else tracks[tr].sampleChoke=true;
     dirty();render();
   };
   continue;
 }
 if(!mode){p.setAttribute("aria-hidden","true");continue;}
 p.textContent=["One Shot","Gated","Loop"][i-24];
 p.dataset.pad=i+1;
 sampleModePads.push(p);
 p.onclick=()=>{
   if(sampleModeGrid.hidden)return;
   const lane=tracks[tr];
   if((lane.sampleMode??"one-shot")===mode)return;
   if(mode==="one-shot")delete lane.sampleMode;else lane.sampleMode=mode;
   dirty();render();
 };
}
function paintStockSampleMode(covered){
 sampleModeGrid.hidden=view!=="SampleMode"||Boolean(covered);
 if(sampleModeGrid.hidden)return;
 const lane=tracks[tr],options=matchesForTrack(lane),active=activeBeatMatch(lane);
 for(const {p,direction} of beatMatchPads){
   const match=options[direction],chosen=active?.direction===direction;
   p.disabled=cardBusy||!match;
   p.setAttribute("aria-pressed",String(chosen));
   p.title=chosen?active.steps+" steps at "+active.bpm+" BPM":match?match.steps+" steps":"No available tempo division";
 }
 sampleModePads.forEach((p,i)=>{
   p.style.setProperty("--ink",lane.color);
   p.setAttribute("aria-pressed",String((lane.sampleMode??"one-shot")===stockSampleModes[i]));
 });
 sampleReversePad.setAttribute("aria-pressed",String(lane.sampleReverse===true));
 sampleChokePad.setAttribute("aria-pressed",String(lane.sampleChoke===true));
 const slice=stockSliceMode(lane);
 sampleNoteModePads.forEach((p,i)=>p.setAttribute("aria-pressed",String(Boolean(i)===slice)));
 sampleSliceCountPads.forEach((p,i)=>{
   p.hidden=!slice;p.disabled=!slice;
   p.setAttribute("aria-pressed",String(stockSliceCount(lane)===stockSliceCounts[i]));
 });
 $("viewInfo").textContent="Track "+(tr+1)+" · Sample Playback Mode"+(lane.sampleReverse?" · Reverse":"")+(lane.sampleChoke?" · Choke":"")+(slice?" · "+stockSliceCount(lane)+" slices":"");
}
const stockVelocityLevel=i=>Math.min((i+1)*8,127);
function editStepVelocity(value){
 if(view!=="Velocity"||!stockStepEditAvailable()||stockStepGrid.hidden)return;
 const n=clock!==null?stockStepPress?.n:selected;
 if(n===undefined){msg("Hold a step to set its velocity during playback.");return;}
 const hit=editorStep(n);
 if(!hit.on&&stockStepPress?.n!==n){msg("Hold an empty step to add a hit.");return;}
 if(hit.on&&hit.velocity===value)return;
 if(!hit.on)growDemoPattern(n);
 writeEditorStep(n,{...hit,on:true,velocity:value});dirty();render();
}
function editGate(length){
 if(view!=="Gate"||!stockStepEditAvailable()||stockStepGrid.hidden)return;
 const n=clock!==null?stockStepPress?.n:selected;
 if(n===undefined){msg("Hold a step to set its gate during playback.");return;}
 const hit=editorStep(n);
 if(!hit.on||gateLength(hit)===length)return;
 const next={...hit};
 if(length===1)delete next.gate;else next.gate=length;
 writeEditorStep(n,next);dirty();render();
}
function editProbability(level){
 if(view!=="Probability"||!stockStepEditAvailable()||stockStepGrid.hidden)return;
 const n=clock!==null?stockStepPress?.n:selected;
 if(n===undefined){msg("Hold a step to set its probability during playback.");return;}
 const hit=editorStep(n);
 if(probabilityLevel(hit)!==level){
   const next={...hit};
   if(level===8)delete next.probability;else next.probability=level;
   writeEditorStep(n,next);dirty();
 }
 render();
}
function editMicroStep(slot){
 if(view!=="MicroStep"||!stockStepEditAvailable()||stockStepGrid.hidden||slot<0||slot>=6)return;
 const hit=editorStep(selected),mask=microStepMask(hit)^(1<<slot),next={...hit,on:mask!==0};
 if(mask){
   next.microSteps=mask;
   growDemoPattern(selected);
 }else delete next.microSteps;
 writeEditorStep(selected,next);dirty();render();
}
// Muted stock lanes silence sequenced attacks, not the performance pads in
// these three editors. Use the same saved sample/pitch/slice/gate as playback,
// without passing through the probability roll or scheduling another lane.
const mutedStepPerformance=()=>stockMixerPersistence()&&tracks[tr].mute&&
 ["Velocity","Gate","Probability"].includes(view);
function stockHitPlayback(track,hit,sound,gateSeconds){
 const mode=track.sampleMode,reverse=track.sampleReverse===true,choke=track.sampleChoke===true;
 const sliced=stockSliceMode(track),slice=sliced&&hit.sampleSlice?slicePlayback(track,sound,hit.sampleSlice):undefined;
 const semitones=sliced?undefined:hit.samplePitch;
 return mode||reverse||choke||slice||semitones!==undefined?{mode,reverse,...(choke?{choke}:{}),
   ...(semitones!==undefined?{semitones}:{}),...(slice?{slice}:{}),gateSeconds}:undefined;
}
// A held stock Note step and a muted editor step should sound the same as
// their saved first traversal, including inherited sparse automation.
function stockStepPreviewData(n){
 const lane=Math.floor(n/stride),track=tracks[lane],hit=editorStep(n);
 const sound=stockStepSound(lane,hit),velocity=hit.velocity,points=stockEditorPoints(n),macro=stockMacroAt(track.macro,points);
 const duration=15/bpm()*(rhythmSyncUnits[stockPlayingRates?.[lane]??track.stockSyncRate??rhythmDefaultSyncRate]/rhythmUnitsPerStep);
 const mixerPoints=stockPreviewMixerPoints(c=>editorStep(lane*stride+c),n%stride,stockRange(lane),
   stockPlayingOrders?.[lane]??track.stockPlayOrder??"forward");
 const samplePlayback=stockAutomationPlayback(stockHitPlayback(track,hit,sound,duration*gateLength(hit)),points);
 const playback=Object.keys(mixerPoints).length?{...samplePlayback,previewMix:stockMixerAudioPoint(mixerPoints)}:samplePlayback;
 return {sound,velocity,macro,playback};
}
function auditionMutedStep(n){
 const hit=editorStep(n);
 if(!hit.on||hit.muted)return;
 const lane=tr,track=tracks[lane],epoch=stockStepPreviewEpoch,editor=view;
 const {sound,velocity,macro,playback}=stockStepPreviewData(n);
 enable().then(()=>{
   if(epoch===stockStepPreviewEpoch&&view===editor&&tr===lane&&tracks[lane]===track&&mutedStepPerformance()&&!stockStepGrid.hidden)
     rig.drum(sound,velocity,rig.ctx.currentTime,macro,lane,playback);
 }).catch(()=>msg("Audio unavailable"));
}
const stockStepModifierEditor=()=>inStockStepEditor()&&view!=="PatternSettings"&&!stockStepGrid.hidden;
const stepModifierActive=()=>clearHeld||clearNext||duplicateHeld||duplicateArmed;
function selectStockStep(i,owner,shift=false){
 if(!inStockStepEditor()||stockStepGrid.hidden||cardBusy)return;
 const col=stockStepPageBase()+i,n=tr*stride+col;
 if(view==="PatternSettings"){
   // Bounds are not step triggers: a held step modifier may not change them.
   if(stepModifierActive()||col>=Math.min(32,stockLength(tr)))return;
   const {start,end}=stockRange(tr),track=tracks[tr],startMode=shiftHeld()||shift;
   if(startMode?col>end:col<start){msg("Pattern start must be on or before the end.");return;}
   // Replace both values when the hidden 32-step bounds would conflict.
   if(startMode){
     if(track.stockEnd!==undefined&&track.stockEnd<col)track.stockEnd=end;
     track.stockStart=col;
   }else{
     if(track.stockStart!==undefined&&track.stockStart>col)track.stockStart=start;
     track.stockEnd=col;
   }
   dirty();render();return;
 }
 if(handleStepModifiers(n,tr))return;
 // Trigger independently of the editor hold owner: another held pad does not
 // prevent a second manual hit. Selection/edit ownership remains unchanged.
 const manual=mutedStepPerformance();
 if(manual&&!cardBusy&&!stockMacroRecordArmed)auditionMutedStep(n);
 // Latch the step while stopped, but require a held pad to edit during play.
 if(owner!==null){
   if(stockStepPress&&stockStepPress.owner!==owner)return;
   stockStepPress={n,owner};
 }
 selected=n;page=Math.floor(col/8);render();
 if(stockMacroRecordArmed&&stockAutomationEditor()&&owner!==null&&editorStep(n).on){
   const lane=tr,track=tracks[lane],{sound,velocity,macro,playback}=stockStepPreviewData(n);
   const epoch=stockStepPreviewEpoch;
   enable().then(()=>{
     if(stockMacroRecordArmed&&stockAutomationEditor()&&stockStepPress?.n===n&&epoch===stockStepPreviewEpoch&&
        tr===lane&&tracks[lane]===track)
       rig.drum(sound,velocity,rig.ctx.currentTime,macro,lane,playback);
   }).catch(()=>msg("Audio unavailable"));
 }else if(!manual&&view==="Velocity"&&clock===null&&editorStep(n).on){
   const lane=tr,track=tracks[lane],epoch=stockStepPreviewEpoch;
   enable().then(()=>{
     if(view==="Velocity"&&selected===n&&clock===null&&tr===lane&&tracks[lane]===track&&epoch===stockStepPreviewEpoch){
       const {sound,velocity,macro,playback}=stockStepPreviewData(n);
       rig.drum(sound,velocity,rig.ctx.currentTime,macro,lane,playback);
     }
   }).catch(()=>msg("Audio unavailable"));
 }
}
function releaseStockStep(i,owner){
 if(stockStepPress?.owner===owner&&stockStepPress.n%16===i){
   stockStepPress=null;if(view==="Velocity"||stockMacroRecordArmed)render();
 }
}
for(let i=0;i<32;i++){
 const p=el("button",stockStepGrid,"pad");
 p.type="button";
 if(i<16){
   stockStepPads.push(p);
   p.onpointerdown=e=>{
     if(e.button!==0)return;
     p.setPointerCapture(e.pointerId);selectStockStep(i,e.pointerId,e.shiftKey);
   };
   p.onpointerup=p.onpointercancel=p.onlostpointercapture=e=>releaseStockStep(i,e.pointerId);
   p.onkeydown=e=>{
     if(["Space","Enter"].includes(e.code)){
       e.preventDefault();if(!e.repeat)selectStockStep(i,e.code,e.shiftKey);
     }else if(view==="Probability"&&(e.key==="ArrowUp"||e.key==="ArrowDown")&&stockStepPress?.n===selected){
       e.preventDefault();editProbability(clamp(probabilityLevel(editorStep(selected))+(e.key==="ArrowUp"?1:-1),1,8));
     }
   };
   p.onkeyup=e=>releaseStockStep(i,e.code);
   p.onblur=()=>{if(stockStepPress?.n%16===i)releaseStockStep(i,stockStepPress.owner);};
   p.onclick=e=>{if(e.detail===0)selectStockStep(i,null,e.shiftKey);};
 }else{
   const slot=i-16;
   stockStepControls.push(p);
   // A simultaneous pointer press must not blur a keyboard-held step.
   p.onpointerdown=e=>{if(stockStepPress)e.preventDefault();};
   p.onclick=()=>{
     if(stepModifierActive())return; // only the upper step pads accept a step modifier
     return view==="PatternSettings"?editStockPlayOrder(slot):view==="Velocity"?editStepVelocity(stockVelocityLevel(slot)):view==="Gate"?editGate(slot+1):view==="MicroStep"?editMicroStep(slot):editProbability(slot+1);
   };
 }
}
function editStockPlayOrder(slot){
 if(view!=="PatternSettings"||stockStepGrid.hidden||cardBusy)return;
 const track=tracks[tr];
 if(slot<rhythmSyncLabels.length){
   if((track.stockSyncRate??rhythmDefaultSyncRate)!==slot){track.stockSyncRate=slot;dirty();render();}
   return;
 }
 const order=rhythmPlayOrderKeys[slot-12];
 if(!order)return;
 if((track.stockPlayOrder??"forward")===order)return;
 track.stockPlayOrder=order;dirty();render();
}
function paintStockStepEditor(covered){
 stockStepGrid.hidden=!inStockStepEditor()||Boolean(covered);
 if(stockStepGrid.hidden)return;
 if(stockAutomationEditor()){
   const record=$("recordOrgan");record.disabled=cardBusy;record.setAttribute("aria-label",stockMacroRecordArmed?"Disarm Macro automation":"Arm Macro automation");record.setAttribute("aria-pressed",String(stockMacroRecordArmed));
 }
 const pattern=view==="PatternSettings",showStart=pattern&&shiftHeld(),{start,end}=stockRange(tr);
 const micro=view==="MicroStep",gate=view==="Gate",velocity=view==="Velocity",hit=editorStep(selected);
 stockStepGrid.setAttribute("aria-label",pattern?"Pattern Settings":velocity?"Step Velocity":gate?"Step Gate":micro?"Micro Step":"Step Probability");
 const lane=tracks[tr],base=stockStepPageBase(),level=probabilityLevel(hit),mask=microStepMask(hit),manual=mutedStepPerformance();
 stockStepPads.forEach((p,i)=>{
   const n=tr*stride+base+i,hit=editorStep(n),label="Step "+(base+i+1);
   const playable=manual&&hit.on&&!hit.muted,copying=!pattern&&duplicateSource?.index===n;
   p.title=label+(playable?" · Play muted track hit":"")+(copying?" · Copy source":"");p.setAttribute("aria-label",label);p.textContent=String(base+i+1);
   if(playable)p.dataset.manualStep="true";else delete p.dataset.manualStep;
   p.dataset.copy=String(copying);
   p.style.outline=copying?"2px solid #8ce5a6":"";
   p.style.outlineOffset=copying?"2px":"";
   const description=[playable?"Manual hit; track sequencer muted":"",copying?"Copy source":""].filter(Boolean).join("; ");
   if(description)p.setAttribute("aria-description",description);else p.removeAttribute("aria-description");
   p.style.setProperty("--ink",lane.color);
   p.classList.toggle("on",hit.on);
   p.classList.toggle("head",laneCursor(tr)===base+i);
   p.classList.toggle("velocity-held",velocity&&stockStepPress?.n===n);
   if(hit.stockMacroAutomation)p.dataset.stockMacroPoint="true";else delete p.dataset.stockMacroPoint;
   p.disabled=pattern&&base+i>=Math.min(32,stockLength(tr));
   if(pattern){
     const bound=showStart?start:end;
     if(base+i===bound)p.dataset.patternBound=showStart?"start":"end";else delete p.dataset.patternBound;
     if(base+i<start||base+i>end)p.dataset.patternOutside=hit.on?"hit":"empty";else delete p.dataset.patternOutside;
     p.setAttribute("aria-pressed",String(base+i===bound));
   }else{
     delete p.dataset.patternBound;delete p.dataset.patternOutside;
     p.setAttribute("aria-pressed",String(n===selected));
   }
 });
 const requestedOrder=lane.stockPlayOrder??"forward";
 const activeOrder=clock!==null?stockPlayingOrders?.[tr]??requestedOrder:requestedOrder;
 stockStepControls.forEach((p,i)=>{
   delete p.dataset.gateLit;delete p.dataset.microLit;delete p.dataset.probabilityLit;delete p.dataset.velocityLit;
   if(pattern&&i<rhythmSyncLabels.length){
     const requested=lane.stockSyncRate??rhythmDefaultSyncRate;
     const active=clock!==null?stockPlayingRates?.[tr]??requested:requested;
     const label=rhythmSyncLabels[i],state=i===active?"active":i===requested?"queued":"idle";
     p.disabled=false;p.removeAttribute("aria-hidden");delete p.dataset.playOrder;
     p.dataset.syncRate=state;p.setAttribute("aria-label",label);
     p.setAttribute("aria-pressed",String(state==="active"));
     p.textContent=label;p.title=label+(state==="queued"?" · Next cycle":"");return;
   }
   delete p.dataset.syncRate;
   const order=pattern?rhythmPlayOrderKeys[i-12]:null;
   if(order){
     const label=rhythmPlayOrders[i-12],state=order===activeOrder?"active":order===requestedOrder?"queued":"idle";
     p.disabled=false;p.removeAttribute("aria-hidden");
     p.dataset.playOrder=state;
     p.setAttribute("aria-label",label);p.setAttribute("aria-pressed",String(state==="active"));
     p.textContent=["FWD","REV","PING","RAND"][i-12];p.title=label+(state==="queued"?" · Next cycle":"");
     return;
   }
   delete p.dataset.playOrder;
   p.disabled=pattern||!velocity&&(gate?!hit.on:i>=(micro?6:8));
   const lit=gate?hit.on&&i<gateLength(hit):Boolean(mask&(1<<i));
   const value=stockVelocityLevel(i);
   const label=velocity?"Velocity "+value:gate?"Gate "+(i+1)+(i===0?" step":" steps"):micro?"Micro step "+(i+1):String((i+1)*12.5)+"%";
   p.style.setProperty("--ink",p.disabled?"#343739":lane.color);
   if(velocity){
     p.dataset.velocityLit=!hit.on||hit.velocity<=i*8?"off":hit.velocity<value?"partial":"full";
   }else if(gate){
     p.dataset.gateLit=String(lit);
   }else if(micro){
     if(!p.disabled)p.dataset.microLit=String(lit);
   }else if(!p.disabled){
     p.dataset.probabilityLit=String(i<level);
   }
   if(p.disabled&&!gate)p.setAttribute("aria-hidden","true");else p.removeAttribute("aria-hidden");
   p.setAttribute("aria-pressed",String(!p.disabled&&(velocity?hit.on&&hit.velocity===value:gate?i+1===gateLength(hit):micro?lit:i+1===level)));
   p.setAttribute("aria-label",p.disabled&&!gate?"Unused":label);
   p.textContent=p.disabled&&!gate?"":velocity?String(value):gate||micro?String(i+1):label;
   p.title=p.disabled&&!gate?"":label;
 });
 if(pattern){
   $("viewInfo").textContent=`Track ${tr+1} · Steps ${start+1}–${end+1} · ${showStart?"Set start":"Set end · Shift sets start"}`;
   return;
 }
 const microSlots=Array.from({length:6},(_,i)=>mask&(1<<i)?i+1:null).filter(Boolean);
 $("viewInfo").textContent="Track "+(tr+1)+" · Step "+(selected%stride+1)+" · "+(velocity?"Velocity "+(hit.on?hit.velocity:"—"):gate?"Gate "+(hit.on?gateLength(hit):"—"):micro?"Micro Step "+(microSlots.join(", ")||"none"):"Probability "+(level*12.5)+"%")+(manual?" · Track muted · Tap hits to play":"");
}
for(const name of Object.keys(menus))$(name).onclick=()=>openPage(name);
$("fxRackPage").onclick=()=>openPage("fxrack");
const updateFxRack=fn=>{rig.setFxRack(fn);dirty();render();};
function heldFxStep(){
 if(gesture.size!==1)return null;
 const [g]=gesture.values();
 if(!g.held&&performance.now()-g.since<350)return null;
 const held={track:Math.floor(g.n/stride),step:g.n%stride};
 fxLockSession.holdStep(held.track,held.step);
 return held;
}
function applyFxSettingsAt(settings,at=rig.ctx?.currentTime??0){
 rig.chorus?.set(settings.chorus);
 if(rig.tapeNode&&rig.ctx){
  for(const [k,v] of Object.entries(settings.tape)){
   rig.tapeNode.parameters.get(k)?.setTargetAtTime(v,at,.012);
  }
 }
}
function updateFxRackParam(param,value){
 const held=heldFxStep();
 if(held){
  try{
   const res=fxLockSession.editParam(rig.fxRack,param,value);
   applyFxSettingsAt(fxLocks.resolveStepSettings(rig.fxRack,res.track,res.step));
   dirty();render();
   msg(`Locked ${rig.fxRack.extendedView().label} ${param} = ${res.value} on Track ${res.track+1} step ${res.step+1}`);
  }catch(error){msg(error.message);}
  return;
 }
 updateFxRack(r=>r.setParam(param,value));
}
const clearStepFxLockBtn=el("button",$("fxRackControls"),"","Clear step FX lock");
clearStepFxLockBtn.id="fxRackClearLock";clearStepFxLockBtn.type="button";clearStepFxLockBtn.hidden=true;
clearStepFxLockBtn.onclick=()=>{
 const target=heldFxStep()??{track:selectedTrack(),step:selected%stride};
 if(fxLocks.clearLock(target.track,target.step,rig.fxRack.effect)){
  rig.applyFxRack();dirty();render();
  msg(`Cleared FX lock on Track ${target.track+1} step ${target.step+1}`);
 }
};
$("fxRackSelect").onchange=e=>updateFxRack(r=>r.select(e.target.value));
$("fxRackBypass").onclick=()=>updateFxRack(r=>r.setBypass(!r.bypass));
$("fxRackDry").onclick=()=>updateFxRack(r=>r.returnToDry());
$("fxRackMix").oninput=e=>updateFxRackParam("mix",Number(e.target.value));
$("fxRackChorusMode").onchange=e=>updateFxRackParam("mode",Number(e.target.value));
$("fxRackChorusTone").oninput=e=>updateFxRackParam("tone",Number(e.target.value));
$("fxRackTapeDrive").oninput=e=>updateFxRackParam("drive",Number(e.target.value));
$("fxRackTapeWow").oninput=e=>updateFxRackParam("wow",Number(e.target.value));
$("fxRackTapeFlutter").oninput=e=>updateFxRackParam("flutter",Number(e.target.value));
$("chorusOn").onclick=()=>updateChorus({on:!chorus.on});
$("chorusMode").onchange=()=>updateChorus({mode:Number($("chorusMode").value)});
$("chorusTone").oninput=()=>updateChorus({tone:Number($("chorusTone").value)});
$("scan").oninput=()=>{updateScan(Number($("scan").value));};
$("organStops").replaceChildren(...registrations.map((name,i)=>new Option(name,String(i))));
$("organStops").onchange=e=>updateOrgan({stops:Number(e.target.value)});
$("padRec").onclick=toggleRecord;
$("recordOrgan").onclick=e=>{
 if(stockMixerRecordAvailable())toggleStockMixerRecord();
 else if(stockGridFxControls())return;
 else if(stockAutomationEditor()){
   if(cardBusy)return;
   cancelDials();if(stockMacroRecordArmed)disarmStockMacro();else stockMacroRecordArmed=true;render();
   msg(stockMacroRecordArmed?"Macro automation armed · Hold a programmed step or turn macros during Play":"Macro automation disarmed");
 }else if(view==="DrumPads")toggleDrumPadRecord(shiftHeld()||e.shiftKey);
 else if(view==="StockSample")toggleSampleFlipRecord(shiftHeld()||e.shiftKey);
 else if(view==="KeyboardNote"||view==="ExpandedNote")toggleKeyboardRecord(shiftHeld()||e.shiftKey);else toggleRecord();
};
$("organRec").onclick=toggleOrganRec;
$("organUndo").onclick=()=>{
 if(organArmed||clock!==null||!organLoop.undoLastPass())return;
 dirty();render();msg("Undid the last Organ take");
};
$("organChord").onchange=e=>{
 const root=Number(e.target.value);
 if(chordHeld)chordNotes.forEach(note=>panelArp.lift("audition-"+note));
 chordNotes=[root,root+4,root+7];
 if(chordHeld && rig.organ)chordNotes.forEach(note=>panelArp.press("audition-"+note,note));
};
$("organRotor").oninput=e=>updateOrgan({speed:Number(e.target.value)});
$("stepPage").onclick=()=>openPage("step");
function switchRoll(index){
 rollOpen=true;setLabEngine(index);openPage("engines");
}
$("viewRingsRoll").onclick=()=>switchRoll(ringsIndex);
$("viewOrganRoll").onclick=()=>switchRoll(organIndex);
$("ringsRec").onclick=toggleOrganRec;
$("ringsUndo").onclick=()=>{
 if(!starting&&clock===null&&rings.undo())msg("Undid the last Rings take");
};
$("ringsRollPlay").onclick=()=>togglePlay();
$("openOrganRoll").onclick=showOrganRoll;
$("closeOrganRoll").onclick=()=>{rollOpen=false;render();$("openOrganRoll").focus();};
$("organRollPlay").onclick=$("organPlay").onclick=()=>togglePlay();
$("organAudition").onclick=()=>$("audition").click();
function openSequencer(){if(packPicker?.active())packPicker.close();cancelStepModifiers();closeMixer();leaveRhythmEffectView();
 if(stockSliceAvailable()){cuePads?.cancel();cancelDials();cancelAll();if(page>=4)page=0;view="SliceNote";render();return;}
 if(stockExpandedAvailable()&&rig.engine!=="Organ"&&rig.engine!=="Rings"){
   cuePads?.cancel();cancelDials();cancelAll();if(page>=4)page=0;
   view="KeyboardNote";openPage("step");return;
 }
 if(buddyPlayRack && (keySound.value==="drums"||padSelected())){
   kitPages=true;openPage("step");return;
 }
 if(rig.engine==="Organ")showOrganRoll();else if(rig.engine==="Rings")switchRoll(ringsIndex);else openPage("step");}
$("arpPage").onclick=()=>openPage("arp");
$("trackFxPage").onclick=()=>openPage("trackfx");
$("arpMode").onchange=e=>setArp(Number(e.target.value));
for(const [id,i] of Object.entries(trackControls))$(id).oninput=e=>trackControl(i,Number(e.target.value));
document.querySelector(".rhythm-case").after(mixer);
$("panelMixerTitle").textContent="Buddy Mixer";
mixer.querySelector("p").textContent=mixerHint();
mixer.addEventListener("close",()=>{if(!mixer.open){cancelMixerMutes();cancelDials();render();}});
window.addEventListener("keydown",e=>{if(e.key==="Escape"&&cancelMixerMutes())render();});
function closeMixer(){
 if(!mixer.open)return;
 disarmStockMixer();
 if(clearHeld)cancelClearState();
 cancelMixerMutes();mixer.close();cancelDials();
}
function openMixer(){
 modulePanel?.cancelTrackTwoHold();
 closeTrackTwoPicker();
 cancelStepModifiers();leaveRhythmEffectView();
 if(mixer.open){closeMixer();render();return;}
 cancelDials();
 mixerMacroPage="volume";
 $("panelMaster").value=$("master").value;
 const muteRows=$("mixerMuteRows");
 muteRows.replaceChildren();
 tracks.forEach((t,i)=>{
   const m=el("button",muteRows,"",String(i+1)+" · "+names[t.sound]);
   m.setAttribute("aria-label","Mute track "+(i+1)+" "+names[t.sound]);
   m.setAttribute("aria-pressed",t.mute);
   m.onclick=()=>{t.mute=!t.mute;m.setAttribute("aria-pressed",t.mute);dirty();render();};
 });
 mixer.show();render();
}
$("panelMaster").oninput=e=>{$("master").value=e.target.value;$("master").dispatchEvent(new Event("input"));};
$("panelSettings").addEventListener("close",()=>render());
$("settingsScreen").onclick=()=>{$("panelSettings").close();$("openScreen").click();};
$("settingsMidi").onclick=()=>{$("panelSettings").close();$("connectHardware").focus();};

if(cardMode){
 function openProject(pack,project){
   if(cardBusy||unsaved&&!window.confirm("Load "+project+" and discard unsaved edits?"))return;
   const dest=new URL(location.href);
   for(const [k,v] of Object.entries({pack,project,keys:"drums",view:"kit-grid"}))dest.searchParams.set(k,v);
   dest.searchParams.delete("preset");
   if(dest.href===location.href)location.reload();else location.assign(dest);
 }
 const library={openProject,activePack:packName,activeProject:songName};
 packPicker=simulatorPacks({paint:render,message:msg,...library});
 bindSongLibrary(library);
 window.addEventListener("keydown",e=>{if(e.key==="Escape"&&packPicker.active())packPicker.close();});
}
$("panelSave").onclick=e=>{
 if(shiftHeld()||e.shiftKey){if(rig.stockSampleTuning())openStockSetup();else msg("Setup is only available in the stock simulator.");return;}
 save();
};
$("projects").onclick=e=>{
 if(cardMode&&(buddyPlayRack||e.shiftKey||shiftHeld())){cancelAll();cuePads?.cancel();packPicker.open(e.shiftKey||shiftHeld()?"packs":"projects");}
 else if(cardMode)$("load").click();else $("load").focus();
};
const tapTempo=new TapTempo();
let tapTempoModified=false;
// A held Tempo key temporarily replaces only the pad display. Keeping the
// underlying view active preserves held/latched effects and ongoing capture.
function paintTempoPeek(){
 const bay=$("grid").parentElement,visible=!!tempoPress&&tempoPress.view!=="Tempo";
 if(visible&&!tempoPeekGrid){
   tempoPeekGrid=el("div",bay,"grid");tempoPeekGrid.id="tempoPeekGrid";tempoPeekGrid.dataset.tempoDisplay="true";
   tempoPeekGrid.setAttribute("role","img");
   for(let i=0;i<32;i++)el("span",tempoPeekGrid,"pad");
 }
 if(tempoPeekGrid){
   tempoPeekGrid.hidden=!visible;
   if(visible){
     tempoPeekGrid.setAttribute("aria-label","Tempo "+bpm()+" BPM");
     tempoGrid(bpm()).forEach((colour,i)=>tempoPeekGrid.children[i].dataset.tempoDigit=colour);
   }
 }
 if(visible)bay.dataset.tempoPeek="true";else delete bay.dataset.tempoPeek;
}
const cancelTempo=bindHeldButton($("tempoKey"),{press(event){
 tapTempoModified=shiftHeld()||event.shiftKey;
 if(!tapTempoModified){
   tapTempo.reset();
   if(rig.stockSampleTuning()&&!cardBusy&&!cuePads?.active()&&!packPicker?.active()){
     tempoPress={at:performance.now(),view,mixer:mixer.open};render();
   }
   return;
 }
 const value=tapTempo.tap(event.timeStamp);
 if(value===null){msg(`Tap tempo · ${tapTempo.taps.length} of 3`);return;}
 $("tempo").value=value;
 route();dirty();if(view==="Tempo")render();
},release(cancelled){
 if(tapTempoModified)return;
 const press=tempoPress;tempoPress=null;
 if(!rig.stockSampleTuning()){if(!cancelled)$("tempo").focus();return;}
 if(!press||cancelled||performance.now()-press.at>=trackHoldMS){render();return;}
 const wasOpen=view==="Tempo";
 cancelDials();cancelStepModifiers();closeMixer();leaveRhythmEffectView();
 if(!wasOpen)view="Tempo";
 render();$("tempo").focus();
}});
function mutateStockPattern(lane){
 const length=stockLength(lane),start=lane*stride;
 if(length!==16&&length!==32){msg("Mutate requires a 16- or 32-step pattern.");return;}
 if(!steps.slice(start,start+length).some(step=>step.on)){
   msg("No hits to mutate on this track.");return;
 }
 cancelAll();
 // Shuffle whole step records, including rests. Snapshot locks before overwriting destinations.
 const shuffled=Array.from({length},(_,col)=>({
   step:steps[start+col],locks:fxLocks.getLocks(lane,col)
 }));
 for(let i=length-1;i>0;i--){
   const j=Math.floor(Math.random()*(i+1));
   [shuffled[i],shuffled[j]]=[shuffled[j],shuffled[i]];
 }
 shuffled.forEach(({step,locks},col)=>{
   steps[start+col]=step;
   fxLocks.clearLock(lane,col);
   for(const [effect,params] of Object.entries(locks))
     for(const [param,value] of Object.entries(params))
       fxLocks.setLock(lane,col,effect,param,value);
 });
 dirty();render();
 msg(`Track ${lane+1} mutated · Unsaved changes`);
}
function duplicateStockStepPage(lane){
 const start=lane*stride;
 for(let col=0;col<16;col++){
   steps[start+16+col]={...steps[start+col]};
   fxLocks.clearLock(lane,16+col);
   for(const [effect,params] of Object.entries(fxLocks.getLocks(lane,col)))
     for(const [param,value] of Object.entries(params))
       fxLocks.setLock(lane,16+col,effect,param,value);
 }
 tracks[lane].stockStepLength=32;
 dirty();setPage(2);
}
$("pageSelect").onclick=event=>{
 if(stockStepPageAvailable()){
   if(cardBusy)return;
   if(duplicateHeld){
     if(!duplicateBlocked&&!shiftHeld()&&!event.shiftKey)duplicateStockStepPage(tr);
     return;
   }
   const track=tracks[tr],length=stockLength(tr);
   if(clearHeld){
     if(length!==16){track.stockStepLength=16;dirty();}
     setPage(0);return;
   }
   // The separate demo picker may be on steps 33–64.
   if(page>=4){setPage(0);return;}
   if(length<32){track.stockStepLength=32;dirty();setPage(2);return;}
   setPage(page<2?2:0);return;
 }
 setPage(inStockStepEditor()?(Math.floor(page/2)*2+2)%8:(page+1)%8);
};
function stockShiftPatterns(event){
 if(!rig.stockSampleTuning()||!(shiftHeld()||event.shiftKey))return false;
 if(view!=="Setup"&&!cardBusy){
   stockViewLocked=!stockViewLocked;
   msg("View Lock "+(stockViewLocked?"on · page fixed":"off · follow playhead"));
   render();
 }
 return true;
}
function tapPatterns(){
 cancelStepModifiers();closeMixer();leaveRhythmEffectView();
 if(buddyPlayRack)kitFollow=!kitFollow;
 render();
}
if(sections){
 $("sectionControls").hidden=false;
 for(const [id,index] of [["nativeCueVerse",0],["nativeCueFill",1]])
   $(id).onclick=()=>{if(clock!==null&&guestSection)modulePanel?.cueSection(index);};
 cuePads=bindCuePads({
   button:$("patternsKey"),shortcut:$("cuePadsShortcut"),status:$("cueStatus"),
   onChoose(section){sections.choose(section);render();},
   onTap:tapPatterns,
   onModifiedPress:stockShiftPatterns,
   onChange(){
     if(cuePads?.active()){cancelStepModifiers();cancelAll();}
     render();
   }
 });
}else $("patternsKey").onclick=event=>{if(!stockShiftPatterns(event))tapPatterns();};
const cancelSample=bindHeldButton($("sampleKey"),{
 press(event){
   if(shiftHeld()||event.shiftKey||view==="SampleMode"){
     if(!stockStepEditAvailable()){msg("Sample Mode is not implemented in this simulator mode.");return;}
     openStockEditor("SampleMode");return;
   }
   if(packPicker?.active())packPicker.close();
   cancelStepModifiers();closeMixer();leaveRhythmEffectView();
   if(buddyPlayRack){sampleHeld=true;selectKeyboardEngine(keyboardEngine());return;}
   if(stockFlipAvailable()){
     cuePads?.cancel();cancelDials();cancelAll();view="StockSample";editPage="sample";render();return;
   }
   render();enable().then(()=>openPage("sample")).catch(error=>msg(error.message));
 },
 release(){sampleHeld=false;}
});
$("velocityKey").onclick=e=>{
 if(shiftHeld()||e.shiftKey){
   if(rig.stockSampleTuning()){stockFixedVelocity=!stockFixedVelocity;render();}
   else msg("Fixed Velocity is not implemented in this simulator mode.");
   return;
 }
 if(stockStepEditAvailable()){openStockEditor("Velocity");return;}
 cancelStepModifiers();closeMixer();leaveRhythmEffectView();openPage("step");$("velocity").focus();
};
function openGridFX(){cancelStepModifiers();closeMixer();if(view==="TrackFX")leaveRhythmEffectView();cancelDials();cancelAll();view="FX";gridMacroPage=gridMacroPages()[0];render();}
function openFocusedEffects(fromFm1=false){
 const engine=keyboardEngine();
 if(engine==="Bass"){openPage("engines");return true;}
 if((buddyPlayRack||fromFm1)&&engine==="WTS"){
   cancelStepModifiers();closeMixer();leaveRhythmEffectView();cancelDials();openPage("inserts");return true;
 }
 if(buddyPlayRack&&engine==="Drums"){
   cancelStepModifiers();closeMixer();leaveRhythmEffectView();cancelDials();cancelAll();
   view="TrackFX";openPage("trackfx");return true;
 }
 return false;
}
function openTrackFX(event){
 if(shiftHeld()||event.shiftKey){
   if(rig.stockSampleTuning())openSideChain();
   else msg("Side Chain is not implemented in the simulator.");
   return;
 }
 if(view==="TrackFX"&&rig.stockSampleTuning()){openSideChain();return;}
 if(openFocusedEffects()||view==="TrackFX")return;
 cancelStepModifiers();closeMixer();leaveRhythmEffectView();cancelDials();cancelAll();view="TrackFX";render();
}
function openFmEffects(){
 closeTrackTwoPicker();
 if(padPerformance()){padFocus=8;render();return;}
 if(openFocusedEffects(true))return;
 if(rig.engine==="Organ"){openPage("engines");openOrganPage("fx");return;}
 openPage("trackfx");
}
let panelShift=false,mixerUsesShift=false;
const keyboardShifts=new Set();
const shiftHeld=()=>view!=="Setup"&&(panelShift||keyboardShifts.size>0||rig.stockSampleTuning()&&stockStickyShift&&stickyShiftLatched);
function paintShift(){
 const button=$("shiftKey");
 if(view==="Setup"){
   button.dataset.setupSticky=stockStickyShift?"on":"off";
   button.setAttribute("aria-pressed",String(stockStickyShift));render();return;
 }
 delete button.dataset.setupSticky;
 if(shiftHeld()&&(duplicateHeld||duplicateArmed)){
   duplicateBlocked=duplicateHeld;duplicateArmed=false;discardDuplicateSource();paintDuplicate();
 }
 const pressed=String(shiftHeld());
 if($("shiftKey").getAttribute("aria-pressed")!==pressed){
   $("shiftKey").setAttribute("aria-pressed",pressed);render();
 }
}
const cancelShift=bindHeldButton($("shiftKey"),{
 press(){
   if(view==="Setup"){
     stockStickyShift=!stockStickyShift;stickyShiftLatched=false;
     try{localStorage.setItem(stickyShiftKey,stockStickyShift?"1":"0");}catch{}
   }else if(rig.stockSampleTuning()&&stockStickyShift)stickyShiftLatched=!stickyShiftLatched;
   else panelShift=true;
   paintShift();
 },
 release(){panelShift=false;paintShift();}
});
function openStockSetup(){
 if(view==="Setup"||cardBusy)return;
 setupPreviousView=view;closeMixer();leaveRhythmEffectView();
 cancelPanelButtons();cancelAll();stickyShiftLatched=false;
 view="Setup";paintShift();
}
function toggleStockPadBrightness(){
 if(view!=="Setup"||!rig.stockSampleTuning())return;
 stockPadDimmed=!stockPadDimmed;
 try{localStorage.setItem(padBrightnessKey,stockPadDimmed?"half":"full");}catch{}
 render();
}
function closeStockSetup(){
 if(view!=="Setup")return;
 const restore=setupPreviousView??"Steps";setupPreviousView=null;
 panelShift=false;stickyShiftLatched=false;keyboardShifts.clear();
 view=restore;paintedTransport=null;paintShift();render();
}
// Setup is a global preference view. Do not let inactive controls write a
// project or send a note while the unsupported setup pads are displayed.
for(const type of ["pointerdown","click","keydown","keyup","input","change"])window.addEventListener(type,event=>{
 if(view!=="Setup")return;
 if(event.type==="keydown"&&event.key==="Escape"){event.preventDefault();event.stopImmediatePropagation();closeStockSetup();return;}
 if(event.target.closest?.("#shiftKey,#play,[data-setup-brightness]")||event.key==="Tab"||(event.key==="Shift"&&event.type==="keyup"))return;
 event.preventDefault();event.stopImmediatePropagation();
},true);
const cancelMixer=bindHeldButton($("mixerKey"),{
 press(e){mixerUsesShift=shiftHeld()||e.shiftKey;if(mixerUsesShift)openGridFX();},
 release(cancelled){if(!cancelled&&!mixerUsesShift){
   if(stockMixerPersistence()&&stockMixerArrows())openGridFX();else openMixer();
 }}
});
const cancelNote=bindHeldButton($("seqView"),{press(e){if(shiftHeld()||e.shiftKey){openExpandedNote();return;}openSequencer();}});
const cancelFX=bindHeldButton($("fxView"),{press:openTrackFX});
const clearKey=$("clearKey");
function paintClear(){
 clearKey.setAttribute("aria-pressed",clearHeld);
 clearShortcut.setAttribute("aria-pressed",clearNext);
}
const cancelClear=bindHeldButton(clearKey,{
 press(event){
   if(inPadMotion()&&buddyShortcuts()){editSelectedPoint(false);return;}
   if(shiftHeld()||event.shiftKey){
     if(!rig.stockSampleTuning()){msg("Click is not implemented in this simulator mode.");return;}
     clearNext=false;paintClear();
     stockClickEnabled=!stockClickEnabled;
     if(!stockClickEnabled)stockMetronome.stop();
     msg(stockClickEnabled?"Metronome on":"Metronome off");render();
     return;
   }
   if(view==="SampleRec"&&!sampleRecGrid.hidden){
     if(sampleRecTake||exportingResample){msg("Finish the current sample recording or export before clearing a slot");return;}
     cancelDuplicateState();clearHeld=true;paintClear();return;
   }
   if((view==="Steps"&&!mixer.open)||stockStepPageAvailable()||stockMixerArrows()&&(mixerMacroPage==="pan"||stockMixerPersistence()&&!editingFill)||stockSendClearAvailable()||stockGridClearAvailable()){cancelDuplicateState();stockMacroClearGestures.clear();stockMixerClearFeedback.clear();clearHeld=true;paintClear();}
 },
 release(){stockMacroClearGestures.clear();stockMixerClearFeedback.clear();clearHeld=false;paintClear();dials.forEach(dial=>dial.paint());}
});
function cancelClearState(){clearNext=false;cancelClear();paintClear();}
const duplicateKey=$("duplicateKey");
function paintDuplicate(){
 duplicateKey.setAttribute("aria-pressed",duplicateHeld);
 duplicateShortcut.setAttribute("aria-pressed",duplicateArmed);
}
function discardDuplicateSource(){
 if(!duplicateSource)return;
 duplicateSource=null;render();
}
const cancelDuplicate=bindHeldButton(duplicateKey,{
 press(event){
   if(inPadMotion()&&buddyShortcuts()){editSelectedPoint(true);return;}
   if((view!=="Steps"&&!stockStepPageAvailable())||mixer.open||cardBusy)return;
   cancelClearState();duplicateArmed=false;
   duplicateHeld=true;duplicateBlocked=shiftHeld()||event.shiftKey;
   discardDuplicateSource();paintDuplicate();
   if(duplicateBlocked&&stockStepPageAvailable())mutateStockPattern(tr);
 },
 release(){duplicateHeld=false;duplicateBlocked=false;discardDuplicateSource();paintDuplicate();}
});
function cancelDuplicateState(){
 duplicateArmed=false;cancelDuplicate();discardDuplicateSource();paintDuplicate();
}
function cancelStepModifiers(){cancelClearState();cancelDuplicateState();}

for(const event of ["keydown","keyup"])window.addEventListener(event,e=>{
 if(e.key==="Escape"&&event==="keydown"){cuePads?.cancel();cancelStepModifiers();if(view==="DrumPads")cancelManualDrumGates();cancelStockNoteAudio(expandedHeldAudio);cancelStockNoteAudio(keyboardHeldAudio);cancelStockNoteAudio(sliceHeldAudio);if(stockMacroRecordArmed){disarmStockMacro();render();}if(view==="SampleRec"){cancelSampleRec();render();}if(view==="StockSample"){cancelSampleFlip();render();}if(view==="LiveSlicePoints")openSequencer();if(sliceRecordArmed){disarmSliceRecord();render();}if(keyboardRecordArmed){disarmKeyboardRecord();render();}return;}
 if(e.key!=="Shift")return;
 if(event==="keydown")keyboardShifts.add(e.code);
 else keyboardShifts.delete(e.code);
 paintShift();
});
function cancelPanelButtons(){
 cancelSample();
 // Window blur can swallow keyup without blurring the focused pad.
 heldPadKeys.clear();
 const wasRecording=stockDrumRecordArmed||sliceRecordArmed||stockMacroRecordArmed||stockSampleFlipRecordArmed||stockMixerRecordArmed||keyboardRecordArmed;
 disarmStockMixer();disarmStockMacro();disarmSampleFlipRecord();disarmKeyboardRecord();
 stockDrumRecordArmed=false;
 cancelExpandedNote();cancelSliceNote();cancelKeyboardNote();
 if(wasRecording)render();
 cancelLiveDrumRepeat(true);
 if(!liveDrumGrid.hidden)paintLiveDrumRepeat();
 cuePads?.cancel();
 keyboardShifts.clear();stickyShiftLatched=false;tapTempo.reset();cancelTempo();cancelDials();cancelShift();cancelMixer();cancelNote();cancelFX();cancelStepModifiers();for(const cancel of cancelTrackKeys)cancel();leaveGridPerformance();paintShift();
}
window.addEventListener("blur",cancelPanelButtons);
window.addEventListener("pagehide",cancelPanelButtons);
document.addEventListener("visibilitychange",()=>{if(document.hidden)cancelPanelButtons();});
const gridFxShortcut=el("button",document.querySelector(".rhythm-side > .controls"),"","Shift + Mixer · Grid FX");
gridFxShortcut.type="button";
gridFxShortcut.title="Mouse shortcut for the two-button gesture";
gridFxShortcut.onclick=openGridFX;
const clearShortcut=el("button",document.querySelector(".rhythm-side > .controls"),"","Clear next step");
clearShortcut.type="button";
clearShortcut.title="Mouse and keyboard aid: arm one step, or press Esc to cancel";
const stepShortcutAvailable=()=>!mixer.open&&!cardBusy&&(view==="Steps"||view==="StockSample"||view==="KeyboardNote"||view==="SliceNote"||stockStepModifierEditor());
clearShortcut.onclick=()=>{if(stepShortcutAvailable()){cancelDuplicateState();clearNext=!clearNext;paintClear();}};
paintClear();
const duplicateShortcut=el("button",document.querySelector(".rhythm-side > .controls"),"","Duplicate steps");
duplicateShortcut.type="button";
duplicateShortcut.title="Mouse and keyboard aid: pick a source and destinations on one lane; click again or press Esc to finish";
duplicateShortcut.onclick=()=>{
 if(!stepShortcutAvailable()||shiftHeld())return;
 const armed=!duplicateArmed;
 cancelStepModifiers();duplicateArmed=armed;paintDuplicate();
};
paintDuplicate();
for(const label of document.querySelectorAll(".global-knob")){
 const knob=label.querySelector("i"),input=label.querySelector("input");
 let drag=null;
 const paint=()=>knob.style.transform="rotate("+(-125+250*(input.value-input.min)/(input.max-input.min))+"deg)";
 knob.onpointerdown=e=>{e.preventDefault();knob.setPointerCapture(e.pointerId);drag={y:e.clientY,v:Number(input.value)};};
 knob.onpointermove=e=>{if(drag){input.value=drag.v+drag.y-e.clientY;input.dispatchEvent(new Event("input"));}};
 knob.onpointercancel=knob.onlostpointercapture=knob.onpointerup=()=>drag=null;
 input.addEventListener("input",paint);knob.style.touchAction="none";paint();
}
function rhythmArrow(delta){
 if(packPicker?.bank(delta))return;
 if(stockGridFxControls()){moveGridMacroPage(delta);return;}
 if(stockMixerArrows()){
   const next=delta>0?"pan":"volume";
   if(mixerMacroPage!==next){if(clearHeld)cancelClearState();cancelDials();mixerMacroPage=next;render();}
   return;
 }
 if(view==="SideChain"){
   const pair=clamp((sideChainTarget>>1)-delta,0,3);
   sideChainTarget=pair*2+(sideChainTarget%2);render();
   return;
 }
 if(view==="DrumPads"){
   if(!liveDrumGrid.hidden)setDrumPadHand(delta>0);
   return;
 }
 if(buddyShortcuts()&&["padMotion","padLoop"].includes(editPage)){turnTake(delta);return;}
 selectTrack((delta>0?4:0)+tr%4);
}
for(const [id,delta] of [["first",1],["second",-1]]){
 const button=$(id),octave=-delta; // First is the down arrow.
 // Only take over arrow presses while this keyboard is visible. Mixer and
 // Drum Pads still use their original click handlers, including under touch.
 let pointer=null,keyboard=null;
 function pressOctave(){
   expandedArrows.add(octave);
   if(expandedArrows.size===2){expandedReset=true;changeStockKeyboardOctave(0);}
 }
 function releaseOctave(cancelled){
   if(!expandedArrows.delete(octave))return;
   if(!cancelled&&!expandedReset&&visibleNoteKeyboard())changeStockKeyboardOctave(octave);
   if(!expandedArrows.size)expandedReset=false;
 }
 button.addEventListener("pointerdown",e=>{
   if(!visibleNoteKeyboard()||e.button!==0||pointer!==null||keyboard!==null)return;
   pointer=e.pointerId;e.preventDefault();button.setPointerCapture(pointer);pressOctave();
 });
 for(const event of ["pointerup","pointercancel","lostpointercapture"])
   button.addEventListener(event,e=>{
     if(e.pointerId!==pointer)return;
     pointer=null;releaseOctave(event!=="pointerup");
   });
 button.addEventListener("keydown",e=>{
   if(!visibleNoteKeyboard()||!["Enter","Space"].includes(e.code))return;
   e.preventDefault();
   if(!e.repeat&&pointer===null&&keyboard===null){keyboard=e.code;pressOctave();}
 });
 button.addEventListener("keyup",e=>{
   if(e.code!==keyboard)return;
   e.preventDefault();keyboard=null;releaseOctave(false);
 });
 button.addEventListener("blur",()=>{if(keyboard!==null){keyboard=null;releaseOctave(true);}});
 button.onclick=e=>{
   if(view!=="ExpandedNote"&&view!=="KeyboardNote")rhythmArrow(delta);
   else if(e.detail===0&&visibleNoteKeyboard())changeStockKeyboardOctave(octave);
 };
}
$("sampleRecKey").onclick=e=>{
 if(!rig.stockSampleTuning()){showBuddyTake();return;}
 const target=shiftHeld()||e.shiftKey?"DrumPads":"SampleRec";
 if(view===target){leaveRhythmEffectView();render();return;}
 if(packPicker?.active())packPicker.close();
 cuePads?.cancel();
 cancelStepModifiers();closeMixer();leaveRhythmEffectView();cancelDials();cancelAll();
 view=target;render();
};
function openStockEditor(name){
 if(view===name){leaveRhythmEffectView();render();return;}
 if(packPicker?.active())packPicker.close();
 cuePads?.cancel();
 cancelStepModifiers();closeMixer();leaveRhythmEffectView();cancelDials();cancelAll();
 view=name;if(name==="PatternSettings"&&page>=4)setPage(0);else render();
 // Only an opening gesture needs to load the sound lengths for Beat Match.
 if(name==="SampleMode"&&!rig.drums)enable().then(()=>{
   if(view==="SampleMode")render();
 }).catch(()=>msg("Audio unavailable"));
}
$("patternSettingsKey").onclick=e=>{
 if(!stockStepEditAvailable()){openMotion();return;}
 openStockEditor(shiftHeld()||e.shiftKey?"Probability":"PatternSettings");
};
$("gateKey").onclick=e=>{
 if(stockStepEditAvailable()){
   openStockEditor(shiftHeld()||e.shiftKey||view==="Gate"?"MicroStep":"Gate");
   return;
 }
 if(inPadMotion()){commitMotion();return;}
 showBuddyTake();$("padLoopToggle").click();
};
$("soundColor").oninput=e=>{tracks[tr].color=e.target.value;dirty();render();};
$("mute").onclick=()=>{tracks[tr].mute=!tracks[tr].mute;dirty();render();};
$("muteHit").onclick=()=>{
 const hit={...editorStep(selected)};
 if(!midi||!hit.on)return;
 if(hit.muted)delete hit.muted;else hit.muted=true;
 writeEditorStep(selected,hit);dirty();render();
};
for(const [field,hi] of [["velocity",127],["repeats",4]])$(field).oninput=()=>{if(midi){writeEditorStep(selected,{...editorStep(selected),[field]:clamp(Number($(field).value),1,hi)});dirty();render();}};
const bpm=()=>clamp(Math.round(Number($("tempo").value)||112),40,240);
$("tempo").onchange=()=>{tapTempo.reset();$("tempo").value=bpm();route();dirty();if(view==="Tempo"||view==="SampleRec")render();};$("master").oninput=()=>{route();dirty();sendState();};$("filter").oninput=()=>{route();dirty();};
function schedule(){
 syncStockMixerLive();syncStockMacroLive();
 if(repeatTakes.size){
   const now=rig.ctx.currentTime;syncRepeatTakes(now);checkpointRepeatTakes(now);
 }
 for(const hit of queuedStockDrums)if(hit.at<=rig.ctx.currentTime)queuedStockDrums.delete(hit);
 while(nextTime<rig.ctx.currentTime+.08){
  const at=Math.max(nextTime,rig.ctx.currentTime),col=nextCol,absoluteStep=nextTick;
  const offbeat=absoluteStep%2===1;
  if(!offbeat&&rig.stockSampleTuning()&&stockSwing!==50){
    const beat=15/bpm();
    swingReturn={beat,offset:beat*(stockSwing-50)/50};
  }
  const beat=swingReturn?.beat??15/bpm();
  const stretch=(swingReturn?.offset??0)*(offbeat?-1:1),span=beat+stretch;
  // Use one tempo and swing value for both halves of a swung pair.
  if(offbeat)swingReturn=null;
  const nearBar=(absoluteStep%16)*beat<.08;
  if(stockClickEnabled&&rig.stockSampleTuning()&&absoluteStep%4===0)
    stockMetronome.tick(rig.ctx,rig.output,at,stockClickLevel/100);
  const stock=rig.stockSampleTuning(),boundaryLanes=[];
  const unit0=absoluteStep*rhythmUnitsPerStep,eventsByOffset=new Map([[0,[]]]);
  const addEvent=(offset,i,column,units,order="forward",rate=rhythmDefaultSyncRate)=>{
    if(!eventsByOffset.has(offset))eventsByOffset.set(offset,[]);
    eventsByOffset.get(offset).push({i,column,offset,units,order,rate});
  };
  tracks.forEach((track,i)=>{
    if(!stock||(track.stockStepLength===undefined&&track.stockStart===undefined&&track.stockEnd===undefined&&
                track.stockPlayOrder===undefined&&track.stockSyncRate===undefined)){
      addEvent(0,i,col,rhythmUnitsPerStep);return;
    }
    const {start,end}=stockRange(i),order=track.stockPlayOrder??"forward";
    if(track.stockSyncRate!==undefined){
      const lane=stockRateClocks[i]??={units:unit0,tick:absoluteStep,rate:absoluteStep===0?track.stockSyncRate:rhythmDefaultSyncRate};
      const cycle=stockOrderCycles[i]??=new RhythmPatternOrder();
      // If the transport was temporarily in a different mode, rejoin without catch-up hits.
      if(lane.units<unit0)lane.units=unit0;
      while(lane.units<unit0+rhythmUnitsPerStep){
        const column=cycle.next(lane.tick++,start,end,order);
        if(cycle.cycleStart)lane.rate=track.stockSyncRate;
        const units=rhythmSyncUnits[lane.rate];
        addEvent(lane.units-unit0,i,column,units,cycle.active,lane.rate);
        lane.units+=units;
      }
    }else if(track.stockPlayOrder!==undefined){
      const cycle=stockOrderCycles[i]??=new RhythmPatternOrder();
      const column=cycle.next(absoluteStep,start,end,order);
      addEvent(0,i,column,rhythmUnitsPerStep,cycle.active);
    }else addEvent(0,i,start+absoluteStep%(end-start+1),rhythmUnitsPerStep);
  });
  const timeAt=units=>at+rhythmTimeAt(units,beat,stretch);
  const nativeCue=nativeSections(),cueBar=Math.floor(absoluteStep/16);
  const deferredNativeLanes=[];
  const hitFor=({i,column},section=activeSection())=>{
    const verse=steps[i*stride+column];
    return section==="Fill"?fillStep(i,absoluteStep,verse):verse;
  };
  const needsGuestSection=event=>nativeCue&&
    (absoluteStep%16===0||guestCueBar!==cueBar||!guestSection)&&
    hitFor(event,"Verse")!==hitFor(event,"Fill");
  function canPlay(event,hit){
    if(tracks[event.i].mute||!hit.on||hit.muted)return false;
    const level=probabilityLevel(hit);
    if(!stock||level===8)return true;
    event.roll??=Math.random();
    return event.roll<level/8;
  }
  function playLane(event,section=activeSection()){
    const {i,offset,units}=event,t=tracks[i],hit=hitFor(event,section);
    if(stock){
      stockAutomationState??=Array.from({length:8},()=>({}));
      stockAutomationState[i]=applyStockMacroPoint(stockAutomationState[i],hit,t.mute);
      if(!t.mute)Object.assign(stockAutomationState[i],stockMacroLivePoints(i));
    }
    if(stock&&stockMixerPersistence()&&!t.mute){
      const points={...hit.stockMixerAutomation,...(sections?.live==="Fill"?{}:liveStockMixerPoints(i))};
      if(Object.keys(points).length){
        stockMixPlayback??=Array.from({length:8},()=>({}));Object.assign(stockMixPlayback[i],points);
        rig.scheduleRhythmMix(i,stockMixerAudioPoint(points),timeAt(offset));
      }
    }
    if(!canPlay(event,hit))return;
    const sound=stock?(hit.sampleFlip??t.sound):t.sound;
    const playback=stock?stockAutomationPlayback(stockHitPlayback(t,hit,sound,timeAt(offset+gateLength(hit)*units)-timeAt(offset)),stockAutomationState?.[i]):undefined;
    const macro=stock?stockMacroAt(t.macro,stockAutomationState?.[i]):
      Object.values(nativeKitLockFields).some(field=>hit[field]!==undefined)?
       t.macro.map((value,index)=>nativeKitLockFields[index]?hit[nativeKitLockFields[index]]??value:value):t.macro;
    const playHit=position=>{
      const args=[sound,hit.velocity,timeAt(offset+position),macro,i,playback];
      if(stock)scheduleStockDrum(args);
      else rig.drum(...args);
    };
    if(stock&&hit.microSteps!==undefined){
      for(let slot=0;slot<6;slot++)if(hit.microSteps&(1<<slot))playHit(slot*units/6);
    }else for(let r=0;r<hit.repeats;r++)playHit(r*units/hit.repeats);
  }
  function showLaneEvents(group){
    if(!stock)return;
    stockCursors??=Array(8).fill(-1);
    stockPlayingOrders??=Array(8).fill("forward");
    stockPlayingRates??=Array(8).fill(rhythmDefaultSyncRate);
    for(const {i,column,order,rate} of group){
      stockCursors[i]=column;stockPlayingOrders[i]=order;stockPlayingRates[i]=rate;
    }
    // Follow the selected lane's own actual cursor, not the global transport
    // (lanes can have different lengths, orders and sync rates). A held editor
    // gesture retains its original page until release; no audio is restarted.
    if(!stockViewLocked&&stockStepPageAvailable()&&page<4&&stockLength(tr)>16&&
       !stockStepPress&&!gesture.size&&!heldKeyboardSteps.size&&!sampleFlipHold&&!heldSlices.size&&
       !duplicateHeld&&!duplicateArmed&&!clearHeld&&!clearNext&&group.some(event=>event.i===tr)){
      const head=stockCursors[tr],wanted=head<16?0:2;
      if(Math.floor(page/2)!==wanted/2){
        page=wanted;selected=tr*stride+page*8+selected%16;
      }
    }
  }
  if(!stock)drumPadStepClock.clear();
  const offsets=[...eventsByOffset.keys()].sort((a,b)=>a-b);
  for(const offset of offsets){
    const group=eventsByOffset.get(offset);
    if(!rig.fxRack.isDry()&&fxLocks.hasAny(rig.fxRack.effect)){
      const locked=group.find(event=>fxLocks.hasLock(event.i,event.column,rig.fxRack.effect)&&canPlay(event,hitFor(event)));
      applyFxSettingsAt(locked?fxLocks.resolveStepSettings(rig.fxRack,locked.i,locked.column):rig.fxRack.audioSettings(),timeAt(offset));
    }
    for(const event of group){
      if(stock){
        const take=repeatTakes.get(event.i);
        const micro=Array.from({length:6},(_,slot)=>timeAt(offset+slot*event.units/6));
        const visit=drumPadStepClock.visit(event.i,event.column,timeAt(offset),micro,timeAt(offset+event.units));
        settleDrumPadTap(event.i,event.column,visit.at);
        if(take)take.visits.push(visit);
      }
      // Guest section-sensitive hits wait for the real clock reply if the
      // current bar is not yet confirmed. Identical Verse/Fill hits retain
      // their ordinary audio lookahead.
      if(needsGuestSection(event))deferredNativeLanes.push(event);
      else if(!nativeCue&&!offset&&sections&&nearBar&&fillEdits[event.i*16+absoluteStep%16])boundaryLanes.push(event);
      else playLane(event);
    }
    if(offset){
      const timer=setTimeout(()=>{
        timers.delete(timer);showLaneEvents(group);render();
      },Math.max(0,(timeAt(offset)-rig.ctx.currentTime)*1000));
      timers.add(timer);
    }
  }
  const ringsStep=nextTick%16;
  rings.schedule(nextTick,at,rig.ctx);
  const padStep=absoluteStep%padLoop.length, moves=[];
  for(const [name,knob] of Object.entries(motionKnobs)){
    const lane=padMotion[name];
    const value=lane?.[padStep]??(absoluteStep===0 && lane?Object.values(lane).at(-1):undefined);
    if(value===undefined)continue;
    bloom.scheduleMacro(knob,value,at,rig.ctx.currentTime);
    moves.push([knob,value]);
  }
  const padEvents=[];
  if(padStep===0)bloom.beginPhrase();
  for(const [id,v] of phraseVoices)if(v.off<=rig.ctx.currentTime)phraseVoices.delete(id);
  for(const event of padLoop.events(nextTick)){
    if(event.type==="on")phraseVoices.set(event.id,{note:event.note,velocity:event.velocity,at,off:Infinity});
    else if(phraseVoices.has(event.id))phraseVoices.get(event.id).off=at;
    if(!padBuffer)continue;
    if(event.type==="off")bloom.release(event.id,at);
    if(event.type==="on" && !bloom.attack(rig.ctx,rig.filter,padBuffer,event.id,event.note,event.velocity,at,true))continue;
    padEvents.push(event);
  }
  const bassEvents=trackTwoEngine==="Bass"&&bassAudio?bassLoop.events(nextTick):[];
  for(const event of bassEvents){
    if(event.type==="off"){
      const ref=sequencedBass.get(event.id);
      if(ref){sequencedBass.delete(event.id);try{bassAudio.noteOff(ref,at);}catch{}}
    }else if(event.type==="on"){
      const prev=sequencedBass.get(event.id);
      if(prev){sequencedBass.delete(event.id);try{bassAudio.noteOff(prev,at);}catch{}}
      try{sequencedBass.set(event.id,bassAudio.noteOn(event.note,event.velocity,"sequencer",at));}catch{}
    }
  }
  if(nativeCue&&trackTwoEngine==="WTS"&&nativeWtsRoll.hasPlayback){
    const wtsEpoch=epoch;
    for(let pulse=0;pulse<6;pulse++){
      const pulseAt=at+span*pulse/6,tick=absoluteStep*6+pulse;
      const timer=setTimeout(()=>{
        timers.delete(timer);
        if(epoch!==wtsEpoch||clock===null||!nativeSections()||trackTwoEngine!=="WTS")return;
        if(rig.ctx.currentTime>=pulseAt+span){nativeWtsRoll.silence();return;}
        nativeWtsRoll.pulse(tick);
      },Math.max(0,(pulseAt-rig.ctx.currentTime)*1000));
      timers.add(timer);
    }
  }
  const events=organLoop.events(nextTick++);
  if(events.length)rig.organ?.schedule(at,events);
  const rotor=events.find(event=>event.type==="rotor");
  stepTime=span;
  const organStep=absoluteStep%organLoop.length;
  const id=setTimeout(()=>{
   timers.delete(id);
   const cueEpoch=epoch;
   modulePanel?.command({kind:"step",step:absoluteStep%16},state=>{
     if(!nativeCue||!nativeSections()||clock===null||epoch!==cueEpoch||!state.cue)return;
     if(absoluteStep%16===0)guestCueBar=cueBar;
     // A stalled HTTP reply must not trigger a wrong-section hit or bunch
     // expired notes after the next visit. Do not wait on unaffected lanes.
     for(const event of deferredNativeLanes)
       if(rig.ctx.currentTime<timeAt(event.offset+event.units))playLane(event,state.cue.live);
   });
   sections?.advance(absoluteStep);
   boundaryLanes.forEach(event=>playLane(event));
   // Buffer-source loop bounds are properties, so apply them on the beat,
   // alongside the visible markers, rather than in the audio lookahead.
   bloom.playSlides(padStep);
   if(buddyPlayRack&&kitFollow&&view==="Steps"&&!gesture.size&&!cuePads?.active()){
     const head=editingFill?absoluteStep%16:col;
     page=Math.floor(head/8);
   }
   cursor=col;if(!stock)stockCursors=stockPlayingOrders=stockPlayingRates=null;
   showLaneEvents(eventsByOffset.get(0));padHead=padStep;ringsCursor=ringsStep;organCursor=organStep;
   for(const [knob,value] of moves)heardMacros[knob]=value;
   applyOrganNotes(sequencedPad,padEvents);
   if(rotor)heardSpeed=rotor.speed;applyOrganNotes(sequencedOrgan,events);render();
  },Math.max(0,(at-rig.ctx.currentTime)*1000));timers.add(id);
  nextTime=at+span;nextCol=(col+1)%patternLength;
 }
}
function stop(){
 nativeWtsRoll.stop();
 disarmStockMixer();rig.resetRhythmMixAutomation();stockMixPlayback=null;
 disarmStockMacro();stockAutomationState=null;
 stockStepPreviewEpoch++;
 finishPendingDrumTaps();
 finishRepeatTakes();
 cancelLiveSliceTake();
 if(view==="LiveSlicePoints")view="SliceNote";
 stockDrumRecordArmed=false;disarmSampleFlipRecord();disarmKeyboardRecord();disarmSliceRecord();drumPadStepClock.clear();
 queuedStockDrums.clear();
 stockMetronome.stop();
 cancelLiveDrumRepeat(true);
 cancelStockNoteAudio(expandedHeldAudio);cancelStockNoteAudio(keyboardHeldAudio);cancelStockNoteAudio(sliceHeldAudio);
 releaseTapeGestures();
 if(clock!==null)modulePanel?.command({kind:"stop"});
 starting=false;
 finishPad();padHead=-1;heardMacros={};livePad.clear();sequencedPad.clear();phraseVoices.clear();padLoop.ends.clear();bloom.clear();
 sections?.stop();guestCueBar=-1;cuePads?.cancel();
 rings.finish(recordTick());rings.stop();liveRings.clear();ringsCursor=-1;
 organCursor=-1;sequencedOrgan.clear();
 if(organArmed)organLoop.finish(recordTick());
 finishBass();liveBass.clear();stopBassSequenced();
 organArmed=false;releaseChord();panelArp.clear();pendingNotes.clear();organLoop.ends.clear();rig.organ?.stopLoop();heardSpeed=null;rig.setOrgan(organ);
 epoch++;clearInterval(clock);clock=null;for(const t of timers)clearTimeout(t);timers.clear();rig.stopDrums();rig.applyFxRack();cursor=-1;stockCursors=stockPlayingOrders=stockPlayingRates=null;stockOrderCycles.fill(null);stockRateClocks.fill(null);render();}
async function togglePlay(){
 if(view==="Setup"){closeStockSetup();return;}
 if(packPicker?.active()){packPicker.confirm();return;}
 if(clock!==null){stop();return;}
 if(starting)return;
 if(view==="LiveSlicePoints"){cancelLiveSliceTake();view="SliceNote";render();}
 const token=++epoch;
 starting=true;paintTransport();
 try{
   // Resume Web Audio in the click gesture even if the saved project is still opening.
   if(initialProject){
     const [loaded]=await Promise.all([initialProject,rig.enable()]);
     if(token!==epoch)return;
     if(!loaded){starting=false;paintTransport();return;}
   }
   await enable();
   if(padLoop.notes.length||padArmed){
     let player;
     do{
       player=bloom;
       const buffer=await player.load(rig.ctx,padLoop.notes.length?padLoop.notes:[60]);
       if(player===bloom)padBuffer=buffer;
     }while(token===epoch && player!==bloom);
   }
   if(trackTwoEngine==="Bass"&&(bassLoop.notes.length||bassArmed)){
     await restoredBassVoice();
     if(token!==epoch)return;
   }
   if(token!==epoch)return;
   stockAutomationState=Array.from({length:8},()=>({}));stockMixPlayback=Array.from({length:8},()=>({}));
   nextTime=rig.ctx.currentTime+.025;nextCol=nextTick=0;stepTime=15/bpm();swingReturn=null;
   sections?.start();guestCueBar=-1;
   starting=false;clock=setInterval(schedule,20);
   modulePanel?.command({kind:"start"});
   if(organArmed||rings.recording||padArmed||bassArmed)captureHeld();
   schedule();render();
 }catch(error){
   if(token!==epoch)return;
   stop();msg("Could not start audio · "+error.message);
 }
}
$("play").onclick=$("backbeatKeysPlay").onclick=togglePlay;
const int=(v,lo,hi)=>Number.isInteger(v)&&v>=lo&&v<=hi;
const validSlice=s=>s&&typeof s==="object"&&Object.keys(s).length===2&&stockSliceCounts.includes(s.count)&&int(s.index,0,s.count-1);
const validStep=s=>s&&typeof s.on==="boolean"&&int(s.velocity,1,127)&&int(s.repeats,1,4)&&(s.muted===undefined||typeof s.muted==="boolean")&&Object.values(nativeKitLockFields).every(field=>s[field]===undefined||s.on&&int(s[field],0,127))&&(s.probability===undefined||int(s.probability,1,8))&&(s.microSteps===undefined||int(s.microSteps,1,63))&&(s.gate===undefined||int(s.gate,1,16))&&(s.sampleFlip===undefined||int(s.sampleFlip,0,7))&&(s.samplePitch===undefined||int(s.samplePitch,-36,48))&&(s.sampleSlice===undefined||validSlice(s.sampleSlice))&&(s.stockMacroAutomation===undefined||validStockMacroAutomation(s.stockMacroAutomation))&&(s.stockMixerAutomation===undefined||validStockMixerAutomation(s.stockMixerAutomation));
const validSteps=(a,n)=>Array.isArray(a)&&a.length===n&&a.every(validStep);
async function cardRequest(method,body,endpoint="/api/simulator/buddy-backbeat"){
 const suffix=query.has("pack")||query.has("project")?"?"+new URLSearchParams({pack:packName,project:songName}):"";
 const res=await fetch(endpoint+suffix,{method,body,cache:"no-store",signal:AbortSignal.timeout(8000),
   headers:body?{"Content-Type":"application/json"}:{}});
 if(!res.headers.get("Content-Type")?.includes("application/json"))throw Error("Start the local song simulator to use the card");
 const data=await res.json();
 if(!res.ok)throw Object.assign(Error(data.error||"Card unavailable"),{status:res.status});
 return data;
}
function setCardBusy(value){
 cardBusy=value;for(const id of ["panelSave","save","load","openSong","projects","newClearProject"])if($(id))$(id).disabled=value;
}
async function save(){if(cardBusy||view==="Setup")return;
 if(stockMacroLive?.active){msg("Disarm Macro automation before saving");return;}
 if(stockMixerLive.size){msg("Disarm "+(stockMixerRecordMode??"Mixer")+" automation before saving");return;}
 if(keyboardRecordArmed&&clock!==null){msg("Disarm Note recording before saving");return;}
 if(stockSampleFlipRecordArmed&&clock!==null){msg("Disarm Sample Flip recording before saving");return;}
 if(stockMixerPersistence()&&gridDraftTypeChanged()){msg("Save Grid FX Pack or discard the type draft before saving project.");return;}
 if(repeatTakes.size){msg("Release the Drum Pads to finish the roll before saving");return;}
 try{
 if(padRoll.pendingPitch){if(cardMode)setCardBusy(true);await padRoll.pendingPitch;}
 const take=OrganLoop.load(organLoop.snapshot());take.held=new Map(organLoop.held);take.finish(recordTick());
 const part=rings.snapshot(recordTick());
 const pad=OrganLoop.load(padLoop.snapshot());pad.held=new Map(padLoop.held);pad.finish(recordTick());
 const bass=OrganLoop.load(bassLoop.snapshot());bass.held=new Map(bassLoop.held);bass.finish(recordTick());
 const stockGridFxLatch=snapshotStockGridLatch(),savedEditSerial=editSerial;
 const pattern={version:3,...(stockDelayPreset===DEFAULT_DELAY_PRESET?{}:{stockDelayPreset}),...(stockReverbPreset===DEFAULT_REVERB_PRESET?{}:{stockReverbPreset}),...(stockGridFxLatch===undefined?{}:{stockGridFxLatch}),patternLength,bpm:bpm(),...(stockSwing===50?{}:{swing:stockSwing}),steps,tracks,...(backbeat?{fillEdits,padMotion,padPreset:program.id,padRegions:bloom.regions,padPatch:bloom.patch.map((v,i)=>i===11?50:i===16?0:v)}:{}),gridEffect:fx,...serializeFxSong(rig.fxRack,fxLocks),chorus,tape,scan,organ,
   ...(trackTwoAssigned?{trackTwo:{engine:trackTwoEngine,cutoff:bassCutoff,resonance:bassResonance}}:{}),
   ...(bass.notes.length?{bassLoop:bass.snapshot()}:{}),
   ...(pad.notes.length||hasPadMotion()?{pressureBloom:{length:pad.length,notes:pad.notes}}:{}),
   organLoop:take.snapshot(),...(part?{rings:part}:{}),...(rig.engine==="Rings"?{rollView:"Rings"}:{}),engine:rig.engine==="Rings"?"Organ":rig.engine,arpMode,engineArps:{...engineArps},master:Number($("master").value),filter:Number($("filter").value)};
 if(cardMode){
   const nativeWtsSnapshot=modulePanel&&nativeWtsHydrated?nativeWtsRoll.snapshot():undefined;
   if(nativeWtsSnapshot!==undefined)pattern.simNativeWts=nativeWtsSnapshot;
   setCardBusy(true);msg("Saving "+songName+"…");
   // Omitting Rings preserves the card's lane. Undoing its first take must clear it.
   const {revision}=await cardRequest("POST",JSON.stringify({revision:cardRevision,pattern:{...pattern,rings:part}}));
   cardRevision=revision;parkedStockGridLatch=stockGridFxLatch;
   if(nativeWtsSnapshot!==undefined){nativeWtsSaved=JSON.stringify(nativeWtsSnapshot);paintNativeWtsStatus();}
   // Knobs and some performance controls deliberately remain live while the
   // card writes. Track all edits, not just the special Grid FX latch case.
   const latchChanged=stockMixerPersistence()&&JSON.stringify(snapshotStockGridLatch()??emptyStockGridLatch())!==JSON.stringify(stockGridFxLatch??emptyStockGridLatch());
   unsaved=latchChanged||editSerial!==savedEditSerial;
   msg("Saved "+songName+" · revision "+revision+(latchChanged?" · Unsaved Grid FX changes":unsaved?" · Unsaved changes":""));return revision;
 }else{localStorage.setItem(storage,JSON.stringify(pattern));parkedStockGridLatch=stockGridFxLatch;unsaved=false;msg("Saved in this browser");}
 }catch(e){msg(cardMode?"Could not save "+songName+" · "+e.message:"Browser storage unavailable");}
 finally{if(cardMode)setCardBusy(false);}}
$("save").onclick=save;
async function loadProject(initial=false){if(cardBusy)return;disarmStockMixer();disarmStockMacro();pendingDrumRecord.clear();disarmSampleFlipRecord();disarmKeyboardRecord();if(stockDrumRecordArmed||sliceRecordArmed){stockDrumRecordArmed=false;disarmSliceRecord();render();}if(view==="LiveSlicePoints")openSequencer();modulePanel?.startTarget(null);modulePanel?.cancelTrackTwoHold();closeTrackTwoPicker();releaseTrackTwoSession();cancelStepModifiers();try{
 cancelSampleRec();
 let p,card;
 if(cardMode){
   setCardBusy(true);card=await cardRequest("GET");p=card.pattern;
 }else{
   const raw=localStorage.getItem(storage)||localStorage.getItem("circuitbuddy.pattern.v2")||localStorage.getItem("circuitbuddy.pattern.v1");
   if(!raw){msg("No saved pattern in this browser");return;}p=JSON.parse(raw);
 }
 if(!int(p.bpm,40,240))throw Error();
 if(p.version===1&&validSteps(p.steps,32)){const old=p.steps;p.steps=Array.from({length:128},(_,i)=>(i>>4)<4&&i%16<8?old[(i>>4)*8+i%16]:{on:false,velocity:96,repeats:1});p.tracks=names.map(()=>({macro:[...defaults],mute:false}));p.version=2;}
 if(p.version===2&&validSteps(p.steps,128)){
   const old=p.steps;p.steps=Array.from({length:8*stride},(_,i)=>i%stride<16?old[Math.floor(i/stride)*16+i%stride]:{on:false,velocity:96,repeats:1});
   p.tracks=p.tracks.map((track,i)=>({...track,color:colours[i],sound:i}));p.patternLength=16;p.version=3;
 }
 if(p.version!==3||!int(p.patternLength,8,64)||p.patternLength%8||!validSteps(p.steps,8*stride)||!Array.isArray(p.tracks)||p.tracks.length!==8||!p.tracks.every(t=>t&&typeof t.mute==="boolean"&&/^#[0-9a-f]{6}$/i.test(t.color)&&Array.isArray(t.macro)&&t.macro.length===8&&t.macro.every(v=>int(v,0,127))))throw Error();
 p.tracks.forEach((t,i)=>{if(t.sound===undefined)t.sound=i;if(!int(t.sound,0,7)||(t.sampleMode!==undefined&&!stockSampleModes.includes(t.sampleMode))||(t.sampleReverse!==undefined&&typeof t.sampleReverse!=="boolean")
  ||(t.stockMixerLevel!==undefined&&!int(t.stockMixerLevel,0,127))||(t.stockMixerPan!==undefined&&!int(t.stockMixerPan,-100,100))
  ||(t.stockDelaySend!==undefined&&!int(t.stockDelaySend,0,127))||(t.stockReverbSend!==undefined&&!int(t.stockReverbSend,0,127))
  ||(t.sideChainPreset!==undefined&&!int(t.sideChainPreset,0,7))||(t.sideChainSource!==undefined&&!int(t.sideChainSource,0,7))
  ||(t.sampleBeatMatch!==undefined&&!validBeatMatch(t.sampleBeatMatch))
  ||(t.sampleNoteMode!==undefined&&!["keyboard","slice"].includes(t.sampleNoteMode))
  ||(t.sampleSliceCount!==undefined&&!stockSliceCounts.includes(t.sampleSliceCount))
  ||(t.sampleSliceTrims!==undefined&&!validSliceTrims(t.sampleSliceTrims))
  ||(t.sampleChoke!==undefined&&typeof t.sampleChoke!=="boolean")||(t.stockStepLength!==undefined&&![16,32].includes(t.stockStepLength))
  ||(t.stockStart!==undefined&&!int(t.stockStart,0,31))||(t.stockEnd!==undefined&&!int(t.stockEnd,0,31))
  ||(t.stockStart??0)>(t.stockEnd??31)
  ||(t.stockPlayOrder!==undefined&&!rhythmPlayOrderKeys.includes(t.stockPlayOrder))
  ||(t.stockSyncRate!==undefined&&!int(t.stockSyncRate,0,rhythmSyncLabels.length-1)))throw Error();});
 if(p.fillEdits!==undefined&&!(Array.isArray(p.fillEdits)&&p.fillEdits.length===128&&p.fillEdits.every(s=>s===null||validStep(s))))throw Error("Invalid Fill steps");
 const savedGridMap=card?.stockGridFxSlots;
 if(savedGridMap!==undefined&&(!savedGridMap||![1,2].includes(savedGridMap.version)||!validGridSlots(savedGridMap.slots)||
    Object.keys(savedGridMap).sort().join(",")!==(savedGridMap.version===1?"slots,version":"edits,slots,version")))
   throw Error("Invalid stock Grid FX pack mapping");
 const restoredGridSlots=savedGridMap?.slots??DEFAULT_GRID_SLOTS,restoredGridLatch=p.stockGridFxLatch;
 const restoredGridEdits=savedGridMap?.version===2?savedGridMap.edits:{};
 validatedPackEdits(restoredGridSlots,restoredGridEdits);
 const restoredGridWritable=card?.stockGridFxPackWritable===true,restoredGridRevision=restoredGridWritable?card.stockGridFxPackRevision:null;
 if(restoredGridWritable&&!/^[a-f0-9]{64}$/.test(restoredGridRevision))throw Error("Invalid stock Grid FX pack revision");
 if(restoredGridLatch!==undefined&&!validStockGridLatch(restoredGridLatch))throw Error("Invalid stock Grid FX latch");
 const changedGridMap=restoredGridLatch!==undefined&&!gridLatchMatchesMap(restoredGridLatch,restoredGridSlots);
 const restoredFX=p.gridEffect??"";
 if(restoredFX!==""&&!menus.effects.items.slice(1).some(([name])=>name===restoredFX))throw Error();
 const restoredChorus=p.chorus===undefined?{...defaultChorus}:p.chorus;
 if(!restoredChorus||typeof restoredChorus.on!=="boolean"||!int(restoredChorus.mode,0,2)||!int(restoredChorus.tone,0,127))throw Error();
 const restoredTape=p.tape===undefined?defaultTape:p.tape;if(!validTape(restoredTape))throw Error("Invalid WTS Tape FX");
 const {fxRack:restoredFxRack,fxLocks:restoredFxLocks}=restoreFxSong(p);
 const savedDelayPreset=p.stockDelayPreset===undefined?DEFAULT_DELAY_PRESET:p.stockDelayPreset;if(!int(savedDelayPreset,1,DELAY_PRESETS.length))throw Error("Invalid delay preset");
 const savedReverbPreset=p.stockReverbPreset===undefined?DEFAULT_REVERB_PRESET:p.stockReverbPreset;if(!int(savedReverbPreset,1,REVERB_PRESETS.length))throw Error("Invalid reverb preset");
 const savedSwing=p.swing===undefined?50:p.swing;if(!int(savedSwing,20,80))throw Error();
 const savedScan=p.scan===undefined?defaultScan:p.scan;if(!int(savedScan,0,127))throw Error();
 const slotTwo=p.trackTwo===undefined?{engine:"WTS",cutoff:62,resonance:38}:p.trackTwo;
 if(!slotTwo||!["WTS","Bass"].includes(slotTwo.engine)||!int(slotTwo.cutoff,0,127))throw Error("Invalid Track 2 assignment");
 if(!Object.keys(slotTwo).every(k=>["engine","cutoff","resonance"].includes(k)))throw Error("Invalid Track 2 assignment");
 if(slotTwo.resonance!==undefined&&!int(slotTwo.resonance,0,127))throw Error("Invalid Track 2 assignment");
 const restoredOrgan=p.organ??defaultOrgan,engine=p.engine??"WTS";
 if(!int(restoredOrgan.stops,0,3)||!int(restoredOrgan.speed,0,127)||!["Organ","WTS"].includes(engine))throw Error();
 const restoredLoop=p.organLoop===undefined?new OrganLoop(p.patternLength):OrganLoop.load(p.organLoop);
 const restoredBass=p.bassLoop===undefined?new OrganLoop(p.patternLength):OrganLoop.load({...p.bassLoop,rotor:{}});
 const restoredPad=p.pressureBloom===undefined?new OrganLoop(p.patternLength):OrganLoop.load({...p.pressureBloom,rotor:{}});
 const restoredMotion=p.padMotion===undefined?{}:p.padMotion;
 if(!validPadMotion(restoredMotion,restoredPad.length))throw Error("Invalid pad automation");
 const restoredPatch=p.padPatch??defaultPatch;
 if(!validPatch(restoredPatch))throw Error("Invalid Buddy Play patch");
 let restoredProgram=stockProgram;
 if(p.padPreset && p.padPreset!==stockProgram.id){
   await getPrograms();restoredProgram=programs.find(entry=>entry.id===p.padPreset);
   if(!restoredProgram)throw Error("Saved Play preset is unavailable");
 }
 const restoredRegions=p.padRegions;
 if(restoredRegions!==undefined&&!validBloomRegions(restoredRegions,restoredProgram.takes,restoredPad.length))throw Error("Invalid pad loop points");
 if(!int(p.arpMode??0,0,3)||!int(p.master??75,0,100)||!int(p.filter??0,-64,63))throw Error("Invalid mixer or arp setting");
 if(p.engineArps!==undefined && (!p.engineArps || !Object.keys(engineArps).every(name=>int(p.engineArps[name],0,3))))throw Error("Invalid synth arp setting");
 const showRings=(initial && query.get("view")==="rings") || p.rollView==="Rings";
 const focus=showRings?ringsIndex:engine==="Organ"?organIndex:0;
 rings.setLane(p.rings);ringsVersion++;
 trackTwoAssigned=p.trackTwo!==undefined;trackTwoEngine=slotTwo.engine;bassCutoff=slotTwo.cutoff;bassResonance=slotTwo.resonance??38;
 for(const name of Object.keys(engineArps))engineArps[name]=p.engineArps?.[name]??p.arpMode??0;
 setLabEngine(focus);organ={...restoredOrgan};rig.setOrgan(organ);
 clearGridPerformance();configureStockGridSlots(restoredGridSlots,restoredGridEdits,restoredGridRevision,restoredGridWritable);cancelDials();
 sendFamily="delay";restoreTrackSends(p.tracks,savedReverbPreset,savedDelayPreset);
 restoreTrackMix(p.tracks);
 if(!initial)stop();
 rig.resetGridRepeatHistory();
 bassLoop=restoredBass;
 modulePanel?.setTrackTwoEngine?.(trackTwoEngine);
 padLoop=restoredPad;padMotion=restoredMotion;heardMacros={};motionSelection=motionPoint(padMotion,"resonance");
 padRoll.reset();
 if(initial && padSelected() && query.get("view")==="motion")editPage="padMotion";
 programRequest++;presetNotice="";programEdits.clear();
 installProgram(restoredProgram,presetCache.player(restoredProgram),null);
 warmNearbyPresets();
 bloom.setRegions(restoredRegions);bloom.setPatch(restoredPatch);
 resetMotion();
 setTape(restoredTape);
 rig.setFxRack(r=>Object.assign(r,restoredFxRack.snapshot()));
 fxLocks=restoredFxLocks;fxLockSession=new FxLockSession(fxLocks);
 tapTempo.reset();
 organLoop=restoredLoop;cancelAll();scan=savedScan;rig.setScan(scan);chorus=restoredChorus;rig.setChorus(chorus);setEffect(restoredFX);steps=p.steps;tracks=p.tracks;patternLength=p.patternLength;stockSwing=savedSwing;fillEdits=p.fillEdits??Array(128).fill(null);$("tempo").value=p.bpm;
 setArp(engineArps[rig.engine]);$("master").value=p.master??75;$("filter").value=p.filter??0;
 if(cardMode)cardRevision=card.revision;
 if(modulePanel){
   nativeWtsHydrated=false;nativeWtsRoll.reset();resetNativeKit();nativeEmptySlot=null;selectTrack(0);selectKeyboardEngine("Drums");
   await modulePanel.open(card.revision);
   nativeWtsRoll.restore(p.simNativeWts??[]);
   nativeWtsSaved=JSON.stringify(nativeWtsRoll.snapshot());nativeWtsHydrated=true;
 }
 unsaved=false;route();restoreStockGridLatch(restoredGridLatch);render();
 msg((cardMode?(card.recovered?"Recovered":"Loaded")+" "+songName+" · revision "+card.revision:"Reloaded from this browser")+
   (changedGridMap?" · Grid FX mapping changed · latches off":""));
 }catch(e){
   if(modulePanel){nativeWtsHydrated=false;modulePanel.fail(e);}
   if(initial&&e.status===404&&!modulePanel&&!query.has("project")){
     if(query.get("duet")==="1"){
       rings.setLane({length:16,level:75,base:60,notes:[[60,64,67],[62,65,69]].flatMap((chord,i)=>
         chord.map(pitch=>({step:i*8,pitch,velocity:96,gate:3})))});
       msg("Buddy Backbeat · unsaved practice duet");
     }
   }else{
     msg(cardMode?"Could not load "+songName+" · "+e.message:"Could not read saved pattern");
     return false;
   }
 }finally{if(cardMode)setCardBusy(false);}
 return true;
}
$("load").onclick=()=>loadProject();
let clearedLabBackup=null;
const storeControls=document.querySelector(".store > .controls");
const newClearBtn=storeControls?el("button",storeControls,"","New / Clear"):null;
const undoClearLabBtn=storeControls?el("button",storeControls,"","Undo clear"):null;
async function resetNativeDraft(notes){
 if(!modulePanel?.ownsSelection()){
   if(modulePanel&&nativeWtsHydrated)nativeWtsRoll.restore(notes);
   return true;
 }
 const draft={length:patternLength,bpm:bpm(),rows:tracks.map((_,lane)=>
   Array.from({length:patternLength},(_,step)=>{
     const hit=steps[lane*stride+step];return hit.on&&!hit.muted?hit.velocity:0;
   })),wts:notes};
 setCardBusy(true);
 try{
   nativeWtsRoll.stop();resetNativeKit();nativeEmptySlot=null;
   selectTrack(0);selectKeyboardEngine("Drums");
   modulePanel.setTrackTwoEngine(trackTwoEngine);
   await modulePanel.open(cardRevision,draft);
   nativeWtsRoll.restore(notes);
   return true;
 }catch(error){
   msg("Draft retained · Buddy Grid could not reopen: "+error.message);return false;
 }finally{setCardBusy(false);render();}
}
if(newClearBtn){
 newClearBtn.id="newClearProject";newClearBtn.type="button";
 newClearBtn.title="Reset patterns, loops, and tracks to a clean blank project";
 newClearBtn.onclick=async()=>{
  if(cardBusy)return;
  if(stockMixerPersistence()&&gridDraftTypeChanged()){msg("Save Grid FX Pack or discard the type draft first.");return;}
  clearedLabBackup={
   patternLength,stockSwing,stockReverbPreset,stockDelayPreset,bpm:bpm(),steps:structuredClone(steps),tracks:structuredClone(tracks),fillEdits:structuredClone(fillEdits),
   fx,stockGridLatch:snapshotStockGridLatch(),fxRack:rig.fxRack.snapshot(),fxLocks:fxLocks.snapshot(),chorus:structuredClone(chorus),tape:structuredClone(tape),scan,organ:structuredClone(organ),
   organLoop:organLoop.snapshot(),bassLoop:bassLoop.snapshot(),padLoop:padLoop.snapshot(),padMotion:structuredClone(padMotion),nativeWtsRoll:nativeWtsRoll.snapshot(),
   rings:rings.snapshot(recordTick()),trackTwoAssigned,trackTwoEngine,bassCutoff,bassResonance,engineArps:{...engineArps},
   master:Number($("master").value),filter:Number($("filter").value)
  };
  cancelSampleRec();stop();cancelAll();clearGridPerformance();cancelDials();rig.resetGridRepeatHistory();
  if(parkedStockGridLatch!==undefined)parkedStockGridLatch=emptyStockGridLatch();
  patternLength=16;stockSwing=50;
  steps=Array.from({length:8*stride},()=>({on:false,velocity:96,repeats:1}));
  tracks=names.map((_,i)=>({macro:[...defaults],mute:false,color:colours[i],sound:i}));
  if(rig.stockSampleTuning())restoreTrackSends(tracks);
  if(stockMixerPersistence())restoreTrackMix(tracks);
  fillEdits=Array(128).fill(null);
  trackTwoAssigned=false;trackTwoEngine="WTS";bassCutoff=62;bassResonance=38;
  organLoop=new OrganLoop(16);bassLoop=new OrganLoop(16);padLoop=new OrganLoop(16);padMotion={};
  rings.setLane(null);ringsVersion++;
  setEffect("");rig.setFxRack(r=>r.returnToDry());fxLocks=new FxLockStore();fxLockSession=new FxLockSession(fxLocks);chorus={...defaultChorus};rig.setChorus(chorus);setTape(defaultTape);scan=defaultScan;rig.setScan(scan);
  organ={...defaultOrgan};rig.setOrgan(organ);$("tempo").value=120;
  for(const name of Object.keys(engineArps))engineArps[name]=0;
  setArp(0);$("master").value=75;$("filter").value=0;
  if(undoClearLabBtn)undoClearLabBtn.hidden=false;
  dirty();route();render();
  if(await resetNativeDraft([]))msg("New blank project ready · click Undo clear to restore");
 };
}
if(undoClearLabBtn){
 undoClearLabBtn.id="undoClearLab";undoClearLabBtn.type="button";undoClearLabBtn.hidden=true;
 undoClearLabBtn.onclick=async()=>{
  if(stockMixerPersistence()&&gridDraftTypeChanged()){msg("Save Grid FX Pack or discard the type draft first.");return;}
  if(cardBusy||!clearedLabBackup)return;
  const b=clearedLabBackup;clearedLabBackup=null;
  cancelSampleRec();stop();cancelAll();clearGridPerformance();cancelDials();rig.resetGridRepeatHistory();
  patternLength=b.patternLength;stockSwing=b.stockSwing;$("tempo").value=b.bpm;steps=b.steps;tracks=b.tracks;fillEdits=b.fillEdits;
  if(rig.stockSampleTuning())restoreTrackSends(tracks,b.stockReverbPreset,b.stockDelayPreset);
  if(stockMixerPersistence())restoreTrackMix(tracks);
  setEffect(b.fx);rig.setFxRack(r=>Object.assign(r,b.fxRack));fxLocks=FxLockStore.load(b.fxLocks);fxLockSession=new FxLockSession(fxLocks);chorus=b.chorus;rig.setChorus(chorus);setTape(b.tape);scan=b.scan;rig.setScan(scan);
  organ=b.organ;rig.setOrgan(organ);
  organLoop=OrganLoop.load(b.organLoop);bassLoop=OrganLoop.load({...b.bassLoop,rotor:{}});
  padLoop=OrganLoop.load({...b.padLoop,rotor:{}});padMotion=b.padMotion;
  rings.setLane(b.rings);ringsVersion++;
  trackTwoAssigned=b.trackTwoAssigned;trackTwoEngine=b.trackTwoEngine;bassCutoff=b.bassCutoff;bassResonance=b.bassResonance??38;
  Object.assign(engineArps,b.engineArps);setArp(engineArps[rig.engine]);
  $("master").value=b.master;$("filter").value=b.filter;
  undoClearLabBtn.hidden=true;
  dirty();route();restoreStockGridLatch(b.stockGridLatch);render();
  if(await resetNativeDraft(b.nativeWtsRoll??[]))msg("Restored cleared project");
  else{clearedLabBackup=b;undoClearLabBtn.hidden=false;}
 };
}
for(const id of ["midi","line"])$(id).onclick=()=>{if(id==="midi")midi=!midi;else line=!line;const on=id==="midi"?midi:line;
 $(id).lastChild.textContent=on?" Connected":" Disconnected";$(id).setAttribute("aria-pressed",on);route();render();};
$("pop").onclick=()=>{enable().catch(()=>{});pop=window.open("fm1.html","circuitbuddy_fm1","popup,width=720,height=540");if(pop)pop.focus();else msg("Allow the pop-up to open the FM-1 window");};
let screenWindow;
$("openScreen").onclick=()=>{
 if(!screenWindow || screenWindow.closed)screenWindow=window.open("screen.html","_blank","popup,width=300,height=300");
 if(screenWindow)screenWindow.focus();
 else msg("Allow the pop-up to open the screen");
};
window.addEventListener("pagehide",()=>{releaseTrackTwoSession();screenWindow?.close();});
window.addEventListener("message",async e=>{
 if(e.origin!==location.origin||![pop,$("fm").contentWindow].includes(e.source)||e.data?.app!=="CircuitBuddy")return;
 const m=e.data,peer=e.source===pop?"pop":"dock",voice=peer+"-"+m.k;
 if(m.type==="ready"){sendState(true);return;}
 if(m.type==="nativeWtsScan"){
   const target=nativeWtsScanView();
   if(target&&target.token===m.token&&nativeWtsRoll.editScan(m.token,scan,m.d,m.clear===true)){
     dirty();render();
   }
   return;
 }
 if(nativeEmptyActive()&&(["delta","menuTurn","presetTurn","padMarker"].includes(m.type)||
    m.type==="button"&&["FX","REC","EDIT","SEQ","SEL","ARP","ENV","LFO","HOME"].includes(m.b)))return;
 if(m.type==="button"&&m.b==="FX"){
   if(modulePanel?.ownsSelection())modulePanel.afterPanelInput(openFmEffects);
   else openFmEffects();
   return;
 }
 if(editPage==="trackTwoPicker"){
   if(m.type==="button"){
     if(m.b==="SEL"){applyTrackTwo();return;}
     closeTrackTwoPicker();
     if(["SEQ","HOME"].includes(m.b))return;
   }else if(m.type==="menuTurn"&&Number.isSafeInteger(m.d)){
     if(m.d)stageTrackTwo(trackTwoEngine==="WTS"?"Bass":"WTS");
     return;
   }else if(["delta","engineTurn","presetTurn"].includes(m.type))return;
 }
 if(bassFocused()){
   if(editPage==="arp"&&Number.isSafeInteger(m.d)&&
      (m.type==="menuTurn"||m.type==="delta"&&m.field==="velocity")){
     setArp(arpMode+m.d);return;
   }
   if(m.type==="delta"&&Number.isSafeInteger(m.d)){
     if(editPage!=="arp"){
       if(m.field==="velocity")setBassCutoff(clamp(bassCutoff+m.d,0,127));
       else if(m.field==="repeats")setBassResonance(clamp(bassResonance+m.d,0,127));
     }
     return;
   }
   if(m.type==="button"&&["ARP","ENV","LFO","EDIT","HOME","SEL","REC"].includes(m.b)){
     openPage("engines");return;
   }
 }
 if(m.type==="engineTurn"&&Number.isSafeInteger(m.d)){turnEngine(m.d);return;}
 if(editPage==="padRoll"&&padSelected()&&m.type==="delta"&&Number.isSafeInteger(m.d)){
   if(m.field==="velocity")padRoll.turn(m.d);
   if(m.field==="repeats")padRoll.move(m.d);
   if(m.field==="insert")padRoll.changeGate(m.d);
   if(m.field==="noteVelocity")padRoll.turnVelocity(m.d);
   return;
 }
 if(editPage==="padRoll"&&padSelected()&&m.type==="menuTurn"&&Number.isSafeInteger(m.d)){
   padRoll.turnPitch(-m.d);
   return;
 }
 if(padSelected()&&editPage==="padLoop"&&m.type==="padMarker"&&m.index===bloom.editor.index&&
    m.program===program.name&&Number.isFinite(m.position)&&["loopStart","loopEnd"].includes(m.which)){
   adjustPadMarker(m.which,Math.round(clamp(m.position,0,1)*bloom.editor.frames));return;
 }
 if(padSelected()&&m.type==="presetTurn"&&Number.isInteger(m.d)){
   try{await getPrograms();const index=programs.findIndex(p=>p.id===requestedProgram);
     await chooseProgram(programs[clamp(index+m.d,0,programs.length-1)].id);
   }catch(error){msg(error.message);}return;
 }
 if(padSelected()&&m.type==="button"&&m.b==="LFO"){openMotion();return;}
 if(padSelected()&&editPage==="padMotion"){
   const control=m.type==="menuTurn"?"lane":m.type==="delta"?({velocity:"from",repeats:"to"})[m.field]:null;
   if(control && Number.isInteger(m.d)){motionSelection=editMotion(motionSelection,motionLanes(),padLoop.length,control,m.d);render();return;}
   if(m.type==="button"&&m.b==="SEL"){
     commitMotion();return;
   }
 }
 if(padPerformance()&&m.type==="menuTurn"&&Number.isInteger(m.d)){
   padFocus=clamp(padFocus+m.d,0,controlNames.length-1);render();return;
 }
 if(padPerformance()&&m.type==="delta"&&Number.isInteger(m.d)&&["velocity","repeats"].includes(m.field)){
   changePad(padFocus,padFocus>=13?(m.d>0?100:0):panelPatch()[padFocus]+m.d*(m.field==="velocity"?5:1));return;
 }
 const tapePage=editPage==="inserts"&&menus.inserts.items[choices.inserts][0]==="Tape FX";
 if(m.type==="button"){
   if(tapePage&&m.b==="EDIT"){tapeBank=1-tapeBank;render();return;}
   if(padPerformance()&&m.b==="SEL"&&padFocus>=13){changePad(padFocus,100-bloom.patch[padFocus]);return;}
   if(m.b==="EDIT"&&padSelected()){
     if(editPage==="padLoop"){openPage("step");return;}
     bloom.follow();cancelDials();openPage("padLoop");
     await loadSelectedTake();
     return;
   }
   if(m.b==="SEQ"){openSequencer();return;}
   if(m.b==="GLO"){if(m.held){closeMixer();modulePanel?.startTarget(null);$("panelSettings").showModal();}else openMixer();return;}
   if(["SEL","HOME","ARP","ENV"].includes(m.b)){openPage({SEL:"engines",HOME:"engines",ARP:"arp",ENV:"envelope"}[m.b]);return;}
   if(m.b==="LFO"){if(rig.engine==="Organ"){openPage("engines");openOrganPage("edit");$("organRotor").focus();}else msg("No LFO control on this browser engine");return;}
 }
 if(m.type==="menuTurn"&&editPage==="padLoop"&&Number.isInteger(m.d)){
   selectTake(clamp(bloom.editor.index+m.d,0,program.takes.length-1));return;
 }
 if(m.type==="delta"&&editPage==="padLoop"&&padSelected()){
   if(m.field==="insert"&&Number.isInteger(m.d))adjustPadMarker("loopPosition",bloom.editor.loopStart+m.d*markerUnit());
   if(Number.isFinite(m.d)&&Number.isInteger(m.d)&&["velocity","repeats"].includes(m.field)){
     const which=m.field==="velocity"?"loopStart":"loopEnd";
     adjustPadMarker(which,bloom.editor[which]+m.d*markerUnit());
   }
   return;
 }
 if(m.type==="delta"&&["arp","trackfx","envelope"].includes(editPage)&&Number.isInteger(m.d)){
   const slot={velocity:4,repeats:5,insert:6}[m.field];
   if(editPage==="arp"&&m.field==="velocity")setArp(arpMode+m.d);
   if(editPage==="envelope"&&m.field==="velocity")trackControl(3,tracks[selectedTrack()].macro[3]+m.d);
   if(editPage==="trackfx"&&slot)trackControl(slot,tracks[selectedTrack()].macro[slot]+m.d);
   return;
 }
 if(m.type==="menuTurn"&&editPage==="fxrack"&&Number.isInteger(m.d)){
  const ids=["dry","chorus","tape"];
  const next=clamp(ids.indexOf(rig.fxRack.effect)+m.d,0,ids.length-1);
  updateFxRack(r=>r.select(ids[next]));return;
 }
 if(m.type==="delta"&&editPage==="fxrack"&&Number.isInteger(m.d)){
  const held=heldFxStep();
  const r=rig.fxRack;
  const base=held?fxLocks.resolveStepParams(r,held.track,held.step):r;
  if(m.field==="repeats")updateFxRackParam("mix",base.mix+m.d);
  else if(m.field==="velocity"){
   if(r.activeControl==="mix")updateFxRackParam("mix",base.mix+m.d);
   else if(r.effect==="chorus")updateFxRackParam(r.activeControl,base.chorus[r.activeControl]+m.d);
   else if(r.effect==="tape")updateFxRackParam(r.activeControl,base.tape[r.activeControl]+m.d);
  }
  return;
 }
 if(m.type==="menuTurn"&&menus[editPage]&&Number.isInteger(m.d)){
   chooseMenu(clamp(choices[editPage]+m.d,0,menus[editPage].items.length-1));return;
 }
 if(m.type==="silence"){for(let k=0;k<27;k++)keyUp(peer+"-"+k);return;}
 if(m.type==="key"&&int(m.k,0,26)){
   if(!m.on)keyUp(voice);
   else if(int(m.note,0,127))await keyDown(voice,m.note);
   return;
 }
 if(m.type==="delta"&&tapePage&&Number.isInteger(m.d)){
   const knob=tapeKnobBanks[tapeBank][["velocity","repeats"].indexOf(m.field)];
   if(knob)editTape({[knob.key]:clamp(tape[knob.key]+m.d,0,100)});
   if(m.field==="insert")editTape({on:m.d>0});
   return;
 }
 if(m.type==="delta"&&editPage==="inserts"&&menus.inserts.items[choices.inserts][0]==="Juno chorus"&&Number.isInteger(m.d)){
   if(m.field==="velocity")updateChorus({mode:clamp(chorus.mode+m.d,0,2)});
   if(m.field==="repeats")updateChorus({tone:clamp(chorus.tone+m.d,0,127)});
   if(m.field==="insert")updateChorus({on:m.d>0});
   return;
 }
 if(m.type==="delta"&&editPage==="engines"&&choices.engines===organIndex&&Number.isInteger(m.d)){
   if(m.field==="velocity")updateOrgan({stops:clamp(organ.stops+m.d,0,3)});
   if(m.field==="repeats")updateOrgan({speed:clamp((heardSpeed??organ.speed)+m.d,0,127)});
   return;
 }
 if(m.type==="delta"&&editPage==="engines"&&choices.engines===0&&m.field==="repeats"&&Number.isInteger(m.d)){
   updateScan(scan+m.d);return;
 }
 if(!midi)return;
 if(m.type==="button"&&m.b==="REC"){toggleRecord();return;}
 if(m.type==="button"&&["EDIT","SEQ"].includes(m.b)){editPage=m.b==="EDIT"?"sample":"step";await enable();render();return;}
 if(m.type==="button"&&m.b==="PLAY")togglePlay();if(m.type==="button"&&m.b==="SAVE")save();
 if(m.type==="delta"&&!menus[editPage]&&["velocity","repeats"].includes(m.field)&&Number.isInteger(m.d)){
   if(editPage==="sample"){
     const macro=tracks[Math.floor(selected/stride)].macro;
     if(m.field==="velocity"){
       const start=macro[1]/128,end=start+(1-start)*(macro[2]+1)/128;
       macro[1]=clamp(macro[1]+m.d,0,Math.min(127,Math.ceil(end*128)-1));
       macro[2]=clamp(Math.round((end-macro[1]/128)/(1-macro[1]/128)*128)-1,0,127);
     }else macro[2]=clamp(macro[2]+m.d,0,127);
   }else{
     const step=editorStep(selected);
     writeEditorStep(selected,{...step,[m.field]:clamp(step[m.field]+m.d,1,m.field==="velocity"?127:4)});
   }
   dirty();render();}
});
window.addEventListener("pagehide",()=>{cancelSampleRec();releaseChord();stop();if(pop&&!pop.closed)pop.close();});
window.addEventListener("blur",cancelAll);
let midiPaint=0;
setupHardwareMidi({
 padControl(cc,value){
   if(inPadMotion()&&view==="Steps"&&cc>=21&&cc<=28){
     const i=cc-21;changeMotionDial(i,Math.round(value*motionMax(i)/127));return true;
   }
   if(padPerformance()&&view==="Steps"&&cc>=21&&cc<=28){changePad(cc-21,value*100/127);return true;}
   if(!buddyShortcuts()||editPage!=="padLoop"||!(cc>=21&&cc<=28||cc===86||cc===87))return false;
   if(cc===21||cc>=25&&cc<=28)changePad(cc-21,value*100/127);
   if(cc===24)adjustPadMarker("loopPosition",value*lastLoopPosition()/127);
   if(cc===22||cc===23)adjustPadMarker(cc===22?"loopStart":"loopEnd",Math.round(value*120/127)*2400);
   return true;
 },
 enableAudio:enable,
 noteOn:keyDown,
 noteOff:keyUp,
 setTone:value=>{if(chorus.tone!==value)updateChorus({tone:value});},
 setScan:value=>{
   if(scan===value)return;
   scan=value;rig.setScan(value);
   if(!midiPaint)midiPaint=requestAnimationFrame(()=>{midiPaint=0;dirty();render();});
 },
});
if(cardMode && query.get("module")==="buddy-grid"){
 let lowerOctave=0, moduleSlot=0;
  modulePanel=nativeGrid({pack:packName,project:songName,openPacks:kind=>packPicker.open(kind),
   openEffects:shiftKey=>openTrackFX({shiftKey}),openGridFx:openGridFX,notify:msg,openTrackTwoPicker,closeTrackTwoPicker,resetTrackTwo:()=>{
     nativeWtsRoll.stop();resetNativeKit();releaseTrackTwoSession();
     if(nativeEmptySlot!==null&&!modulePanel?.ownsSelection()){
       nativeEmptySlot=null;selectKeyboardEngine("Drums");
     }
     render();
   },
   toggleBassRecord:()=>{if(bassFocused())toggleRecord();},resetSection:resetGuestSection,cueAvailability:paintNativeCueStatus,
   wtsAvailability:()=>{if(modulePanel)sendState();},
   applyStart(target,delta,index=1){
     if(target.slot===9&&index===1)updateScan(scan+delta);
     else if(target.slot===1&&nativeKitLockFields[index]){
       const now=nativeKitStartTarget();
       if(!now||now.key!==target.key)return;
       const value=clamp(now.values[index]+delta,0,127);
       if(now.step===null)changeDial(index,{kind:"macro",lane:now.lane,min:0,max:127},value);
       else{
         if(now.section==="Fill")fillEdits[now.lane*16+now.step]={...now.hit,[nativeKitLockFields[index]]:value};
         else steps[now.lane*stride+now.step][nativeKitLockFields[index]]=value;
         dirty();render();
       }
     }
   },
   saveProject:()=>{finishPad();return save();},reloadProject:()=>loadProject(),
   transport:togglePlay,unlock:()=>rig.enable().catch(error=>msg(error.message)),
   receive({midi:messages,notes,edits,cue}){
     const precedingSection=guestSection?.live;
     if(cue&&["Verse","Fill"].includes(cue.live)&&
        (cue.pending===null||["Verse","Fill"].includes(cue.pending)&&cue.pending!==cue.live)){
       guestSection=cue;paintNativeCueStatus();
     }else resetGuestSection();
     let label="",kitMaskChanged=Boolean(nativeKitMask&&precedingSection!==guestSection?.live);
     if(kitMaskChanged)clearNativeKitTarget();
     for(const word of messages){
       const status=word&255,control=(word>>>8)&127,value=(word>>>16)&127;
       if(moduleSlot===1&&trackTwoEngine==="WTS"&&status>=166&&status<=172){
         const before=JSON.stringify(nativeWtsRoll.snapshot());
         if(nativeWtsRoll.receive(word)){
           if(JSON.stringify(nativeWtsRoll.snapshot())!==before)dirty();
           paintNativeWtsStatus();
           sendState();
         }
       }
       if(status===0xaf&&moduleSlot===0&&(control===113||control===114))
         kitMaskChanged=updateNativeKitMask(control,value)||kitMaskChanged;
       if(status===0xad && moduleSlot===7 && padSelected()){
         if(control===104 && editPage!=="padRoll")openPage("padRoll");
         if(control===103 && value===0 && editPage==="padRoll")openPage("step");
       }
       if(status===0xaf && control===109 && value===1 && (padSelected()||bassFocused()))toggleRecord();
       if(status===0xaf && control===95 && value===1)openMixer();
       if(status===0xaf && control===92){
         // The guest labels the chord with its zero-based engine slot.
         // Do not open a global ARP for another lane or an old focus reply.
         if(value===moduleSlot && bassFocused())openPage("arp");
         continue;
       }
       if(status===0xaf && control===119 && value>=1 && value<=15){
         if(value<=8)selectTrack(value-1);
         const slot=value<=8?0:value-8;
         const wasBass=bassFocused();
         if(moduleSlot!==slot){
           nativeWtsRoll.clearFocus();
           if(slot!==0){nativeKitMask=0;clearNativeKitTarget();}
         }
         if(trackTwoFocus&&slot!==1){finishBass();liveBass.clear();releaseBassKeys();closeTrackTwoPicker();}
         trackTwoFocus=slot===1;
         if(bassFocused()&&!bassAudio&&!restoringBass)restoredBassVoice().catch(error=>{if(bassFocused())msg(error.message);});
         moduleSlot=slot;
         const name=rehearsalSlots[slot];
         if(name){
           nativeEmptySlot=null;
           if(!(slot===1&&editPage==="trackTwoPicker"))selectKeyboardEngine(name);
         }else{
           nativeEmptySlot=slot+1;
           // Empty fixture slots still emit keyboard MIDI. Retire only the
           // prior live input; scheduled WTS/Organ/Play parts keep their clock.
           pendingNotes.clear();releaseChord();panelArp.clear();
           for(const id of [...livePad.keys()])keyUp(id);
           for(const id of [...liveRings.keys()])liveOff(id);
           finishPad();
           if(organArmed){organLoop.finish(recordTick());organArmed=false;}
           if(rings.recording)rings.finish(recordTick());
           leaveRhythmEffectView();kitPages=false;editPage="nativeEmpty";render();
         }
         if(wasBass!==bassFocused())syncArpMode();
         label="Slot "+(slot+1)+" · "+(name==="Buddy Play"?program.name:name==="Drums"?"Drum Kit":slot===1?trackTwoEngine:name??"Empty");
       }
       if(status===0xa5 && control===127 && (value===63||value===65))
         lowerOctave=clamp(lowerOctave+(value===65?1:-1),-2,2);
       if(status===0xa5 && control>=24 && control<=48){
         const id="module-pad-"+control;
         if(value)keyDown(id,29+control-24+12*lowerOctave,value);else keyUp(id);
       }
     }
     for(const [lane,,velocity] of notes)if(velocity && tracks[lane])
       enable().then(()=>rig.drum(tracks[lane].sound,velocity,rig.ctx.currentTime,tracks[lane].macro,lane)).catch(error=>msg(error.message));
     for(const [lane,step,on,velocity] of edits){
       const hit=steps[lane*stride+step];
       if(hit){hit.on=on;if(on)hit.velocity=velocity;else clearNativeKitLocks(hit);dirty();}
     }
     if(kitMaskChanged)render();
     return label;
   }});
}
if(!cardMode)configureStockGridSlots(DEFAULT_GRID_SLOTS);
$("fm").src="fm1.html";render();
// Start alongside the project read. If warmup fails, Play retries on the live context.
if(backbeat)rings.preload().catch(()=>{});
if(cardMode){
 // Keep Play reachable while protecting the rest of the project during hydration.
 const locked=[];
 function lockSiblings(node){
   for(const child of node.children){
     if(playButtons.includes(child)||child.inert)continue;
     if(playButtons.some(button=>child.contains(button)))lockSiblings(child);
     else{child.inert=true;locked.push(child);}
   }
 }
 lockSiblings(document.body);
 initialProject=loadProject(true).finally(()=>{
   for(const child of locked)child.inert=false;
   initialProject=null;render();
   if(padSelected() && query.has("preset")){
     const launch=new URL(location.href);launch.searchParams.delete("preset");history.replaceState(null,"",launch);
     getPrograms().then(()=>chooseProgram(query.get("preset"))).catch(e=>msg(e.message));
   }
 });
}
