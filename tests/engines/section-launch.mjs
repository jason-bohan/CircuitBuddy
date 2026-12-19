import assert from "node:assert/strict";
import {SectionLauncher} from "../../web/section-launch.js";
import {JacquardTake,blankPhrase} from "../../web/jacquard-take.js";

// Live launch (Next playable slice 3): the shared MIDI clock, one owner,
// real JacquardTake players of different lengths.
const note=(pitch,gate=5)=>({pitch,velocity:100,gate});
const phrase=(bars,notes)=>({...blankPhrase(),bars,notes});
const bar=96;

function rig({fmFill=true}={}){
  const midi=[];let now=-1;
  const take=name=>{const t=new JacquardTake(()=>{},m=>midi.push([now,name,m[0]===158?"on":m[0]===142?"off":m[0],m[1]]));t.owned=true;return t;};
  const drums=take("Rhythm"),synth=take("FM-1");
  // Verse: a two-bar drum loop and an eight-bar synth take with a long held note.
  drums.phrase=phrase(2,{0:note(48),16:note(49)});
  synth.phrase=phrase(8,{0:note(60,700),64:note(62)});
  const events=[];
  const launch=new SectionLauncher({sections:["Verse","Fill","Break"],initial:"Verse",tracks:{Rhythm:drums,"FM-1":synth},onEvent:e=>events.push(e)});
  launch.store("Fill","Rhythm",phrase(1,{0:note(50),8:note(51)}));
  if(fmFill)launch.store("Fill","FM-1",phrase(2,{0:note(72)}));
  launch.store("Break","Rhythm",phrase(1,{4:note(52)}));
  launch.store("Break","FM-1",phrase(1,{0:note(74)}));
  // The bridge calls the launcher before the players, for each realtime byte.
  const clock=(code,n=1,source="Rhythm")=>{while(n-->0){
    if(code===248 && source==="Rhythm")now++;
    if(code===250 && source==="Rhythm")now=-1;
    launch.clock(code,source);
    if(source==="Rhythm")for(const t of [drums,synth])t.clock(code);
  }};
  // Advance until `tick` is the last pulse played.
  const to=tick=>clock(248,tick-now);
  const ons=(from,until=Infinity)=>midi.filter(m=>m[2]==="on" && m[0]>=from && m[0]<until).map(m=>m.slice(0,2).concat(m[3]));
  return {drums,synth,launch,events,midi,clock,to,ons};
}

{ // Clock boundary: cue late in a bar, launch on the very next bar line.
  const r=rig();
  assert.equal(r.launch.cue("Fill"),null,"no cue on a stopped transport");
  r.clock(250);
  assert.equal(r.launch.cue("Fill").at,0,"cue before the first pulse takes the downbeat");
  r.launch.cancel();r.to(0);
  assert.equal(r.launch.cue("Fill").at,bar,"cue on the downbeat waits a whole bar");
  r.launch.cancel();r.to(95);
  const cue=r.launch.cue("Fill");
  assert.equal(cue.at,96,"cue on the last pulse of a bar still makes the next bar");
  assert.equal(r.launch.status(),"Live: Verse / Next: Fill");
  assert.equal(r.launch.cue("Fill").id,cue.id,"a repeated pad press keeps the same cue");
  r.midi.length=0;r.to(96);
  assert.deepEqual(r.events.at(-1),{kind:"launch",id:cue.id,section:"Fill",from:"Verse",at:96});
  // The held Verse note is released before the Fill onsets, on the same pulse.
  assert.deepEqual(r.midi.map(m=>m.slice(0,4)),[[96,"FM-1","off",60],[96,"Rhythm","on",50],[96,"FM-1","on",72]]);
  assert.equal(r.launch.live,"Fill");
  assert.equal(r.launch.status(),"Live: Fill");
  assert.equal(r.launch.pending,null);
  r.to(96+bar*2-1);
  // Each track keeps its own loop: one-bar drums twice, two-bar synth once; no second launch.
  assert.deepEqual(r.ons(96),[[96,"Rhythm",50],[96,"FM-1",72],[144,"Rhythm",51],[192,"Rhythm",50],[240,"Rhythm",51]]);
  assert.equal(r.events.filter(e=>e.kind==="launch").length,1);
}

{ // Two tracks with different lengths launch together, mid-loop for both.
  const r=rig();r.clock(250);r.to(300);   // drums in their second lap, synth in bar 4 of 8
  assert.deepEqual([r.drums.position,r.synth.position],[300-192,300]);
  r.midi.length=0;
  const cue=r.launch.cue("Break");assert.equal(cue.at,384);
  r.to(383);assert.equal(r.launch.live,"Verse");
  assert.equal(r.events.filter(e=>e.kind==="launch").length,0,"the drums' own loop wrap at 384-192 launched nothing");
  r.to(384);
  assert.deepEqual([r.drums.position,r.synth.position],[0,0]);
  r.to(384+bar*3-1);
  assert.deepEqual(r.ons(384),[[384,"FM-1",74],[408,"Rhythm",52],[480,"FM-1",74],[504,"Rhythm",52],[576,"FM-1",74],[600,"Rhythm",52]]);
  // Going back to Verse resumes its full eight-bar take from bar one.
  r.launch.cue("Verse");r.to(672);
  assert.equal(r.launch.live,"Verse");
  assert.deepEqual(r.ons(672,673),[[672,"Rhythm",48],[672,"FM-1",60]]);
}

{ // Replace and cancel.
  const r=rig();r.clock(250);r.to(10);
  const fill=r.launch.cue("Fill"),brk=r.launch.cue("Break");
  assert.notEqual(fill.id,brk.id);assert.equal(brk.at,96);
  assert.equal(r.launch.pending.section,"Break","a re-cue replaces the pending section");
  r.to(96);
  assert.equal(r.events.filter(e=>e.kind==="launch").length,1);
  assert.equal(r.events.at(-1).section,"Break");
  const verse=r.drums.phrase;
  r.launch.cue("Fill");assert.equal(r.launch.cancel(),true);
  assert.equal(r.launch.cancel(),false,"nothing left to cancel");
  r.to(96+bar*2);
  assert.equal(r.launch.live,"Break");assert.equal(r.drums.phrase,verse);
  assert.deepEqual(r.events.map(e=>e.kind),["cued","cued","launch","cued","cancelled"]);
  assert.equal(r.launch.cue("Break"),null,"the live section can't be cued");
}

{ // An unready track holds the whole section back: never half a section.
  const r=rig({fmFill:false});r.clock(250);r.to(40);
  const before=[r.drums.phrase,r.synth.phrase];
  r.launch.cue("Fill");
  assert.equal(r.launch.status(),"Live: Verse / Next: Fill (waiting: FM-1)");
  r.midi.length=0;r.to(96);
  assert.deepEqual(r.events.at(-1),{kind:"skipped",id:1,section:"Fill",at:96,reason:"not-ready",waiting:["FM-1"],blocked:{"FM-1":"no-pattern"}});
  assert.deepEqual([r.drums.phrase,r.synth.phrase],before);
  assert.equal(r.launch.live,"Verse");
  assert.deepEqual(r.ons(96,97),[[96,"Rhythm",49]],"the drums kept playing their Verse bar two, not a Fill onset");
  // A take being recorded and a disconnected player are not ready either.
  r.launch.store("Fill","FM-1",phrase(2,{0:note(72)}));
  r.synth.arm();r.launch.cue("Fill");r.to(192);
  assert.deepEqual(r.events.at(-1).blocked,{"FM-1":"recording"});
  r.synth.finish();r.launch.connect("Rhythm",false);r.launch.cue("Fill");r.to(288);
  assert.deepEqual(r.events.at(-1).blocked,{Rhythm:"disconnected"});
  r.launch.connect("Rhythm");r.launch.cue("Fill");r.to(384);
  assert.equal(r.events.at(-1).kind,"launch");assert.equal(r.launch.live,"Fill");
}

{ // A reconnected player must not launch a cue it confirmed before disconnecting.
  const r=rig();r.clock(250);r.to(40);
  const fill=r.launch.cue("Fill");
  assert.deepEqual(fill.waiting,[]);
  r.launch.connect("FM-1",false);
  assert.deepEqual(r.launch.pending.blocked,{"FM-1":"disconnected"});
  r.to(95);r.launch.connect("FM-1");
  assert.deepEqual(r.launch.pending.waiting,["FM-1"]);
  assert.deepEqual(r.launch.pending.blocked,{"FM-1":"withdrawn"});
  assert.match(r.launch.status(),/FM-1.*new cue/);
  assert.equal(r.launch.cue("Fill").id,fill.id);
  r.midi.length=0;r.to(96);
  assert.deepEqual(r.events.at(-1),{kind:"skipped",id:fill.id,section:"Fill",at:96,
    reason:"not-ready",waiting:["FM-1"],blocked:{"FM-1":"withdrawn"}});
  assert.deepEqual(r.midi,[[96,"Rhythm","on",49]],"Verse continues with its synth gate held");
  assert.equal(r.launch.status(),"Live: Verse");
  const retry=r.launch.cue("Fill");
  assert.notEqual(retry.id,fill.id);assert.equal(retry.at,192);
  assert.deepEqual(retry.waiting,[]);
  r.to(191);r.midi.length=0;r.to(192);
  assert.deepEqual(r.events.at(-1),{kind:"launch",id:retry.id,section:"Fill",from:"Verse",at:192});
  assert.deepEqual(r.midi,[[192,"FM-1","off",60],[192,"Rhythm","on",50],[192,"FM-1","on",72]]);
}

{ // Joining for the first time on this cue can still make the boundary.
  const r=rig();r.clock(250);r.to(80);r.launch.connect("FM-1",false);
  const fill=r.launch.cue("Fill");assert.deepEqual(fill.waiting,["FM-1"]);
  r.launch.connect("FM-1");assert.deepEqual(r.launch.pending.waiting,[]);
  r.to(96);assert.equal(r.launch.live,"Fill");
}

{ // MIDI Stop and Start in the middle of a cue.
  const r=rig();r.clock(250);r.to(150);
  const cue=r.launch.cue("Fill");assert.equal(cue.at,192);
  r.to(170);r.clock(252);
  assert.deepEqual(r.events.at(-1),{kind:"cancelled",id:cue.id,reason:"stop"});
  assert.equal(r.launch.pending,null);
  assert.equal(r.midi.filter(m=>m[2]==="on").length,r.midi.filter(m=>m[2]==="off").length,"Stop released every gate");
  assert.equal(r.launch.cue("Fill"),null,"no cue while stopped");
  r.clock(250);r.midi.length=0;r.to(bar*3);
  assert.equal(r.launch.live,"Verse","Start after Stop plays the live section from bar one");
  assert.deepEqual(r.ons(0,1),[[0,"Rhythm",48],[0,"FM-1",60]]);
  assert.equal(r.events.filter(e=>e.kind==="launch").length,0);
  // Start while running (a restart) also drops the pending cue.
  const again=r.launch.cue("Fill");r.clock(250);
  assert.deepEqual(r.events.at(-1),{kind:"cancelled",id:again.id,reason:"start"});
  r.to(bar*2);assert.equal(r.launch.live,"Verse");
  // Continue keeps the bar count: a cue after it lands on the continued grid.
  r.to(bar*2+20);r.clock(252);r.clock(251);
  const resumed=r.launch.cue("Fill");assert.equal(resumed.at,bar*3);
  // Players and launcher continue from the same pulse.
  r.to(bar*3);assert.equal(r.launch.live,"Fill");assert.equal(r.events.at(-1).at,bar*3);
}

{ // Exactly one owner decides the boundary.
  const r=rig();r.clock(250);r.to(50);
  r.clock(248,30,"FM-1");                 // an echoed clock must not move the boundary
  assert.equal(r.launch.tick,50);
  r.clock(250,1,"FM-1");assert.equal(r.launch.owner,"Rhythm","a second Start can't take over");
  r.clock(252,1,"FM-1");assert.equal(r.launch.cue("Fill").at,96,"nor stop the owner's transport");
  r.to(96);assert.equal(r.launch.live,"Fill");
  r.clock(252);
  r.launch.clock(250,"FM-1");assert.equal(r.launch.owner,"FM-1","after Stop, the next Start's source owns the clock");
}

{ // Edits to a live section survive leaving and coming back to it.
  const r=rig();r.clock(250);r.to(5);
  r.drums.toggle(8,55);
  r.launch.cue("Fill");r.to(96);r.launch.cue("Verse");r.to(192);
  assert.equal(r.drums.pitches(8)[0].pitch,55);
  assert.equal(r.launch.store("Missing","Rhythm",phrase(1,{})),false);
  assert.equal(r.launch.store("Fill","Extended",phrase(1,{})),false,"a viewer is not a track");
  assert.equal(r.launch.store("Fill","Rhythm",{bars:0,notes:{}}),false);
}

// A drums-only rack has no eligible synth players. Acknowledging a request
// should not falsely claim Fill went live at its launch boundary.
{
  const events=[];
  const launch=new SectionLauncher({sections:["Verse","Fill"],initial:"Verse",tracks:{},onEvent:e=>events.push(e)});
  launch.clock(250);
  for(let i=0;i<30;i++)launch.clock(248);
  const cue=launch.cue("Fill");
  assert.equal(cue.at,96);
  while(launch.tick<95)assert.equal(launch.clock(248),null);
  assert.equal(launch.status(),"Live: Verse / Next: Fill");
  const skipped={kind:"skipped",id:cue.id,section:"Fill",at:96,reason:"no-eligible-tracks"};
  assert.deepEqual(launch.clock(248),skipped);
  assert.deepEqual(events.at(-1),skipped);
  assert.equal(launch.pending,null);
  assert.equal(launch.status(),"Live: Verse");
  assert.equal(launch.cue("Fill").at,192,"the next bar stays aligned after a skip");
}

console.log("Section launch: late cue on next bar, mixed loop lengths, replace/cancel, unready/recording/disconnected, Stop/Start/Continue, single clock owner");
