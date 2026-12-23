import {test} from "node:test";
import assert from "node:assert/strict";
import {repeatWindowEdits} from "../../web/rhythm-live-drum-record.js";

const visit=(column,at,delta)=>({column,at,end:at+delta*6,
  micro:Array.from({length:6},(_,slot)=>at+slot*delta)});
const old={on:true,velocity:55,repeats:1,microSteps:63,gate:2};

test("a held interval replaces its micro steps including silent positions",()=>{
  const visits=[visit(3,0,.1),visit(4,.6,.1),visit(9,1.2,.2)];
  const edits=repeatWindowEdits(visits,[{at:.24,velocity:96},{at:1.43,velocity:96},{at:1.8,velocity:96}],
    .21,1.63,()=>old);
  assert.deepEqual([...edits],[
    [3,{...old,velocity:96,microSteps:0b000111}],
    [4,{on:false,velocity:55,repeats:1,gate:2}],
    [9,{...old,velocity:96,microSteps:0b111010}],
  ]);
});

test("repeated visits replace the preceding pass, and an empty window writes nothing",()=>{
  const visits=[visit(5,0,.1),visit(5,.6,.1)];
  assert.deepEqual([...repeatWindowEdits(visits,[{at:.1,velocity:61},{at:.8,velocity:71}],0,1.2,()=>old)],
    [[5,{...old,velocity:71,microSteps:4}]]);
  assert.equal(repeatWindowEdits(visits,[],.7,.7,()=>old).size,0);
});

test("fast repeats are queued before the first timer wake and rearmed on rate changes",async()=>{
  const {RhythmNoteRepeat}=await import("../../web/rhythm-note-repeat.js");
  let now=0;
  const events=[],cancelled=[];
  const repeat=new RhythmNoteRepeat({now:()=>now,bpm:()=>120});
  try {
    repeat.holdRate("straight",7); // 1/32 every 62.5 ms
    repeat.start("pad",at=>{events.push(at);return ()=>cancelled.push(at);},now);
    assert.deepEqual(events,[],"let the caller attach its recording take first");
    await Promise.resolve();
    now=.07; // First timer wake arrives after the first attack.
    repeat.tick();
    assert.deepEqual(events,[.0625,.125]);
    repeat.holdRate("triplet",3);
    await Promise.resolve();
    assert.deepEqual(cancelled,[.125]);
    assert.equal(events.length,4);
    assert.ok(Math.abs(events[2]-(now+1/24))<1e-9);
    repeat.release("pad");
    assert.deepEqual(cancelled,events.slice(1));
  } finally {
    repeat.reset();
  }
});

test("repeat lookahead survives a bounded timer stall and cancels only future attacks", async()=>{
  const {RhythmNoteRepeat}=await import("../../web/rhythm-note-repeat.js");
  let now=10;
  const events=[],cancelled=[];
  const repeat=new RhythmNoteRepeat({now:()=>now,bpm:()=>120});
  try {
    repeat.holdRate("rate",6); // straight 1/16 at 120 BPM = 125 ms
    repeat.start("pad",at=>{events.push(at);return ()=>cancelled.push(at);},now);
    now=10.045;repeat.tick();
    assert.deepEqual(events,[10.125],"prepare the next attack before a normal bounded stalled wake");
    now=10.145;repeat.tick(); // 100 ms timer stall; first repeat is already scheduled
    now=10.18;repeat.tick();
    assert.deepEqual(events,[10.125,10.25]);
    repeat.release("pad");
    assert.deepEqual(cancelled,[10.25],"release cancels future attacks but not sounding ones");
    repeat.start("new",at=>{events.push(at);return ()=>cancelled.push(at);},now);
    now=10.72;repeat.tick(); // genuine extended stall: no past-due burst
    assert.ok(events.slice(2).every(at=>at>=now));
    assert.ok(events.length<=3);
  } finally {
    repeat.reset();
  }
});
