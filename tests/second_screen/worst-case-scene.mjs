// Worst-case rehearsal scene (ROADMAP "Next playable slices" item 4), offline and repeatable.
// One seeded scene drives the real bridge rack (web/engine-slots.js), the real Rhythm kit voice
// engine (web/drum-engine.wasm through web/drum-simulator.js) and the real second-screen decoder
// (web/logical-state.js) on a deterministic MIDI clock:
//   - a 16-sound kit with long overlapping tails (2.4 s cymbal, open hats, ride) and a full 16-hit step;
//   - Bass (slot 3) playing a chorded loop and FM (slot 4) playing while it records an Overdub pass,
//     with its roll open on the FM-1 (redraw on every clock) and live Buddy Grid / FM-1 keys;
//   - a sample-editor waveform/trim edit and a kit page on the second screen, which drops mid-message
//     and returns with a fresh snapshot.
// The FM-1 side of the same drop (the real firmware sender) is tests/store/test_worst_case_scene.py.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {SimulatedRhythm,demoSample} from "../../web/drum-simulator.js";
import {newKit,placePads} from "../../web/drum-kit.js";
import {blankPhrase} from "../../web/jacquard-take.js";
import {engineSlots} from "../../web/engine-slots.js";
import {createState,receive} from "../../web/logical-state.js";

const RATE=8000, BPM=120, TICKS_PER_SECOND=BPM/60*24;   // 24 PPQN at 120 BPM: 48 clocks a second
const KIT_VOICES=8, KIT_QUEUE=32;                        // rhythm-companion/drum-engine.c
const LANE_NOTES=4;                                      // checkedPhrase: at most four notes on a synth step
// Work queued by one incoming MIDI event (a clock, a key, a pad), stated before measuring:
//  - kit hits <= 16: one step holds at most 16 sounds, half of the 32-entry hit queue that the
//    audio thread drains once per 128-frame block, so a whole step can never be dropped;
//  - bridge-to-FM-1 messages <= 32: 1 forwarded clock + per synth lane (2 lanes) four note-ons,
//    four retrigger note-offs and four expiring gates (24) + 1 rack publish + the roll view's
//    base, pin and frame messages (3) + one polyphony part for a one-bar roll + one Scan focus = 31.
//    "Four expiring gates" holds for this scene's phrases; a phrase whose many long gates all end
//    on one clock could exceed it, which is why the bound is checked, not assumed;
//  - storage writes <= 2: one save per event (a take finishing on Stop) plus one slack;
//  - SysEx bytes to the FM-1 <= 600: 32 short messages plus one roll polyphony part (<= 141 bytes).
const BOUND={kitHits:16,fmMessages:32,storageWrites:2,fmBytes:600};
assert(BOUND.kitHits<=KIT_QUEUE/2);

function mulberry32(seed){
  return ()=>{seed=seed+0x6D2B79F5|0;let t=Math.imul(seed^seed>>>15,1|seed);
    t=t+Math.imul(t^t>>>7,61|t)^t;return ((t^t>>>14)>>>0)/4294967296;};
}
const wasm=await WebAssembly.compile(readFileSync(new URL("../../web/drum-engine.wasm",import.meta.url)));
const streams=Object.fromEntries(["sample-editor","kit","phrase"].map(name=>
  [name,readFileSync(new URL(`../../design/second-screen/scenario-${name}.syx`,import.meta.url))]));
const decoded=s=>{const {updates,_buf,_in,...rest}=s;return structuredClone(rest);};
const fresh=bytes=>{const s=createState();receive(s,bytes);return decoded(s);};
const blank=decoded(createState()), same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
// After a drop, the decoder must hold exactly what an undropped decoder holds after the same snapshot,
// and every field the snapshot carries must equal a fresh decode of it. (A recorded scenario snapshot
// may omit a message, e.g. the kit scenario has no TRANSPORT; such fields keep their last value in
// both decoders. tests/store/test_worst_case_scene.py checks the firmware's real snapshot is complete.)
function assertRecovered(live,pre,snapshot,label){
  const reference=createState();receive(reference,pre);receive(reference,snapshot);
  assert.deepEqual(live,decoded(reference),label+": the drop left no trace");
  const want=fresh(snapshot);
  for(const key of Object.keys(want))if(!same(want[key],blank[key]))assert.deepEqual(live[key],want[key],label+": "+key);
}
// A byte offset strictly inside the n-th SysEx message of a stream with this command.
function insideMessage(bytes,cmd,n=0){
  let seen=0;
  for(let i=0;i<bytes.length;i++)if(bytes[i]===0xF0 && bytes[i+4]===cmd && seen++===n)return i+6;
  throw Error("no message "+cmd);
}

function scene(seed){
  const random=mulberry32(seed), pick=list=>list[Math.floor(random()*list.length)];
  const samples=Array.from({length:16},(_,i)=>demoSample(i,RATE));
  const rhythm=new SimulatedRhythm(wasm,samples);
  const storage=new Map(), sent=[], hits=[], log=[];
  let work={kitHits:0,fmMessages:0,storageWrites:0,fmBytes:0}, worst={...work}, worstAt={};
  const fm={send(m){m=Array.from(m);sent.push(m);log.push("fm "+m.join());work.fmMessages++;work.fmBytes+=m.length;}};
  const kit={binding:()=>({pack:0,project:3}),sampleRefs:()=>Array.from({length:16},(_,i)=>i),
    sendKitHit(packet){work.kitHits++;hits.push(packet);log.push("hit "+packet[6]+" "+packet[7]);
      const ok=rhythm.receive(packet);assert(ok,"the kit queue accepted every hit");return ok;},
    drumNote(){},showKit(){},selectSlotKit(){},usePrimaryPads(){},clearPrimaryPads(){}};
  const reports=[];
  const rack=engineSlots({fm,kit,report:r=>reports.push(r),lengthMode:()=>"fixed",
    storage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>{work.storageWrites++;storage.set(k,v);},removeItem:k=>storage.delete(k)}});
  // Count work for one incoming event and keep the worst case.
  const event=(fn,...args)=>{
    work={kitHits:0,fmMessages:0,storageWrites:0,fmBytes:0};
    const result=fn(...args);
    for(const k of Object.keys(work))if(work[k]>worst[k]){worst[k]=work[k];worstAt[k]=args[0];}
    return result;
  };
  const cr=d=>event(rack.receiveCR,d), fromFM=d=>event(rack.receiveFM,d);

  // Kit: 16 sounds, two bars. Long tails on every bar line, a seeded busy middle, one full step.
  const k=newKit(Array.from({length:16},(_,i)=>i));k.shape=1;k.positions=placePads(1,12);
  const drumNotes={},drumChords={};
  for(let step=0;step<32;step++){
    const sounds=new Set();
    if(step%16===0)sounds.add(15).add(13).add(0);           // long cymbal, ride, kick
    if(step%4===2)sounds.add(10).add(14);                    // open hat and splash: 0.55 s tails
    for(let s=0;s<16;s++)if(random()<0.18)sounds.add(s);
    if(step===24)for(let s=0;s<16;s++)sounds.add(s);         // the worst step: every sound at once
    const list=[...sounds].map(s=>({pitch:48+s,velocity:60+Math.floor(random()*67),gate:1}));
    if(list.length){drumNotes[step]=list[0];if(list.length>1)drumChords[step]=list.slice(1);}
  }
  const synthPhrase=(bars,low,high,maxGate)=>{
    const notes={},chords={};
    for(let step=0;step<bars*16;step++){
      if(random()<0.45)continue;
      const pitches=new Set();
      const size=1+Math.floor(random()*LANE_NOTES);
      while(pitches.size<size)pitches.add(low+Math.floor(random()*(high-low)));
      const list=[...pitches].map(pitch=>({pitch,velocity:40+Math.floor(random()*80),gate:1+Math.floor(random()*maxGate)}));
      notes[step]=list[0];if(list.length>1)chords[step]=list.slice(1);
    }
    return {...blankPhrase(),bars,notes,chords};
  };
  const bassPhrase=synthPhrase(2,36,60,40);                 // gates up to 40 ticks: tails cross steps and the loop
  const fmPhrase=synthPhrase(1,60,84,30);
  rack.restore([{type:1,kit:k,phrase:{...blankPhrase(),bars:2,notes:drumNotes,chords:drumChords}},
    {type:2,patch:[32,1,70]},{type:4,patch:[62,38,0,0],phrase:bassPhrase},{type:6,patch:[1,64,0,48],phrase:fmPhrase}]);
  const before=rack.snapshot(), kitBefore=rack.kitState();

  // Focus FM (slot 4), arm an Overdub pass, open its roll on the FM-1.
  cr([175,119,11]);cr([175,109,4]);cr([175,109,1]);cr([173,104,60]);
  assert.match(reports.at(-1),/Track 4 \(FM\) · ARMED · overdub/);

  // The second screen: a waveform/trim edit on the sample editor, then the kit page later.
  const screen=createState(), editor=streams["sample-editor"], kitPage=streams.kit;
  let feed=[...editor], connected=true, dropAt=-1;
  const display={};
  const dropTick=150+Math.floor(random()*20), returnTick=dropTick+3*48;   // gone for three seconds

  // Clock, audio and players. One clock = RATE/48 frames of kit audio, rendered in 128-frame blocks.
  const block=new Float32Array(128);
  let frames=0, peakVoices=0, liveKeys=new Map();
  const render=()=>{
    frames+=RATE/TICKS_PER_SECOND;
    while(frames>=128){rhythm.render(block);frames-=128;peakVoices=Math.max(peakVoices,rhythm.core.kit_active());}
  };
  const bars=4, ticks=bars*96;
  cr([250]);
  for(let tick=0;tick<ticks;tick++){
    cr([248]);
    // Display bytes ride the same link: a few bytes a clock, MIDI clock bytes interleaved mid-SysEx.
    if(connected && feed.length){receive(screen,[...feed.splice(0,24),0xF8]);}
    if(tick===dropTick){
      // Mid-phrase: the FM-1 starts the kit page, and the link dies inside a kit message.
      display.beforeDrop={trim:screen.trim,loop:screen.loop,active_pair:screen.active_pair,view:screen.view,
        cursor:screen.cursor,page:screen.page,peaks:screen.peaks.length};
      assert.equal(feed.length,0,"the sample-editor snapshot arrived before the drop");
      dropAt=insideMessage(kitPage,0x32);
      receive(screen,kitPage.subarray(0,dropAt));connected=false;
      display.kitSelectedBefore=fresh(kitPage).kit_selected;
    }
    if(tick===returnTick){connected=true;feed=[...kitPage];}   // reconnect: the FM-1 answers the request with a full snapshot
    // Players: Buddy Grid keys and FM-1 keys on the recording FM lane, finger drums on the kit.
    if(tick%6===3 && random()<0.5){
      const key=24+Math.floor(random()*24);
      if(!liveKeys.has("grid"+key)){cr([165,key,30+Math.floor(random()*97)]);liveKeys.set("grid"+key,tick+1+Math.floor(random()*30));}
    }
    if(tick%12===5 && random()<0.6){
      const pitch=60+Math.floor(random()*24);
      if(!liveKeys.has("fm"+pitch)){fromFM([158,pitch,40+Math.floor(random()*80)]);liveKeys.set("fm"+pitch,tick+2+Math.floor(random()*20));}
    }
    if(tick%24===11){const pad=pick([0,1,2,3,4,5,6,7]);event(rack.finger,pad,100);event(rack.finger,pad,0);}
    for(const [name,end] of liveKeys)if(end<=tick){
      if(name.startsWith("grid"))cr([165,+name.slice(4),0]);else fromFM([142,+name.slice(2),0]);
      liveKeys.delete(name);
    }
    render();
  }
  if(feed.length)receive(screen,feed.splice(0));
  // Hold a Buddy Grid key through Stop: its note-off must still arrive when it is let go.
  if(!liveKeys.has("grid40")){cr([165,40,99]);liveKeys.set("grid40",0);}
  cr([252]);
  for(const name of liveKeys.keys())name.startsWith("grid")?cr([165,+name.slice(4),0]):fromFM([142,+name.slice(2),0]);
  for(let i=0;i<Math.ceil(3*RATE/128);i++)rhythm.render(block);   // longer than the 2.4 s cymbal
  return {rack,sent,hits,log,storage,before,kitBefore,after:rack.snapshot(),kitAfter:rack.kitState(),
    reports,worst,worstAt,peakVoices,voicesEnd:rhythm.core.kit_active(),screen:decoded(screen),display,dropAt};
}

const run=scene(20261213);

// 1. Every note-on the bridge sends has its note-off, no key is started twice, nothing stays on.
const active=new Map();let noteOns=0,maxPerKey=0;const onsByChannel={};
for(const m of run.sent){
  if(m[0]<0x80 || m[0]>0x9F)continue;
  const ch=m[0]&15,key=ch+":"+m[1],on=m[0]>=0x90 && m[2]>0;
  const n=(active.get(key)??0)+(on?1:-1);
  assert(n>=0,"note-off without a note-on: "+m);
  active.set(key,n);maxPerKey=Math.max(maxPerKey,n);
  if(on){noteOns++;onsByChannel[ch]=(onsByChannel[ch]??0)+1;}
}
assert.equal(maxPerKey,1,"a sounding key is released before it is started again");
assert.deepEqual([...active.values()].filter(Boolean),[],"every note-on has its note-off after Stop");
assert(onsByChannel[8]>=40,"Bass (channel 9) played its chorded loop");
assert(onsByChannel[9]>=40,"FM (channel 10) played while it recorded");
assert.ok(run.hits.length>=150,"the kit fired its tails, the full step and finger hits");
// 2. Kit voices overlap to the engine's limit and all tails finish.
assert.equal(run.peakVoices,KIT_VOICES,"overlapping tails fill all eight kit voices");
assert.equal(run.voicesEnd,0,"every kit voice ends after its tail");
// 3. Lane isolation and edit state: the drum and Bass lanes, the kit map and its pads are unchanged.
assert.deepEqual(run.after[0],run.before[0],"drum lane and kit unchanged by the scene");
assert.deepEqual(run.after[2],run.before[2],"Bass lane unchanged while FM records");
assert.deepEqual(run.kitAfter,run.kitBefore,"kit pad map unchanged");
const recorded=Object.keys(run.after[3].phrase.notes).length;
assert(recorded>Object.keys(run.before[3].phrase.notes).length,"the FM Overdub pass kept new notes");
assert.equal(run.after[3].phrase.bars,1,"a fixed Overdub keeps the one-bar loop");
assert.deepEqual(JSON.parse(run.storage.get("CircuitBuddy.Slots.0.3")),run.after,"the finished take is saved");
assert.match(run.reports.at(-1),/take saved in bridge/);
// 4. Display recovery: after the drop, the live decoder equals a fresh decode of the snapshot.
assertRecovered(run.screen,streams["sample-editor"],streams.kit,"scene reconnect");
assert.equal(run.screen.kit_selected,run.display.kitSelectedBefore,"selected pad unchanged by the drop");
const editorState=fresh(streams["sample-editor"]);
assert.deepEqual(run.display.beforeDrop,{trim:editorState.trim,loop:editorState.loop,active_pair:editorState.active_pair,
  view:editorState.view,cursor:editorState.cursor,page:editorState.page,peaks:100},"trim/loop edit fully shown before the drop");
// The same drop inside the waveform edit itself, and across a page change, for every cut point.
for(const [pre,post] of [["sample-editor","sample-editor"],["phrase","sample-editor"],["sample-editor","kit"],["kit","phrase"]]){
  const a=streams[pre];
  for(let cut=1;cut<a.length;cut++){
    const s=createState();receive(s,a);receive(s,a.subarray(0,cut));receive(s,streams[post]);
    assertRecovered(decoded(s),a,streams[post],`${pre} cut at ${cut} then ${post} snapshot`);
  }
}
const markers=createState();
receive(markers,streams["sample-editor"]);receive(markers,streams["sample-editor"].subarray(0,insideMessage(streams["sample-editor"],0x20)));
assert.deepEqual([markers.trim,markers.loop],[editorState.trim,editorState.loop],"a cut MARKERS message leaves the old trim/loop in place");
// 5. Bounded work per event.
for(const [k,limit] of Object.entries(BOUND))assert(run.worst[k]<=limit,`${k} per event ${run.worst[k]} exceeds ${limit} (at ${run.worstAt[k]})`);
assert.equal(run.worst.kitHits,16,"the full step is the kit's worst burst");
// 6. Repeatable: the same seed gives the same MIDI, hits, take and screen; another seed differs.
const digest=r=>createHash("sha256").update(JSON.stringify([r.log,r.after,r.screen])).digest("hex");
const again=scene(20261213);
assert.equal(digest(again),digest(run),"the scene is repeatable");
assert.notEqual(digest(scene(7)),digest(run),"the seed drives the scene");

console.log(`Worst-case scene: ${noteOns} synth note-ons all released, ${run.hits.length} kit hits (peak ${run.peakVoices}/${KIT_VOICES} voices, 0 at end), `+
  `FM Overdub ${recorded} steps, screen drop at byte ${run.dropAt} recovered to a fresh snapshot, `+
  `worst per event: ${run.worst.fmMessages}/${BOUND.fmMessages} messages, ${run.worst.fmBytes}/${BOUND.fmBytes} bytes, ${run.worst.kitHits}/${BOUND.kitHits} hits, ${run.worst.storageWrites}/${BOUND.storageWrites} saves.`);
