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
