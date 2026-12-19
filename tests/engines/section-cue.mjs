import assert from "node:assert/strict";
import {SectionCue} from "../../web/section-cue.js";

const rig=new SectionCue(["Verse","Fill","Break"],"Verse");
const parts=[{name:"Rhythm",length:192,start:0},{name:"FM-1",length:768,start:0}];
const ready=cue=>parts.forEach(part=>assert.equal(rig.prepare(cue.id,part.name),true));
assert.equal(rig.queue("Fill"),null,"no cue on a stopped transport");
rig.start();
assert.equal(rig.tick(60),null);
const first=rig.queue("Fill");
assert.equal(first.at,96);
assert.equal(rig.queue("Fill").id,first.id,"repeated pad press doesn't invalidate acknowledgments");
assert.equal(rig.queue("missing"),null);
assert.equal(rig.pending.id,first.id);
assert.equal(rig.prepare(first.id,"Rhythm"),true);
const next=rig.queue("Break");
assert.notEqual(first.id,next.id);
assert.equal(next.at,96);
assert.equal(rig.prepare(first.id,"FM-1"),false,"late ack from superseded cue");
assert.equal(rig.prepare(next.id,"Extended"),false,"viewer is not part of the commit");
ready(next);
let viewerFeed=()=>rig.pending;
assert.equal(viewerFeed().id,next.id);
viewerFeed=null; // Extended disconnects; neither player depends on it.
assert.equal(rig.tick(95),null);
assert.equal(rig.live,"Verse");
assert.deepEqual(parts.map(p=>(95-p.start)%p.length),[95,95]);
const event=rig.tick(96);
assert.deepEqual(event,{kind:"launch",id:next.id,section:"Break",from:"Verse",at:96});
assert.equal(rig.live,"Break");
// Both simulated players consume one launch. Release the previous gates before
// each section onset. There is no separate launch caused by an individual loop.
const log=[];
for(const part of parts){
  log.push([event.at,part.name,"off",event.from]);
  part.start=event.at;
  log.push([event.at,part.name,"on",event.section]);
}
assert.deepEqual(log,[[96,"Rhythm","off","Verse"],[96,"Rhythm","on","Break"],[96,"FM-1","off","Verse"],[96,"FM-1","on","Break"]]);
assert.deepEqual(parts.map(p=>(96-p.start)%p.length),[0,0]);
assert.equal(rig.tick(96),null);
assert.equal(rig.tick(95),null);
assert.equal(rig.tick(97),null);
assert.equal(rig.pending,null);

const cancel=rig.queue("Fill");
ready(cancel);assert.equal(rig.cancel(),true);
assert.equal(rig.tick(288),null);
assert.equal(rig.live,"Break");
assert.equal(rig.prepare(cancel.id,"Rhythm"),false);

const unready=rig.queue("Fill");
ready(unready);
assert.equal(rig.tick(383),null);
assert.equal(rig.prepare(unready.id,"FM-1",false),true);
assert.equal(rig.prepare(unready.id,"FM-1"),false,"a delayed confirmation cannot undo a withdrawal");
assert.deepEqual(rig.pending.waiting,["FM-1"]);
assert.deepEqual(rig.tick(384),{kind:"skipped",id:unready.id,section:"Fill",at:384,reason:"not-ready",waiting:["FM-1"]});
assert.equal(rig.live,"Break");
assert.equal(rig.prepare(unready.id,"FM-1"),false);
assert.equal(rig.tick(385),null);

const retry=rig.queue("Fill");
assert.notEqual(retry.id,unready.id);
assert.equal(retry.at,480);
assert.deepEqual(retry.waiting,["Rhythm","FM-1"],"both players must confirm the new cue");
assert.equal(rig.prepare(unready.id,"Rhythm"),false);
assert.equal(rig.prepare(retry.id,"Rhythm",false),true);
ready(retry);
assert.equal(rig.prepare(unready.id,"FM-1",false),false);
assert.deepEqual(rig.tick(480),{kind:"launch",id:retry.id,section:"Fill",from:"Break",at:480});
assert.equal(rig.tick(480),null);

const missed=rig.queue("Break");
ready(missed);
assert.equal(rig.tick(577).reason,"missed-boundary");
assert.equal(rig.live,"Fill");
const prior=rig.queue("Break");ready(prior);
rig.stop();assert.equal(rig.pending,null);
rig.start();assert.equal(rig.prepare(prior.id,"Rhythm"),false);assert.equal(rig.tick(0),null);
assert.equal(rig.live,"Fill");
console.log("Section cue: shared next bar, replacement/cancel, unready/missed boundary, stale acknowledgments");
