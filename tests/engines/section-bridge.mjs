// Cue Verse / Fill through the bridge (slice 3 follow-up): the rack's launcher sees every realtime
// byte from the Rhythm before the players, so a cued Fill swaps every synth track on the next bar.
import assert from "node:assert/strict";
import {engineSlots} from "../../web/engine-slots.js";
import {blankPhrase} from "../../web/jacquard-take.js";

const saved=new Map(),sent=[],reports=[];
const storage={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)};
let project=5;
const kit={binding:()=>({pack:7,project}),drumNote:()=>{},showKit:()=>{}};
const rack=engineSlots({storage,kit,fm:{send:m=>sent.push(m)},report:r=>reports.push(r)});
rack.project();
rack.receiveCR([175,119,11]);rack.receiveFM([240,125,67,66,66,3,4,247]);   // Bass on track 4
rack.receiveCR([175,119,12]);rack.receiveFM([240,125,67,66,66,4,6,247]);   // FM on track 5
assert.deepEqual(rack.snapshot().map(s=>s&&s.type).slice(3,5),[4,6]);
const notes=(bars,pitch)=>({...blankPhrase(),bars,notes:{0:{pitch,velocity:100,gate:5}}});
const events=[];
const launch=rack.sections({onEvent:e=>events.push(e)});
assert.equal(launch.status(),"Live: Verse");
assert(launch.store("Fill","Engine 4",notes(1,40)));
assert(launch.store("Fill","Engine 5",notes(1,72)));

const onAt=[];                                                  // [pulse, channel, pitch] of every note-on
let pulse=-1;
const clock=(code,n=1)=>{while(n-->0){if(code===248)pulse++;const before=sent.length;rack.receiveCR([code]);
  for(const m of sent.slice(before))if((m[0]&0xf0)===0x90 && m[2])onAt.push([pulse,m[0]&15,m[1]]);}};

clock(250);clock(248,60);                                       // Start, then most of bar 1
assert(launch.cue("Fill"));
assert.match(reports.at(-1),/Live: Verse \/ Next: Fill/);       // the cue is reported at once
const before=onAt.length;
clock(248,36);                                                   // pulses 60-95: still Verse
assert.equal(launch.live,"Verse");
assert(!onAt.slice(before).some(([,,p])=>p===40||p===72));
assert.equal(launch.tick,95);
clock(248,1);                                                    // pulse 96: the bar line (pulse 0 was the first after Start)
assert.equal(launch.live,"Fill");
assert.equal(events.at(-1).kind,"launch");
assert.equal(reports.at(-1),"Live: Fill");
clock(248,2);                                                    // step one of the Fill
const fill=onAt.filter(([t,,p])=>p===40||p===72);
assert.equal(fill.length,2);                                     // one note from each track...
assert.equal(fill[0][0],fill[1][0]);                             // ...on the same pulse
assert(fill[0][0]>=96 && fill[0][0]<=97,String(fill[0][0]));

// A second cue that cannot launch (no Verse... a track without a pattern) is skipped, not half-played.
launch.store("Verse","Engine 5",null);
launch.cue("Verse");clock(248,96);
assert.equal(launch.live,"Fill");
assert(events.some(e=>e.kind==="skipped"));
// Stop drops a pending cue.
launch.store("Verse","Engine 5",notes(1,64));
launch.cue("Verse");clock(252);
assert.equal(events.at(-1).kind,"cancelled");
rack.stop();
console.log("Section bridge: Rhythm clock drives the launcher before the players; Fill swaps both synth tracks on the bar line, unready cue skipped, Stop cancels.");

// A same-project refresh preserves a cue; a true change clears it and its LCD band.
{
  const events=[];
  const songs=new Map(),offset=sent.length;
  const other=engineSlots({storage:{getItem:k=>songs.get(k),setItem:(k,v)=>songs.set(k,v)},kit,fm:{send:m=>sent.push(m)},report:r=>reports.push(r)});
  other.project();
  other.receiveCR([175,119,11]);other.receiveFM([240,125,67,66,66,3,4,247]);
  const old=other.sections({onEvent:e=>events.push(e)});
  assert(old.store("Fill","Engine 4",notes(1,42)));
  other.receiveCR([250]);
  for(let i=0;i<30;i++)other.receiveCR([248]);
  assert(old.cue("Fill"));
  other.project();
  assert.equal(old.pending.section,"Fill");
  project=6;
  other.project();
  assert.equal(old.pending,null);
  assert.equal(events.at(-1).kind,"cancelled");
  assert(sent.slice(offset).some(m=>m.join()==="240,125,67,66,108,0,247"),"clear the old FM-1 cue band");
  const n=reports.length;
  other.receiveCR([251]); // A new project has no reliable section phase until Start.
  for(let i=30;i<=96;i++)other.receiveCR([248]);
  assert(!reports.slice(n).includes("Live: Fill"));
  other.receiveCR([175,120,2]);
  assert.equal(reports.at(-1),"Press Play to cue a section.");
  assert.equal(old.cue("Fill"),null,"the old launcher is stopped");

  other.receiveCR([175,119,12]);other.receiveFM([240,125,67,66,66,4,6,247]);
  const next=other.sections();
  assert(!next.store("Fill","Engine 4",notes(1,42)));
  assert(next.store("Fill","Engine 5",notes(1,71)));
  other.receiveCR([250]);
  assert(next.cue("Fill"));
  const start=sent.length;
  for(let i=0;i<=96;i++)other.receiveCR([248]);
  const hit=sent.slice(start).filter(m=>(m[0]&0xf0)===0x90&&m[2]);
  assert(hit.some(m=>m[1]===71));
  assert(!hit.some(m=>m[1]===42));
  const afterLaunch=sent.length;
  project=7;
  other.project();
  assert(sent.slice(afterLaunch).some(m=>m.join()==="240,125,67,66,108,0,247"),"clear a timed launch banner too");
  other.stop();
}
