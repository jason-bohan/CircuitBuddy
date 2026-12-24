// Undo the last take on the primary WTS (track 2) from the FM-1: hold REC (gesture 6) through
// web/jacquard-live.js. The undo waits for the bar line (or Stop), puts the phrase back in the bridge
// draft, and writes the restored bar 1 back to the Rhythm's native track 7, where the pass had put it.
import assert from "node:assert/strict";
import {mock} from "node:test";
import {spawnSync} from "node:child_process";
import {fileURLToPath} from "node:url";

if(typeof mock.module!=="function"){
  const r=spawnSync(process.execPath,["--experimental-test-module-mocks","--no-warnings",fileURLToPath(import.meta.url)],{stdio:"inherit"});
  process.exit(r.status??1);
}

const commits=[];
const native={0:{pitch:50,velocity:90,gate:6}};   // what the Rhythm's track 7 holds before any bridge take
mock.module("../../web/jacquard-record.js",{exports:{jacquardPort:()=>({
  nativeNotes:async()=>({state:{gen:4,pattern:0,safe:1,running:false,pulse:0},notes:structuredClone(native)}),
  commit:async(notes,expected,chords)=>{commits.push({notes:structuredClone(notes),gen:expected.gen,chords:structuredClone(chords)});}})}});
const drafts=new Map();
globalThis.localStorage={getItem:k=>drafts.get(k)??null,setItem:(k,v)=>drafts.set(k,v),removeItem:k=>drafts.delete(k)};
if(!navigator.locks)Object.defineProperty(navigator,"locks",{value:{request:(_,f)=>f()}});
const {liveJacquard}=await import("../../web/jacquard-live.js");

const key="CircuitBuddy.Jacquard.1.2";
const settle=()=>new Promise(resolve=>setTimeout(resolve,0));
const band=m=>m[0]===240 && m[4]===108?[m[5],String.fromCharCode(...m.slice(6,-1))]:null;
async function rig(draft){
  drafts.clear();commits.length=0;
  if(draft)drafts.set(key,JSON.stringify(draft));
  const sent=[],reports=[],project={pack:1,project:2},pair={input:{},output:{send(){}}};let tick=-1;
  const live=liveJacquard({fm:{send:m=>sent.push({m,at:tick})},report:t=>reports.push(t),binding:()=>project,
    ports:()=>pair,lengthMode:()=>"grow"});
  live.receiveCR([175,119,9]);await settle();await settle();   // focus WTS (track 2)
  const r={live,sent,reports,
    get tick(){return tick;},
    start(){tick=-1;live.receiveCR([250]);},
    async stop(){live.receiveCR([252]);await settle();await settle();},
    clock(n=1){while(n-->0){tick++;live.receiveCR([248]);}},
    async gesture(v){live.receiveFM([175,117,v]);await settle();await settle();},
    key:(p,v)=>live.receiveFM([v?158:142,p,v]),
    draft:()=>drafts.has(key)?JSON.parse(drafts.get(key)):null,
    bands:()=>sent.map(({m})=>band(m)).filter(Boolean)};
  return r;
}
// One Overdub pass over a playing loop: a held note across bar 1's line, and a Scan move. REC finishes it.
async function pass(r){
  await r.gesture(1);r.start();r.clock(1);
  r.key(62,100);r.live.receiveFM([190,22,90]);r.clock(84);   // note on at tick 0 ... held
  r.clock(11);r.key(64,110);r.clock(30);r.key(64,0);r.key(62,0);   // 64 at tick 95, rounds to bar 2's step 0
  r.clock(96*2-126);
  await r.gesture(1);
}
const bar1=p=>Array.from({length:16},(_,s)=>p.notes[s]?{...p.notes[s],gate:Math.min(p.notes[s].gate,96)}:null);

// 1. First take (no draft before): the undo waits for the bar line, then removes the draft the pass created
//    and writes the original native bar 1 back to track 7.
{
  const r=await rig();
  await pass(r);
  const recorded=r.draft();assert(recorded,"the pass made a draft");
  assert.equal(commits.length,1,"finishing the pass wrote bar 1");
  r.clock(20);r.sent.length=0;await r.gesture(6);
  assert.deepEqual(r.bands(),[[0,"Undo at next bar - WTS"]]);
  r.clock(95-r.tick%96);await settle();
  assert.deepEqual(r.draft(),recorded,"nothing changes before the bar line");assert.equal(commits.length,1);
  r.clock(1);await settle();await settle();
  assert.equal(r.tick%96,0);
  assert.equal(r.draft(),null,"the first take's draft is gone");
  assert.equal(commits.length,2);
  assert.deepEqual(commits[1].notes,[{pitch:50,velocity:90,gate:6},...Array(15).fill(null)],"track 7 gets its original bar 1");
  assert.equal(commits[1].gen,4);
  assert.deepEqual(r.bands().at(-1),[1,"Undid last take - WTS"]);
  assert(r.reports.includes("Undid last take - WTS. Bar 1 is back on track 7."));
  await r.stop();
  // 2. A second hold: nothing to undo, no write, no change.
  r.sent.length=0;await r.gesture(6);
  assert.deepEqual(r.bands(),[[1,"Nothing to undo - WTS"]]);
  assert.equal(commits.length,2);assert.equal(r.draft(),null);
  r.live.stop();
}

// 3. Over an existing draft: every field comes back (notes, chord, gates, length, automation), stopped at once.
{
  const before={version:1,bars:3,notes:{0:{pitch:55,velocity:80,gate:30},20:{pitch:57,velocity:70,gate:200}},
    chords:{0:[{pitch:59,velocity:60,gate:12}]},automation:{0:{22:10},150:{22:64}}};
  const r=await rig(before);
  await pass(r);await r.stop();
  assert.notDeepEqual(r.draft(),before);
  await r.gesture(6);await settle();
  assert.deepEqual(r.draft(),before,"draft restored exactly");
  assert.deepEqual(commits.at(-1).notes,bar1(before),"track 7 bar 1 restored");
  assert.deepEqual(commits.at(-1).chords,before.chords);
  // The restored phrase plays: its chord and Scan at the next downbeat.
  r.sent.length=0;r.start();r.clock(1);
  const out=r.sent.map(({m})=>m.join());
  assert(out.includes("190,22,10") && out.includes("158,55,80") && out.includes("158,59,60"));
  await r.stop();r.live.stop();
}

// 4. A gate sounding across the bar line ends on its own; the undo cuts nothing.
{
  const before={version:1,bars:2,notes:{0:{pitch:55,velocity:80,gate:6}},chords:{},automation:{}};
  const r=await rig(before);
  await pass(r);   // the recorded phrase: 62 held from tick 0 for 125 ticks, past bar 1's line
  r.clock(96*2-r.tick%192-1);   // the lap's last tick; next tick is the downbeat that plays 62 again
  r.clock(80);await r.gesture(6);   // tick 80 of the lap: 62 (gate 125) sounds until tick 125
  r.sent.length=0;r.clock(16);       // the bar line at 96: undo lands
  const off=()=>r.sent.filter(({m})=>m[0]===142 && m[1]===62);
  assert.deepEqual(off(),[],"62 is not cut at the bar line");
  r.clock(40);
  assert.equal(off().length,1,"62 ends on its own gate");
  assert.equal(off()[0].at%192,125);
  await r.stop();r.live.stop();
}

// 5. Holding REC while recording finishes the pass like a tap; nothing is discarded.
{
  const r=await rig();
  await r.gesture(1);r.start();r.clock(1);r.key(67,100);r.clock(10);r.key(67,0);
  await r.gesture(6);
  assert.equal(commits.length,1,"the pass was finished and written");
  assert(r.draft().notes[0]?.pitch===67 || r.draft().chords[0]?.some(n=>n.pitch===67));
  r.clock(200);await settle();assert.equal(commits.length,1,"and no undo was queued");
  await r.stop();r.live.stop();
}

// 6. Losing the project or closing the bridge drops a waiting undo and clears the band.
{
  const r=await rig();
  await pass(r);r.clock(10);await r.gesture(6);
  const draft=r.draft();r.sent.length=0;
  r.live.invalidate();
  assert.deepEqual(r.bands(),[[0,""]]);
  r.clock(200);await settle();
  assert.deepEqual(r.bands(),[[0,""]],"nothing lands later");
  assert.deepEqual(r.draft(),draft,"the draft keeps the pass");
  r.live.stop();
}
console.log("WTS undo: bar line, draft and track 7 restored, uncut gates, finish while recording, dropped on detach");
