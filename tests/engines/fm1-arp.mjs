import assert from "node:assert/strict";
import {arpIndex,createArp} from "../../web/fm1-arp.js";
const indexes=(mode,n,count)=>Array.from({length:count},(_,i)=>arpIndex(mode,n,i));
assert.deepEqual(indexes(0,3,2),[-1,-1]);
assert.deepEqual(indexes(1,3,5),[0,1,2,0,1]);
assert.deepEqual(indexes(2,3,5),[2,1,0,2,1]);
assert.deepEqual(indexes(3,3,7),[0,1,2,1,0,1,2]);
assert.deepEqual(indexes(3,1,3),[0,0,0]);
const events=[],velocities=[],timers=new Map();
let id=0,now=0;
const arp=createArp({
  attack:(key,note,velocity)=>{events.push([now,key,note]);velocities.push(velocity);},
  release:key=>events.push([now,key,"off"]),
  tempo:()=>120,
  later:(fn,delay)=>{timers.set(++id,{fn,at:now+delay});return id;},
  cancel:id=>timers.delete(id),
});
function advance(time){
  for(;;){
    const next=[...timers].sort((a,b)=>a[1].at-b[1].at)[0];
    if(!next||next[1].at>time)break;
    timers.delete(next[0]);now=next[1].at;next[1].fn();
  }
  now=time;
}
arp.press("a",60,31);arp.press("b",67,104);
assert.deepEqual(velocities,[31,104],"Off preserves USB key velocities");
assert.deepEqual(events,[[0,"a",60],[0,"b",67]],"Off keeps ordinary polyphonic input");
arp.setMode(1);
assert.deepEqual(events.slice(-2),[[0,"a","off"],[0,"b","off"]]);
arp.press("a",67,93);arp.press("b",60,34);arp.press("c",64,57);arp.press("c",64);
advance(250);
assert.deepEqual(velocities.slice(-3),[93,57,93],"each arp step uses its held pitch's velocity");
assert.deepEqual(events.slice(-5),[[0,"fm1-arp",67],[90,"fm1-arp","off"],[125,"fm1-arp",64],[215,"fm1-arp","off"],[250,"fm1-arp",67]]);
arp.lift("a");arp.lift("b");arp.lift("c");
assert.equal(timers.size,0);
assert.deepEqual(events.at(-1),[250,"fm1-arp","off"]);
arp.press("one",72);
arp.setMode(0);advance(900);
assert.equal(timers.size,0);
assert.deepEqual(events.at(-1),[250,"fm1-arp","off"]);
console.log("FM-1 arp: directions, tempo, gate, passive Off, duplicate hold, release and mode change.");
