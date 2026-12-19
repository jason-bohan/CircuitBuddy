import assert from "node:assert/strict";
import {JacquardTake,blankPhrase} from "../../web/jacquard-take.js";
const note=(pitch,gate=5)=>({pitch,velocity:98,gate});
const phrase=(bars,notes,chords={},automation={})=>({...blankPhrase(),bars,notes,chords,automation});
function setup(lengthMode="fixed"){
  const drumMidi=[],bassMidi=[];
  const drums=new JacquardTake(()=>{},m=>drumMidi.push(m));
  drums.phrase=phrase(2,{0:note(48),16:note(49)});drums.owned=true;
  const bass=new JacquardTake(()=>{},m=>bassMidi.push(m),()=>lengthMode);
  bass.phrase=phrase(8,{0:note(60,11),112:note(62,13)},{0:[note(64,19)]},{0:{22:41},660:{22:52}});
  bass.owned=true;
  const other=new JacquardTake();
  other.phrase=phrase(3,{0:note(75,17)});other.owned=true;
  const clock=(event,n=1)=>{while(n-->0)for(const lane of [drums,bass,other])lane.clock(event);};
  return {drums,bass,other,clock,drumMidi,bassMidi};
}
function pass({bass,clock},mode="overdub",grow=false){
  bass.mode=mode;bass.arm();
  clock(250);clock(248);
  bass.key(67,100);bass.control(22,85);
  clock(248,9);bass.key(67,0);
  if(grow){clock(248,760);bass.key(70,90);clock(248,3);bass.key(70,0);}
  assert.equal(bass.undoLastTake(),false,"no undo while recording");
  clock(252);assert.equal(bass.finish(),true);
}

for(const mode of ["overdub","replace"]){
  const rig=setup(mode==="replace"?"grow":"fixed");
  const {drums,bass,other,clock,drumMidi,bassMidi}=rig;
  const initial=structuredClone([drums.phrase,bass.phrase,other.phrase]);
  pass(rig,mode,mode==="replace");
  assert.notDeepEqual(bass.phrase,initial[1]);
  if(mode==="replace")assert.equal(bass.phrase.bars,9);
  else assert.equal(bass.phrase.bars,8);
  assert.deepEqual(drumMidi.filter(m=>m[2]).map(m=>m[1]),mode==="replace"?[48,49,48,49,48,49,48,49,48]:[48]);
  assert.equal(bass.undoLastTake(),true);
  assert.deepEqual([drums.phrase,bass.phrase,other.phrase],initial);
  assert.equal(bass.undoLastTake(),false,"only one pass can be undone");
  bassMidi.length=0;
  clock(250);clock(248);assert.equal(drumMidi.at(-1)[1],48);
  assert.deepEqual(bassMidi,[[190,22,41],[158,60,98],[158,64,98]],"the next downbeat plays the restored chord and CC");
  clock(252);
}

const empty=setup();
pass(empty);
empty.bass.arm();empty.clock(250);empty.clock(248,10);empty.clock(252);empty.bass.finish();
assert.equal(empty.bass.undoLastTake(),true,"a no-op pass doesn't consume the most recent useful undo");

const playing=setup();
pass(playing);
playing.clock(250);assert.equal(playing.bass.undoLastTake(),false);
playing.clock(252);assert.equal(playing.bass.undoLastTake(),true);

const newProject=setup();
pass(newProject);
const loaded=structuredClone(newProject.bass.phrase);
newProject.bass.phrase=loaded;
assert.equal(newProject.bass.undoLastTake(),false,"even an identical reloaded phrase has a different identity");
assert.equal(newProject.bass.phrase,loaded);

const edited=setup();
pass(edited);
edited.bass.toggle(7,72);
assert.equal(edited.bass.undoLastTake(),false,"undo must not erase later pad edits");
assert.equal(edited.bass.phrase.notes[7].pitch,72);

console.log("Take undo: fixed Overdub, growing Replace, lane isolation and stale checkpoints");
