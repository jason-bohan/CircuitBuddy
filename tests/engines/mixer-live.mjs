// Visual Mixer on real rig state (slice 7 follow-up): the bridge publishes the Buddy
// Mixer state it has, web/mixer.html shows only that. Controls the rig cannot apply are
// disabled, meters without data stay blank, and the demo is unchanged with no bridge.
import assert from "node:assert/strict";
import {mock} from "node:test";
import * as files from "../../web/rhythm-sample.js";
import {newKit} from "../../web/drum-kit.js";
import {mixerFeed,MIXER_CHANNEL} from "../../web/mixer-feed.js";
import {liveMixer,liveChannelStatus} from "../../web/mixer-live.js";
import {createMixer,mixerSource} from "../../web/mixer.js";

const cb=[240,125,67,66];
const tick=()=>new Promise(r=>setTimeout(r,5));

// 1. Feed and view model, no MIDI: a rack, a kit trim echo and a snapshot.
{
  let t=0;const posts=[];
  const feed=mixerFeed({channel:{postMessage:m=>posts.push(m)},now:()=>t});
  //          kit       WTS(focus) empty  Bass   empty  empty  empty  Formant
  feed.rack([1,2,1, 2,1,2, 0,0,0, 4,1,1, 0,0,0, 0,0,0, 0,0,0, 8,1,1]);
  let view=liveMixer(feed.snapshot());
  assert.deepEqual(view.channels.map(c=>c.name),["Drum kit","WTS","Empty","Bass","Empty","Empty","Empty","Formant"]);
  assert.deepEqual(view.channels.map(c=>c.level),Array(8).fill(null),"nothing read yet: every level blank");
  assert.equal(view.channels[1].focused,true);
  assert.equal(view.channels[0].fader,"rhythm","a kit without a native route belongs to the Rhythm mixer");
  assert.equal(liveChannelStatus(view,3).label,"Waiting for FM-1");

  feed.mask(0b10000001);                                // the bridge routes kit and Formant natively
  feed.message([...cb,107,6,7,64,247]);                 // FM-1 reports Formant trim 64%
  feed.message([...cb,107,7,1,3,4,82,90,5,7,247]);      // snapshot: open, slot 4 Bass at 82%, output 90%, L5 R7
  view=liveMixer(feed.snapshot());
  assert.equal(view.channels[7].level,64);
  assert.equal(view.channels[3].level,82);
  assert.equal(view.channels[3].selected,true);
  assert.equal(view.channels[0].fader,"native");
  assert.equal(view.channels[0].level,null,"the kit's level was never reported");
  assert.equal(view.master.level,90);
  assert.deepEqual(view.master.meter,[5,7]);
  assert.equal(view.mixerOpen,true);
  assert.equal(posts.at(-1).slots[3].level,82,"each change is published");

  // A Rhythm knob on an unselected synth slot: its old reading no longer holds.
  feed.message([...cb,107,7,1,1,2,100,90,5,7,247]);
  feed.knob(3);
  assert.equal(liveMixer(feed.snapshot()).channels[3].level,null);
  // A rack change of engine also drops the reading; a project load drops them all.
  feed.message([...cb,107,7,1,3,4,82,90,5,7,247]);
  feed.rack([1,2,1, 2,1,2, 0,0,0, 5,1,1, 0,0,0, 0,0,0, 0,0,0, 8,1,1]);
  assert.equal(liveMixer(feed.snapshot()).channels[3].level,null,"Bass became Chord");
  feed.sent([...cb,80,0,1,0,247]);
  assert.deepEqual(liveMixer(feed.snapshot()).channels.map(c=>c.level),Array(8).fill(null));
  // A snapshot naming a different engine than the rack is not applied.
  feed.message([...cb,107,7,1,3,4,50,90,0,0,247]);
  assert.equal(liveMixer(feed.snapshot()).channels[3].level,null);

  // 2. Unavailable controls are disabled: the rig has no mute, solo or sends, and this
  //    page never sets a level itself.
  view=liveMixer(feed.snapshot());
  for(const ch of view.channels)assert.deepEqual(ch.controls,{level:false,mute:false,solo:false,send:false});
  assert.deepEqual(view.master.controls,{level:false,mute:false});
  assert.equal(view.channels[2].level,null);
  assert.equal(liveChannelStatus(view,2).blocked,true);
  assert.equal(liveChannelStatus(view,2).label,"Empty slot");

  // 3. Blank meters stay blank: no slot meter ever; master only while Mixer is open and fresh.
  assert(view.channels.every(c=>c.meter===null));
  feed.message([...cb,107,7,0,1,2,100,90,9,9,247]);    // Mixer closed: FM-1 no longer samples its cells
  view=liveMixer(feed.snapshot());
  assert.equal(view.master.meter,null);
  assert.equal(view.master.note,"Open Buddy Mixer for meters");
  feed.message([...cb,107,4,1,247]);                    // reopened, no fresh snapshot yet
  assert.equal(liveMixer(feed.snapshot()).master.meter,null);
  feed.message([...cb,107,7,1,1,2,100,90,3,4,247]);
  assert.deepEqual(liveMixer(feed.snapshot()).master.meter,[3,4]);
  // The overlay can close and reopen before the meter expires, without a snapshot
  // while the FM-1 is on another page. Only the meter should be invalidated.
  feed.message([...cb,107,4,0,247]);
  view=liveMixer(posts.at(-1));
  assert.equal(view.mixerOpen,false);
  assert.equal(view.channels[1].level,100,"the Extended trim stays visible while editing off-mixer");
  assert.equal(view.master.level,90);
  assert.equal(view.master.meter,null);
  feed.message([...cb,107,4,1,247]);
  view=liveMixer(posts.at(-1));
  assert.equal(view.mixerOpen,true);
  assert.equal(view.master.meter,null,"reopening before the next snapshot does not revive the old peaks");
  assert.equal(view.master.note,"Waiting for meter");
  assert.equal(view.channels[1].level,100);
  feed.message([...cb,107,7,1,1,2,99,90,1,8,247]);
  view=liveMixer(posts.at(-1));
  assert.equal(view.channels[1].level,99);
  assert.deepEqual(view.master.meter,[1,8],"the first fresh snapshot restores the stereo meter");
  t+=1500;                                              // snapshots stopped arriving
  assert.equal(liveMixer(feed.snapshot()).master.meter,null,"a stale meter goes blank");

  // Disconnect publishes a final not-connected state.
  feed.close();
  assert.equal(posts.at(-1).connected,false);
}

// 3b. The FM-1's 107/9 report: every slot trim and FM-1 Out at once, no SELECT, no snapshot.
{
  const asked=[];
  const feed=mixerFeed({channel:null,trims:()=>asked.push("trims")});
  //          kit       WTS(focus) empty  Bass   Chord  FM     Organ  Formant
  feed.rack([1,2,1, 2,1,2, 0,0,0, 4,1,1, 5,1,1, 6,1,1, 7,1,1, 8,1,1]);
  assert.equal(asked.length,1,"a new rack asks for the report");
  feed.mask(0b10000000);                                // Formant routed natively, kit not
  feed.message([...cb,107,9,100,73,100,41,55,0,88,64,90,247]);
  let view=liveMixer(feed.snapshot());
  assert.deepEqual(view.channels.map(c=>c.level),[null,73,null,41,55,0,88,64],
    "every routed slot shows its trim; the kit and empty slot stay with the Rhythm / blank");
  assert.equal(view.master.level,90);
  assert.equal(liveChannelStatus(view,5).label,"Trimmed to 0%");
  // A later report follows a change on an unselected slot.
  feed.message([...cb,107,9,100,73,100,47,55,0,88,64,90,247]);
  assert.equal(liveMixer(feed.snapshot()).channels[3].level,47);
  // Malformed reports are ignored.
  feed.message([...cb,107,9,100,73,100,120,55,0,88,64,90,247]);
  feed.message([...cb,107,9,100,73,100,20,55,0,88,64,247]);
  assert.equal(liveMixer(feed.snapshot()).channels[3].level,47);
  feed.rack([1,2,1, 2,1,2, 0,0,0, 4,1,1, 5,1,1, 6,1,1, 7,1,1, 8,1,1]);
  assert.equal(asked.length,1,"an unchanged rack asks nothing");
  feed.sent([...cb,80,0,2,0,247]);
  assert.equal(asked.length,2,"a project load asks again");
}

// Physical Rhythm sends are not the Buddy slot's effects, even when the indices match.
{
  const feed=mixerFeed({channel:null});
  feed.rack([0,0,0, 7,1,2]);
  const tracks=Array.from({length:8},(_,i)=>({track:i+1,delay:null,reverb:null}));
  tracks[1].reverb=0;tracks[1].delay=94;tracks[7].delay=127;
  const sends={source:"rhythm-midi-cc",active:true,tracks};
  feed.sends(sends);
  const view=liveMixer(feed.snapshot());
  assert.equal(view.rhythmSends.active,true);
  assert.deepEqual(view.rhythmSends.tracks,tracks);
  assert.equal(view.channels[1].name,"Organ");
  assert.equal(view.channels[1].controls.send,false);
  assert.equal(view.channels[7].name,"Empty","Rhythm Track 8 is still shown in the separate send bank");

  feed.sends({...sends,active:false});
  const unbound=liveMixer(feed.snapshot()).rhythmSends;
  assert.equal(unbound.active,false);
  assert(unbound.tracks.every(t=>t.delay===null && t.reverb===null),
    "an unbound project must not show the previous project's sends");
  assert(liveMixer({...feed.snapshot(),rhythmSends:undefined}).rhythmSends.tracks.every(t=>t.delay===null && t.reverb===null),
    "older bridge broadcasts have no send observations");
}

// 4. Demo mode is unchanged without a bridge.
{
  let t=0;
  const source=mixerSource({now:()=>t});
  assert.equal(source.live(),null);
  const demo=createMixer();
  assert.deepEqual(demo.channels.map(c=>[c.name,c.source,c.level,c.send,c.mute,c.solo]),[
    ["Kick","Drum",-4,6,false,false],["Snare","Drum",-9,28,false,false],["Hats","Drum",-15,12,false,false],["Perc","Drum",-12,18,false,false],
    ["Bass","FM-1",-8,0,false,false],["WTS","FM-1",-14,20,false,false],["Organ","FM-1",-11,32,false,false],["FM","FM-1",-16,14,false,false]]);
  assert.deepEqual(demo.master,{name:"Main",source:"Rhythm stereo",level:-3,mute:false});
  assert.equal(source.receive({kind:"other"}),false);
  const feed=mixerFeed({channel:null});
  assert(source.receive(feed.snapshot()));
  assert.equal(source.live().live,true);
  t+=3000;
  const tracks=Array.from({length:8},(_,i)=>({track:i+1,delay:64,reverb:0}));
  feed.sends({source:"rhythm-midi-cc",active:true,tracks});
  feed.rack([0,0,0,2,1,2]);
  feed.message([...cb,107,7,1,1,2,73,90,5,7,247]);
  source.receive(feed.snapshot());
  assert.equal(source.live().channels[1].level,73);
  assert.deepEqual(source.live().master.meter,[5,7]);
  assert.equal(source.live().rhythmSends.tracks[0].reverb,0);
  const assertOffline=(model)=>{
    assert.equal(model.connected,false);
    assert.equal(model.status,"Bridge disconnected · waiting for live mixer data");
    assert(model.channels.every(ch=>ch.level===null && !ch.controls.level));
    assert.equal(model.master.level,null);
    assert.equal(model.master.meter,null);
    assert.equal(model.rhythmSends.active,false);
    assert(model.rhythmSends.tracks.every(t=>t.delay===null && t.reverb===null));
  };
  t+=2501;
  assertOffline(source.live());
  // An explicit disconnect retires readings immediately, even with a cached feed payload.
  source.receive(feed.snapshot());
  assert.equal(source.live().channels[1].level,73);
  source.receive({...feed.snapshot(),connected:false});
  assertOffline(source.live());
  const reconnected=mixerFeed({channel:null});
  reconnected.rack([0,0,0,2,1,2]);
  source.receive(reconnected.snapshot());
  assert.equal(source.live().connected,true);
  assert.equal(source.live().channels[1].level,null,"a fresh bridge never inherits the old trim");
  reconnected.message([...cb,107,7,1,1,2,0,88,0,0,247]);
  source.receive(reconnected.snapshot());
  assert.equal(source.live().channels[1].level,0,"a fresh zero is shown as a real reading");
  assert.equal(source.live().master.level,88);
}

// 5. Through the real bridge: a mixer view says hello, the bridge polls the FM-1, and
//    the FM-1's answer reaches the view model. No hello, no poll.
{
  const project=new Uint8Array(0x29484);
  project.set([82,85,83,69]);
  mock.module("../../web/rhythm-sample.js",{exports:{...files,rhythmDirectory:async()=>[],fetchRhythmProject:async()=>project}});
  const {connectBridge}=await import("../../web/fm1-bridge.js");
  const port=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
  const fi=port("CircuitBuddy FM-1"),ri=port("Circuit Rhythm"),toFM=[];
  const emit=(p,data)=>p.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
  const fo={...port(fi.name),send:d=>toFM.push([...d])};
  const settings=new Uint8Array(27);
  settings.set([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7]);settings[25]=1;settings[26]=247;
  const ro={...port(ri.name),send:d=>{if(d[6]===73)emit(ri,settings);}};
  const access=Object.assign(new EventTarget(),{inputs:[fi,ri],outputs:[fo,ro]});
  navigator.requestMIDIAccess=async()=>access;
  const drafts=new Map();
  globalThis.localStorage={getItem:k=>drafts.get(k)??null,setItem:(k,v)=>drafts.set(k,v),removeItem:k=>drafts.delete(k)};
  const view=new BroadcastChannel(MIXER_CHANNEL);
  let latest=null;view.onmessage=({data})=>{if(data.kind==="buddy-mixer")latest=data;};
  let kit;
  const disconnect=await connectBridge(()=>{},undefined,undefined,k=>{kit=k;});
  const polls=()=>toFM.filter(m=>m.length===7 && m[4]===107 && m[5]===7).length;
  try{
    await tick();
    await kit.follow(1,0);
    kit.rack.setKit(newKit([...Array(16).keys()]));
    emit(ri,[175,119,1]);
    await tick();
    assert.equal(polls(),0,"no mixer view, no snapshot requests");
    assert.equal(latest?.slots[0].type,1,"the rack is published as it changes");
    assert.equal(latest.slots[1].engine,"WTS");

    view.postMessage({kind:"buddy-mixer-hello"});
    await tick();
    assert(polls()>=1,"a mixer view starts snapshot polling");
    emit(fi,[...cb,107,4,1,247]);
    emit(fi,[...cb,107,7,1,1,2,73,88,6,6,247]);
    await tick();
    let model=liveMixer(latest);
    assert.equal(model.mixerOpen,true);
    assert.equal(model.channels[1].level,73,"the FM-1's WTS trim shows in the view");
    assert.equal(model.master.level,88);
    assert.deepEqual(model.master.meter,[6,6]);

    // Rhythm knob 2 through the bridge: forwarded unchanged, WTS is selected so the
    // reading stays until the next snapshot updates it.
    const before=toFM.length;
    emit(ri,[175,81,60]);
    assert.deepEqual(toFM.slice(before).filter(m=>m[5]!==7),[[...cb,107,3,1,60,247]]);
    emit(fi,[...cb,107,7,1,1,2,69,88,6,6,247]);
    await tick();
    assert.equal(liveMixer(latest).channels[1].level,69);

    // The FM-1's 107/9 report fills every slot at once, without SELECT or a snapshot.
    assert(toFM.some(m=>m.length===7 && m[4]===107 && m[5]===9),"the bridge asks for the trim report");
    emit(fi,[...cb,107,9,100,58,100,100,100,100,100,100,77,247]);
    await tick();
    model=liveMixer(latest);
    assert.equal(model.channels[1].level,58);
    assert.deepEqual(model.channels.slice(2).map(c=>c.level),Array(6).fill(null),"empty slots stay blank");
    assert.equal(model.master.level,77);

    // A pinned Extended view keeps the last read values when the FM-1 leaves Mixer.
    emit(fi,[...cb,107,4,0,247]);
    await tick();
    model=liveMixer(latest);
    assert.equal(model.mixerOpen,false);
    assert.equal(model.channels[1].level,58);
    assert.equal(model.master.level,77);
    assert.equal(model.master.meter,null);
    emit(fi,[...cb,107,4,1,247]);
    await tick();
    assert.equal(liveMixer(latest).master.note,"Waiting for meter");
    emit(fi,[...cb,107,7,1,1,2,69,88,2,8,247]);
    await tick();
    assert.deepEqual(liveMixer(latest).master.meter,[2,8]);

    // Web mixer edits a supported slot trim through the real bridge, with matching readback.
    const trimStart=toFM.length;
    view.postMessage({kind:"buddy-mixer-trim",slot:1,level:50});
    await tick();
    assert.deepEqual(toFM.slice(trimStart).filter(m=>m[5]===3),[[...cb,107,3,1,45,247]],
      "web trim edit 69->50 sends relative delta -19 (64-19=45)");
    emit(fi,[...cb,107,9,100,50,100,100,100,100,100,100,77,247]);
    await tick();
    assert.equal(liveMixer(latest).channels[1].level,50,"FM-1 readback matches web edit");

    // Subsequent Rhythm knob turn starts from 50% with no gain jump.
    const knobStart=toFM.length;
    emit(ri,[175,81,68]);
    assert.deepEqual(toFM.slice(knobStart).filter(m=>m[5]===3),[[...cb,107,3,1,68,247]]);
    emit(fi,[...cb,107,9,100,54,100,100,100,100,100,100,77,247]);
    await tick();
    assert.equal(liveMixer(latest).channels[1].level,54);
  }finally{disconnect?.();}
  await tick();
  assert.equal(latest.connected,false,"disconnect tells the view");
  const after=polls();
  await new Promise(r=>setTimeout(r,300));
  assert.equal(polls(),after,"polling stops with the bridge");
  view.close();
}

// 6. Bidirectional supported trim edit with no gain jumps, plus distinct line-in & unavailable-meter handling.
{
  const trimsSent=[];
  const chA=new BroadcastChannel(MIXER_CHANNEL);
  const chB=new BroadcastChannel(MIXER_CHANNEL);
  const feed=mixerFeed({channel:chA,trim:(slot,delta)=>trimsSent.push([slot,delta])});
  try{
    feed.rack([1,2,1, 2,1,2, 0,0,0, 4,1,1, 0,0,0, 0,0,0, 0,0,0, 8,1,1]);
    feed.message([...cb,107,9,100,73,100,82,100,100,100,100,90,247]);
    // Mixer closed: supported fader is read-only; web trim edits are ignored.
    let view=liveMixer(feed.snapshot());
    assert.equal(view.channels[3].controls.level,false);
    chB.postMessage({kind:"buddy-mixer-trim",slot:3,level:50});
    await tick();
    assert.deepEqual(trimsSent,[],"closed mixer ignores web trim edits");

    // Mixer open: Bass (slot 3) is editable; kit (slot 0, unrouted) & empty (slot 2) & master stay read-only.
    feed.message([...cb,107,4,1,247]);
    view=liveMixer(feed.snapshot());
    assert.equal(view.channels[3].controls.level,true);
    assert.equal(view.channels[0].controls.level,false);
    assert.equal(view.channels[2].controls.level,false);
    assert.equal(view.master.controls.level,false);

    // Consecutive web edits compute incremental deltas with no double-counting / gain jumps.
    chB.postMessage({kind:"buddy-mixer-trim",slot:3,level:70});
    chB.postMessage({kind:"buddy-mixer-trim",slot:3,level:65});
    chB.postMessage({kind:"buddy-mixer-trim",slot:3,level:60});
    await tick();
    assert.deepEqual(trimsSent,[[3,-12],[3,-5],[3,-5]]);
    assert.equal(liveMixer(feed.snapshot()).channels[3].level,60);

    // Hardware 107/9 readback updates the baseline so next web edit has no gain jump.
    trimsSent.length=0;
    feed.message([...cb,107,9,100,73,100,42,100,100,100,100,90,247]);
    assert.equal(liveMixer(feed.snapshot()).channels[3].level,42);
    chB.postMessage({kind:"buddy-mixer-trim",slot:3,level:50});
    await tick();
    assert.deepEqual(trimsSent,[[3,8]]);

    // Large jump (50 -> 0 -> 100) chunks cleanly into [-64, 63] steps.
    trimsSent.length=0;
    chB.postMessage({kind:"buddy-mixer-trim",slot:3,level:0});
    chB.postMessage({kind:"buddy-mixer-trim",slot:3,level:100});
    await tick();
    assert.deepEqual(trimsSent,[[3,-50],[3,63],[3,37]]);

    // Unknown level (after project reset) disables editing to prevent gain jumps.
    trimsSent.length=0;
    feed.sent([...cb,80,0,1,0,247]);
    assert.equal(liveMixer(feed.snapshot()).channels[3].controls.level,false);
    chB.postMessage({kind:"buddy-mixer-trim",slot:3,level:40});
    await tick();
    assert.deepEqual(trimsSent,[],"unknown level cannot be edited");

    // Distinct external line-in source: unavailable by default, blank meter, independent monitor & dry/wet.
    view=liveMixer(feed.snapshot());
    assert.equal(view.lineIn.available,false);
    assert.equal(view.lineIn.meter,null);
    assert.deepEqual(view.lineIn.controls,{level:false,monitor:false,dryWet:false});
    assert.equal(liveMixer({...feed.snapshot(),lineIn:undefined}).lineIn.available,false);

    feed.lineIn({available:true,source:"AudioBox USB",level:75,monitor:false,dryWet:25,meter:null,
      controls:{level:true,monitor:true,dryWet:true}});
    view=liveMixer(feed.snapshot());
    assert.equal(view.lineIn.available,true);
    assert.equal(view.lineIn.source,"AudioBox USB");
    assert.equal(view.lineIn.meter,null,"unavailable line-in meter stays blank");
    assert.equal(view.lineIn.meterNote,"Meter unavailable");

    // Toggle monitor without changing dry/wet or level; change dry/wet without changing monitor or level.
    chB.postMessage({kind:"buddy-mixer-line-in",monitor:true});
    await tick();
    view=liveMixer(feed.snapshot());
    assert.equal(view.lineIn.monitor,true);
    assert.equal(view.lineIn.dryWet,25,"monitor toggle leaves dry/wet unchanged");
    assert.equal(view.lineIn.level,75);

    chB.postMessage({kind:"buddy-mixer-line-in",dryWet:80});
    await tick();
    view=liveMixer(feed.snapshot());
    assert.equal(view.lineIn.dryWet,80);
    assert.equal(view.lineIn.monitor,true,"dry/wet edit leaves monitor unchanged");
    assert.equal(view.lineIn.level,75);
    assert.equal(view.channels[0].name,"Drum kit","line-in stays separate from Buddy slots");

    feed.close();
    view=liveMixer(feed.snapshot());
    assert.equal(view.lineIn.available,false);
    assert.equal(view.lineIn.meter,null);
    assert.deepEqual(view.lineIn.controls,{level:false,monitor:false,dryWet:false});
  }finally{feed.close();chB.close();}
}

// 7. Slice 7: Extended Mixer stays live and preserves fader & line-in state across FM-1
//    view/Visualizer switches (Kick Trim -> WTS -> Visualizer -> Buddy Mixer reopen).
{
  let t=0;
  const chA=new BroadcastChannel(MIXER_CHANNEL);
  const chB=new BroadcastChannel(MIXER_CHANNEL);
  const feed=mixerFeed({channel:chA,now:()=>t});
  const source=mixerSource({now:()=>t});
  chB.onmessage=({data})=>{source.receive(data);};
  try{
    feed.rack([1,2,1, 2,1,2, 0,0,0, 4,1,1, 0,0,0, 0,0,0, 0,0,0, 8,1,1]);
    feed.mask(0b10000001);
    feed.lineIn({available:true,source:"AudioBox USB",level:72,monitor:true,dryWet:35,meter:null,
      controls:{level:true,monitor:true,dryWet:true}});
    feed.message([...cb,107,4,1,247]);
    feed.message([...cb,107,9,100,68,100,81,100,100,100,100,88,247]);
    feed.message([...cb,107,7,1,1,2,68,88,4,6,247]);
    await tick();

    let model=source.live();
    assert.equal(model.live,true);
    assert.equal(model.connected,true);
    assert.equal(model.mixerOpen,true);
    assert.equal(model.channels[1].level,68);
    assert.equal(model.channels[1].controls.level,true);
    assert.equal(model.channels[3].level,81);
    assert.equal(model.master.level,88);
    assert.deepEqual(model.master.meter,[4,6]);
    assert.equal(model.lineIn.level,72);
    assert.equal(model.lineIn.monitor,true);
    assert.equal(model.lineIn.dryWet,35);

    // Switch FM-1 to Kick Trim (mixerOpen=false, vz=false): Extended stays live and preserves state.
    t+=400;
    feed.message([...cb,107,4,0,247]);
    await tick();
    source.receive({...feed.snapshot(),vz:false});
    model=source.live();
    assert.equal(model.live,true);
    assert.equal(model.connected,true);
    assert.equal(model.mixerOpen,false);
    assert.equal(model.channels[1].level,68);
    assert.equal(model.channels[3].level,81);
    assert.equal(model.channels[1].controls.level,false);
    assert.equal(model.master.level,88);
    assert.equal(model.master.meter,null);
    assert.equal(model.lineIn.available,true);
    assert.equal(model.lineIn.level,72);
    assert.equal(model.lineIn.monitor,true);
    assert.equal(model.lineIn.dryWet,35);
    assert.deepEqual(model.lineIn.controls,{level:true,monitor:true,dryWet:true});

    // Switch FM-1 to WTS (mixerOpen=false, vz=false): fader & line-in state remain preserved.
    t+=400;
    source.receive({...feed.snapshot(),vz:false});
    model=source.live();
    assert.equal(model.live,true);
    assert.equal(model.connected,true);
    assert.equal(model.mixerOpen,false);
    assert.equal(model.channels[1].level,68);
    assert.equal(model.channels[3].level,81);
    assert.equal(model.lineIn.level,72);
    assert.equal(model.lineIn.monitor,true);
    assert.equal(model.lineIn.dryWet,35);

    // Switch FM-1 to Visualizer (mixerOpen=false, vz=true): Extended stays live, read-only trims & line-in intact.
    t+=400;
    source.receive({...feed.snapshot(),vz:true});
    model=source.live();
    assert.equal(model.live,true);
    assert.equal(model.connected,true);
    assert.equal(model.mixerOpen,false);
    assert.equal(model.status,"Buddy Mixer closed · levels as last read");
    assert.equal(model.channels[1].level,68);
    assert.equal(model.channels[3].level,81);
    assert.equal(model.master.level,88);
    assert.equal(model.master.meter,null);
    assert.equal(model.lineIn.available,true);
    assert.equal(model.lineIn.level,72);
    assert.equal(model.lineIn.monitor,true);
    assert.equal(model.lineIn.dryWet,35);

    // Reopen Buddy Mixer over Visualizer (mixerOpen=true, vz=true): editable trims & line-in preserved, meter waits for fresh snapshot.
    t+=400;
    feed.message([...cb,107,4,1,247]);
    await tick();
    source.receive({...feed.snapshot(),vz:true});
    model=source.live();
    assert.equal(model.live,true);
    assert.equal(model.connected,true);
    assert.equal(model.mixerOpen,true);
    assert.equal(model.channels[1].level,68);
    assert.equal(model.channels[1].controls.level,true);
    assert.equal(model.channels[3].level,81);
    assert.equal(model.channels[3].controls.level,true);
    assert.equal(model.master.level,88);
    assert.equal(model.master.meter,null);
    assert.equal(model.master.note,"Waiting for meter");
    assert.equal(model.lineIn.level,72);
    assert.equal(model.lineIn.monitor,true);
    assert.equal(model.lineIn.dryWet,35);
  }finally{feed.close();chB.close();}
}
console.log("Mixer live: bridge state reaches the view, editable trim with matching readback, distinct line-in & blank meters, demo unchanged.");
