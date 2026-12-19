// Undo the last take from the instruments (slice 1 follow-up), through the bridge's engine slots.
// The FM-1 hold-REC gesture (AF 75 06, tests/firmware/test_undo_gesture.py) undoes exactly the last
// Overdub/Replace pass on the selected synth lane: at once when stopped, otherwise at the next
// bar line of the shared transport. Sounding gates are never cut; drums and other lanes are untouched.
import assert from "node:assert/strict";
import {blankPhrase} from "../../web/jacquard-take.js";
import {engineSlots} from "../../web/engine-slots.js";

const n=(pitch,gate,velocity=100)=>({pitch,velocity,gate});
const beat=()=>({...blankPhrase(),bars:2,notes:{0:n(48,3),16:n(49,3)}});
// Eight bars of WTS on slot 3: chord, a long gate across bar 1's line, and Scan automation.
const wts=()=>({...blankPhrase(),bars:8,notes:{0:n(60,11),12:n(62,40),112:n(65,13)},chords:{0:[n(64,19)]},
  automation:{0:{22:41},660:{22:52}}});
const bass=()=>({...blankPhrase(),bars:3,notes:{0:n(40,17),20:n(43,6)}});
const has=(p,step,pitch)=>[p.notes[step],...(p.chords[step]||[])].some(v=>v?.pitch===pitch);
const phrases=snap=>snap.map(s=>s?.phrase);   // the patch is the live knob, not part of the take
const band=m=>m[0]===240 && m[4]===108?[m[5],String.fromCharCode(...m.slice(6,-1))]:null;

function rig(){
  const sent=[],hits=[],reports=[],store=new Map();
  const slots=engineSlots({fm:{send:m=>sent.push({m,at:tick})},report:t=>reports.push(t),transport:()=>{},
    kit:{binding:()=>({pack:2,project:6}),drumNote:(row,v)=>{if(v)hits.push([row,tick]);},showKit:()=>{}},
    storage:{getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)}});
  let tick=-1;
  slots.restore([null,null,{type:1,phrase:beat()},{type:2,phrase:wts(),patch:[32,1,70]},{type:4,phrase:bass()}]);
  slots.receiveCR([175,119,11]);   // focus engine 4 (wire slot 3)
  const api={slots,sent,hits,reports,
    get tick(){return tick;},
    start(){tick=-1;slots.receiveCR([250]);},
    stop(){slots.receiveCR([252]);},
    clock(count=1){while(count-->0){tick++;slots.receiveCR([248]);}},
    fm:m=>slots.receiveFM(m),
    gesture:v=>slots.receiveFM([175,117,v]),
    key:(pitch,v)=>slots.receiveFM([v?158:142,pitch,v]),
    snap:()=>slots.snapshot(),
    bands:()=>sent.map(({m})=>band(m)).filter(Boolean),
    wtsOut:()=>sent.filter(({m})=>(m[0]&240)===144 && (m[0]&15)===3 || (m[0]&240)===128 && (m[0]&15)===3 || m[0]===240 && m[4]===82 && m[5]===3)};
  return api;
}
// One Overdub (or Replace) pass on engine 4 over the running loop: a new note, a Scan move, a held gate.
function pass(r,mode="overdub"){
  if(mode==="replace")r.slots.mode("replace");
  r.gesture(1);r.start();r.clock(1);
  r.key(70,110);r.fm([190,22,99]);r.clock(20);r.key(70,0);
  r.clock(96*8-21);   // one full lap
  r.gesture(1);       // REC tap finishes the pass; the loop keeps playing
  assert(has(r.snap()[3].phrase,0,70),"the pass recorded");
}

// 1. Overdub and Replace: playing, the undo waits for the bar line, then restores every field.
for(const mode of ["overdub","replace"]){
  const r=rig(),before=r.snap(),others=[before[2],before[4]];
  pass(r,mode);
  const recorded=r.snap()[3].phrase;
  assert.notDeepEqual(recorded,before[3].phrase);
  r.clock(30);                                   // mid bar 1 of the second lap
  const at=r.tick;
  r.sent.length=0;r.gesture(6);
  assert.deepEqual(r.bands().at(-1),[0,"Undo at next bar - Engine 4"]);
  r.clock(95-at%96);                             // up to the last tick before the bar line
  assert.deepEqual(r.snap()[3].phrase,recorded,"nothing changes before the bar line");
  r.clock(1);                                    // the bar line
  assert.equal(r.tick%96,0);
  assert.deepEqual(r.snap()[3].phrase,before[3].phrase,mode+": notes, chords, gates, length and automation restored");
  assert.deepEqual([r.snap()[2],r.snap()[4]],others,"drum and Bass lanes untouched");
  assert.deepEqual(r.bands().at(-1),[1,"Undid last take - Engine 4"]);
  r.stop();
}

// 2. The undo lands before the bar's events and cuts no gate. A note sounding across the
//    bar line (pitch 62, 40 ticks from step 12 of bar 1) keeps its own note off.
{
  const r=rig();pass(r);
  r.clock(96*0+80);                              // tick 848: inside bar 1, pitch 62 started at tick 840
  r.sent.length=0;r.gesture(6);r.clock(16);      // tick 864 = bar line of bar 2 (of the lap)
  const offs=()=>r.sent.filter(({m})=>m[0]===131 && m[1]===62);
  assert.deepEqual(offs(),[],"pitch 62 is not cut at the bar line");
  r.clock(24);
  assert.deepEqual(offs().map(o=>o.at),[840+40],"pitch 62 ends on its own gate");
  r.stop();
}

// 3. Drum timing is identical with and without the undo, across the bar line.
{
  const a=rig(),b=rig();pass(a);pass(b);
  a.hits.length=b.hits.length=0;
  a.gesture(6);a.clock(400);b.clock(400);
  assert.deepEqual(a.hits,b.hits,"the drums never skip or double");
  assert(a.hits.length>=4,"the drums played through the bar line");
  // The restored WTS phrase plays its own downbeat at the next lap.
  a.sent.length=0;a.clock(96*16-a.tick);   // the next lap's downbeat
  assert.deepEqual(a.wtsOut().filter(({m,at})=>at===96*16 && (m[0]&240)===144).map(({m})=>m[1]),[60,64]);
  assert(a.wtsOut().some(({m})=>m[0]===240 && m[6]===22 && m[7]===41),"automation restored");
}

// 4. Stopped: lands at once. A second press with nothing to undo changes nothing and says so.
{
  const r=rig(),before=r.snap();pass(r);r.stop();
  r.sent.length=0;r.gesture(6);
  assert.deepEqual(phrases(r.snap()),phrases(before));
  assert.deepEqual(r.bands(),[[1,"Undid last take - Engine 4"]]);
  const undone=r.snap();
  r.sent.length=0;r.gesture(6);
  assert.deepEqual(r.snap(),undone,"second press: no change");
  assert.deepEqual(r.sent.map(s=>s.m),[[240,125,67,66,108,1,...Array.from("Nothing to undo - Engine 4",c=>c.charCodeAt(0)),247]],
    "second press sends only its band message");
}

// 5. A queued undo lands when the transport stops before the bar line.
{
  const r=rig(),before=r.snap();pass(r);r.clock(10);r.gesture(6);r.clock(5);r.stop();
  assert.deepEqual(r.snap()[3].phrase,before[3].phrase);
}

// 6. While a take is armed or recording, the hold finishes it like a REC tap; it never discards it.
{
  const r=rig();r.gesture(1);r.start();r.clock(1);r.key(72,100);r.clock(10);r.key(72,0);
  r.gesture(6);
  const kept=r.snap()[3].phrase;
  assert(has(kept,0,72),"the pass is kept");
  r.clock(200);assert.deepEqual(r.snap()[3].phrase,kept,"and nothing was queued");
  r.stop();
}

// 7. A pad edit between the request and the bar line wins; the undo is skipped, not forced.
{
  const r=rig();pass(r);r.clock(10);r.gesture(6);
  r.slots.receiveCR([173,104,60]);r.slots.receiveCR([171,60,5]);   // Buddy Grid: toggle a note on step 5
  const edited=r.snap()[3].phrase;
  r.clock(96);
  assert.deepEqual(r.snap()[3].phrase,edited);
  assert.deepEqual(r.bands().at(-1),[1,"Undo skipped - Engine 4 changed"]);
}

// 8. Arming a new pass cancels a queued undo, so it can never land on the pass that follows.
{
  const r=rig();pass(r);
  r.clock(10);r.gesture(6);                      // queued for the bar line 87 ticks away
  r.gesture(1);r.key(74,100);r.clock(20);r.key(74,0);r.gesture(1);   // a short new pass, finished before it
  const second=r.snap()[3].phrase;assert(has(second,Math.round((r.tick-20)%768/6),74));
  r.clock(96);
  assert.deepEqual(r.snap()[3].phrase,second,"the new pass survives the bar line");
  assert(!r.bands().some(([,text])=>text.startsWith("Undid")));
}

// 9. A different project drops the queued undo and hands the band back.
{
  const r=rig();pass(r);r.clock(10);r.gesture(6);
  r.sent.length=0;r.slots.stop();
  assert.deepEqual(r.bands(),[[0,""]]);
}

// 10. Drum lanes and the primary WTS don't take the gesture.
{
  const r=rig(),before=r.snap();
  r.slots.receiveCR([175,119,10]);r.sent.length=0;r.gesture(6);   // engine 3: drums
  assert.deepEqual(r.snap(),before);assert.deepEqual(r.sent,[]);
  r.slots.receiveCR([175,119,9]);assert.equal(r.gesture(6),false,"primary WTS goes to web/jacquard-live.js");
}
console.log("Undo gesture: bar-line landing, uncut gates, drums and other lanes intact, one undo, stale and cancelled requests");
