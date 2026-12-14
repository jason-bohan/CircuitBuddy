import assert from "node:assert/strict";
import {engineSlots} from "../web/engine-slots.js";
import {blankPhrase} from "../web/jacquard-take.js";

const header=[240,125,67,66];
// Exercise both directions: arm on one box, play on the other, disarm on either.
for(const kind of [1,2,3,4,5,6,7,8]){
  const wire=[], reports=[], stored=new Map();
  const rack=engineSlots({
    storage:{getItem:k=>stored.get(k)??null,setItem:(k,v)=>stored.set(k,v)},
    fm:{send:m=>wire.push(m)}, report:s=>reports.push(s), lengthMode:()=>"fixed",
    kit:{binding:()=>({pack:1,project:0}),showKit(){},drumNote(){}},
    hosted:{available:()=>true,focus:()=>true,leave(){},note(){}},
  });
  const lane=5, other=blankPhrase();
  other.notes[0]={pitch:60,velocity:80,gate:10};
  rack.restore([null,null,{type:7,phrase:other},null,null,{type:kind,phrase:blankPhrase()}]);
  const originalOther=structuredClone(rack.snapshot()[2]);
  const cr=m=>rack.receiveCR(m),fm=m=>rack.receiveFM(m);
  const ticks=count=>{for(let i=0;i<count;i++)cr([248]);};
  const hit=(pitch,v)=>kind===1?cr([164,pitch-60,v]):fm([v?158:142,pitch,v]);
  const feedback=()=>wire.filter(m=>m[4]===110).map(m=>m.slice(5,-1));
  cr([175,119,8+lane]);
  cr([175,109,4]);cr([175,109,1]);cr([250]);ticks(1);
  hit(60,93);ticks(4);hit(60,0);fm([175,117,1]);
  assert(Object.keys(rack.snapshot()[lane].phrase.notes).length>0);
  fm([175,117,5]);fm([175,117,1]);ticks(96);
  hit(64,101);ticks(6);hit(64,0);cr([175,109,1]);cr([252]);
  const edited=rack.snapshot();
  assert.equal(edited[lane].phrase.bars,1);
  assert(Object.values(edited[lane].phrase.notes).some(n=>n.velocity===101));
  assert.deepEqual(edited[2],originalOther);
  assert.deepEqual(feedback(),[1,3,0,1,3,0].map(state=>[lane,kind,state]));
  cr([175,119,15]);cr([175,109,1]);
  assert.match(reports.at(-1),/Choose an engine for slot 8/);
  rack.restore(edited);
  assert.deepEqual(rack.snapshot()[lane],edited[lane]);
  rack.stop();
}
console.log("Both Record gestures reach every assigned engine kind; fixed loops, selected-slot feedback and reload passed.");
