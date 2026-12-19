import assert from "node:assert/strict";
import {JacquardTake} from "../../web/jacquard-take.js";
const sent=[];const t=new JacquardTake(()=>{},m=>sent.push(m));
t.arm();assert.equal(t.state,"armed");t.clock(250);t.clock(248);
t.key(60,91);for(let i=0;i<110;i++)t.clock(248);
assert.equal(t.frame().bar,1);assert.equal(t.frame().carry,60);assert.equal(t.frame().carryTicks,14);
t.key(60,0);t.control(22,80);t.key(67,82);for(let i=0;i<8;i++)t.clock(248);t.key(67,0);
t.finish();assert.equal(t.phrase.bars,2);assert.equal(t.phrase.notes[0].gate,110);
assert.equal(t.phrase.notes[18].pitch,67);assert.equal(t.phrase.automation[108][22],80);
t.clock(252);t.clock(250);for(let i=0;i<192;i++)t.clock(248);
assert(sent.some(m=>m.join()==="190,22,80"));
t.clock(252);t.arm(true);t.clock(250);for(let i=0;i<16;i++)t.clock(248);
assert.equal(t.state,"input");t.key(65,87);assert.equal(t.position,0);
assert.equal(t.state,"record");assert(t.pitches(0).some(n=>n.pitch===65));t.finish();
t.clock(252);t.mode="replace";t.arm();t.clock(250);for(let i=0;i<7;i++)t.clock(248);t.key(69,100);for(let i=0;i<6;i++)t.clock(248);t.finish();
assert.equal(t.phrase.notes[0],undefined);assert.equal(t.phrase.notes[18].pitch,67);
console.log("Live gates, bar extension, automation, transport, overdub and range replace passed.");

const a=new JacquardTake();a.phrase.notes[0]={pitch:60,velocity:100,gate:12};a.arm();a.clock(250);
for(let i=0;i<310;i++){a.clock(248);a.control(22,i%128);}
a.finish();assert.equal(a.phrase.bars,1);assert.equal(a.phrase.notes[0].pitch,60);
assert(Object.keys(a.phrase.automation).every(t=>Number(t)<96 && Number(t)%6===0));

const synth=new JacquardTake();synth.arm();synth.clock(250);synth.clock(248);synth.key(60,100);
for(let tick=1;tick<8*96;tick++){
  synth.clock(248);if(tick===60)synth.key(60,0);
}
synth.finish();assert.equal(synth.phrase.bars,8);

const chord=new JacquardTake();chord.clock(250);chord.arm();chord.start();chord.clock(248);
for(const key of [60,64,67])chord.key(key,96);
for(let i=0;i<6;i++)chord.clock(248);chord.key(64,0);
for(let i=0;i<12;i++)chord.clock(248);chord.finish();
assert.deepEqual(chord.pitches(0).map(n=>n.gate),[18,6,18]);
// A late overdub that snaps to the next onset leaves its existing chord audible.
const events=[],overdub=new JacquardTake(()=>{},m=>events.push(m));
overdub.store(1,[{pitch:60,gate:9,velocity:80}]);overdub.phrase.automation[6]={22:72};
overdub.arm();overdub.clock(250);for(let i=0;i<5;i++)overdub.clock(248);
overdub.key(64,104);overdub.clock(248);overdub.clock(248);
assert.deepEqual(events,[[190,22,72],[158,60,80]]);
assert.deepEqual(overdub.pitches(1).map(n=>n.pitch),[60,64]);
// Redrawing a later bar must discard its old carry after an earlier gate is shortened.
overdub.store(15,[{pitch:55,gate:12,velocity:75}]);
assert.deepEqual(overdub.frame(1).segments,[[55,0,6,0]]);
overdub.store(15,[]);assert.deepEqual(overdub.frame(1).segments,[]);
assert.equal(chord.frame().segments.length,3);chord.toggle(0,64);assert.deepEqual(chord.pitches(0).map(n=>n.pitch),[60,67]);

function punchAtLastStep(mode){
  const take=new JacquardTake();
  take.owned=true;
  for(const step of [0,1,8,15]){
    take.store(step,[{pitch:60,velocity:80,gate:5},{pitch:64,velocity:88,gate:10}]);
  }
  take.clock(250);
  for(let i=0;i<=90;i++)take.clock(248);
  take.mode=mode;
  take.arm();
  take.start();
  return take;
}
// The first new hit is step 2, after crossing step 16 and the downbeat.
for(const mode of ["replace","overdub"]){
  const take=punchAtLastStep(mode);
  for(let i=0;i<12;i++)take.clock(248);
  take.key(72,96);take.finish();
  for(const step of [15,0])assert.equal(take.pitches(step).length,mode==="replace"?0:2);
  assert.deepEqual(take.pitches(1).map(n=>n.pitch),mode==="replace"?[72]:[60,64,72]);
  assert.deepEqual(take.pitches(8).map(n=>n.pitch),[60,64]);
  assert.equal(take.phrase.bars,1);
}
// Waiting multiple laps only clears notes if a new note commits the Replace pass.
for(const playNote of [false,true]){
  const take=punchAtLastStep("replace");
  const original=structuredClone(take.phrase);
  for(let i=0;i<204;i++)take.clock(248);
  take.control(22,47);
  if(playNote)take.key(72,96);
  take.finish();
  assert.deepEqual(take.phrase.automation,{6:{22:47}});
  assert.deepEqual(take.phrase.notes,playNote?{1:{pitch:72,velocity:96,gate:1}}:original.notes);
  assert.deepEqual(take.phrase.chords,playNote?{}:original.chords);
  assert.equal(take.phrase.bars,1);
}
// Growing a note take into a new bar does not erase Scan on the old downbeat.
const growing=punchAtLastStep("replace");
growing.phrase.automation[0]={22:78,74:42};
growing.key(72,96);growing.control(22,55);
for(let i=0;i<12;i++)growing.clock(248);
growing.control(22,69);growing.finish();
assert.equal(growing.phrase.bars,2);
assert.deepEqual(growing.phrase.automation,{0:{22:78,74:42},90:{22:55},102:{22:69}});

// MIDI Start precedes clock tick zero. A key in that gap belongs on the
// downbeat along with an existing chord voice, including on a second take.
const downbeatEvents=[];
const early=new JacquardTake(()=>{},message=>downbeatEvents.push(message));
early.store(0,[{pitch:60,velocity:85,gate:7}]);
for(const pitch of [62,64]){
  downbeatEvents.length=0;
  early.arm();early.clock(250);early.key(pitch,101);
  early.clock(248);
  assert.equal(early.position,0);
  assert(downbeatEvents.some(m=>m.join()==="158,60,85"));
  assert(!downbeatEvents.some(m=>m[0]===158 && m[1]===pitch));
  for(let i=1;i<96;i++)early.clock(248);
  early.key(pitch,0);early.finish();early.clock(252);
  assert.equal(early.pitches(0).find(n=>n.pitch===pitch).gate,95);
  assert.equal(early.phrase.bars,1);
}

// A short second C cuts the sounding C; the E in the original chord keeps
// ringing. The stored gates remain available when the later C is removed.
const attacks=[];
const repeated=new JacquardTake(()=>{},m=>attacks.push([repeated.tick,...m]));
repeated.phrase.bars=3;repeated.owned=true;
repeated.store(14,[{pitch:60,velocity:90,gate:120},{pitch:64,velocity:85,gate:120}]);
repeated.store(17,[{pitch:60,velocity:100,gate:3}]);
assert.deepEqual(repeated.frame(1).segments,[[60,0,6,0],[64,0,96,0],[60,6,3,1]]);
assert.deepEqual(repeated.frame(2).segments,[[64,0,12,0]]);
repeated.clock(250);
for(let tick=0;tick<=105;tick++)repeated.clock(248);
assert.deepEqual(attacks.filter(e=>e[2]===60),[
  [84,158,60,90],[102,142,60,0],[102,158,60,100],[105,142,60,0]
]);
// A downbeat retrigger has just its attack, without a zero-length carry.
repeated.store(16,[{pitch:60,velocity:100,gate:20}]);
assert.deepEqual(repeated.frame(1).segments,[[64,0,96,0],[60,0,6,1],[60,6,3,1]]);
repeated.store(16,[]);repeated.store(17,[]);
assert.deepEqual(repeated.frame(2).segments,[[60,0,12,0],[64,0,12,0]]);
assert.equal(repeated.pitches(14)[0].gate,120);

// Only voices still sounding at the wrap enter the next lap's roll.
const wrapMidi=[];
const looping=new JacquardTake(()=>{},m=>wrapMidi.push([looping.tick,...m]));
looping.owned=true;looping.phrase.bars=2;
looping.store(31,[[60,20],[64,120],[65,6],[67,20]].map(([pitch,gate])=>({pitch,gate,velocity:90})));
looping.store(0,[{pitch:67,gate:4,velocity:95}]);
looping.store(1,[{pitch:60,gate:3,velocity:95}]);
const initialAttacks=[[67,0,4,1],[60,6,3,1]];
looping.clock(250);
for(let tick=0;tick<192;tick++)looping.clock(248);
assert.deepEqual(looping.frame(0).segments,initialAttacks);
looping.clock(248);
assert.deepEqual(looping.frame(0).segments,[[60,0,6,0],[64,0,96,0],...initialAttacks]);
assert.deepEqual(looping.frame(1).segments.filter(s=>!s[3]),[[64,0,18,0]]);
for(let tick=193;tick<=306;tick++)looping.clock(248);
assert.deepEqual(wrapMidi.filter(([tick,,pitch])=>tick>=192 && pitch===64),[[306,142,64,0]]);
assert.deepEqual(wrapMidi.filter(([tick,,pitch])=>tick>=192 && pitch===60),[
  [198,142,60,0],[198,158,60,95],[201,142,60,0]
]);
looping.clock(252);
assert.deepEqual(looping.frame(0).segments,initialAttacks);
looping.clock(251);looping.clock(248);
assert.deepEqual(looping.frame(0).segments,initialAttacks);
looping.clock(252);looping.clock(250);looping.clock(248);
assert.deepEqual(looping.frame(0).segments,initialAttacks);
