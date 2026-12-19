// The bridge tells the FM-1 what a section cue is doing and what the Rhythm Start knob just
// changed on the kit (SysEx 108, docs/SECTION_CUE_DISPLAY.md).
import assert from "node:assert/strict";
import {engineSlots,bandMessage} from "../../web/engine-slots.js";
import {blankPhrase} from "../../web/jacquard-take.js";
import {newKit} from "../../web/drum-kit.js";

const text=m=>String.fromCharCode(...m.slice(m[5]===2?8:6,-1));
const bands=sent=>sent.filter(m=>m[0]===240 && m[4]===108);

// Cue: held while pending, then a short result; one message per event.
{
  const saved=new Map(),sent=[];
  const storage={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)};
  const kit={binding:()=>({pack:7,project:5}),drumNote:()=>{},showKit:()=>{}};
  const rack=engineSlots({storage,kit,fm:{send:m=>sent.push(m)},report:()=>{}});
  rack.project();
  rack.receiveCR([175,119,11]);rack.receiveFM([240,125,67,66,66,3,4,247]);   // Bass on track 4
  const launch=rack.sections();
  const phrase={...blankPhrase(),bars:1,notes:{0:{pitch:40,velocity:100,gate:5}}};
  launch.store("Fill","Engine 4",phrase);
  rack.receiveCR([250]);
  assert.equal(bands(sent).length,0,"Start with nothing cued sends no band");
  launch.cue("Fill");
  let b=bands(sent).at(-1);
  assert.deepEqual(b.slice(0,6),[240,125,67,66,108,0]);
  assert.equal(text(b),"Live: Verse / Next: Fill");
  for(let i=0;i<96;i++)rack.receiveCR([248]);
  b=bands(sent).at(-1);
  assert.equal(b[5],1);assert.equal(text(b),"Live: Fill");                    // landed: brief, clears itself
  assert.equal(bands(sent).length,2,"clock pulses send nothing between events");

  launch.store("Verse","Engine 4",null);                                      // Verse can't launch: waiting, then skipped
  launch.cue("Verse");
  b=bands(sent).at(-1);
  assert.equal(b[5],0);assert.equal(text(b),"Live: Fill / Next: Verse (waiting: Engine 4)");
  for(let i=0;i<96;i++)rack.receiveCR([248]);
  b=bands(sent).at(-1);
  assert.equal(b[5],1);assert.equal(text(b),"Skipped Verse - Live: Fill");

  launch.store("Verse","Engine 4",phrase);
  launch.cue("Verse");assert.equal(bands(sent).at(-1)[5],0);
  launch.cancel();
  b=bands(sent).at(-1);
  assert.equal(b[5],1);assert.equal(text(b),"Cancelled - Live: Fill");
  launch.cue("Verse");rack.receiveCR([252]);                                  // Stop drops the cue
  assert.equal(text(bands(sent).at(-1)),"Cancelled - Live: Fill");
  for(const m of bands(sent))assert(m.slice(1,-1).every(v=>v<128),"7-bit payload");
  const before=bands(sent).length;
  rack.stop();
  assert.equal(bands(sent).length,before,"Stop with nothing pending sends no band");
}

// Leaving the rack while a cue is pending clears the FM-1's band (kind 0, empty text).
{
  const saved=new Map(),sent=[];
  const storage={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)};
  const kit={binding:()=>({pack:7,project:5}),drumNote:()=>{},showKit:()=>{}};
  const rack=engineSlots({storage,kit,fm:{send:m=>sent.push(m)},report:()=>{}});
  rack.project();
  rack.receiveCR([175,119,11]);rack.receiveFM([240,125,67,66,66,3,4,247]);
  const launch=rack.sections();
  launch.store("Fill","Engine 4",{...blankPhrase(),bars:1,notes:{0:{pitch:40,velocity:100,gate:5}}});
  rack.receiveCR([250]);
  launch.cue("Fill");
  assert.equal(bands(sent).at(-1)[5],0);
  rack.stop();
  assert.deepEqual(bands(sent).at(-1),[240,125,67,66,108,0,247],"rack.stop() clears a pending cue band");
  let portOpen=true;
  const gone=engineSlots({storage,kit,fm:{send:m=>{if(!portOpen)throw new Error("port closed");sent.push(m);}},report:()=>{}});
  gone.project();gone.receiveCR([175,119,11]);gone.receiveFM([240,125,67,66,66,3,4,247]);
  const l2=gone.sections();l2.store("Fill","Engine 4",{...blankPhrase(),bars:1,notes:{0:{pitch:40,velocity:100,gate:5}}});
  gone.receiveCR([250]);l2.cue("Fill");
  portOpen=false;
  gone.stop();                                                                 // Stop does not throw on a closed port
}

// Kit: Rhythm Start shows the sound's name, or "LOCK step N" while a hit is held.
{
  const drafts=new Map(),sent=[];
  const kit={binding:()=>({pack:0,project:0}),sendKitHit:()=>true,
    sampleList:()=>[{id:0,name:"00_KICK.wav"},{id:1,name:"01_SNARE.wav"}]};
  const rack=engineSlots({kit,fm:{send:m=>sent.push(m)},report:()=>{},
    storage:{getItem:k=>drafts.get(k),setItem:(k,v)=>drafts.set(k,v)}});
  rack.setKit(newKit([0,1]));
  rack.toggleKitStep(4,1);
  rack.receiveCR([175,119,1]);                                                // drum kit focused
  rack.selectKitSound(0);
  rack.receiveCR([175,111,64+5]);                                             // Start +5 on the kick
  let b=bands(sent).at(-1);
  assert.deepEqual(b.slice(0,8),[240,125,67,66,108,2,0,5]);
  assert.equal(text(b),"00_KICK");
  assert(rack.holdKitHit(4,1));
  rack.receiveCR([175,111,64+9]);                                             // a lock on the held snare hit
  b=bands(sent).at(-1);
  assert.deepEqual(b.slice(0,8),[240,125,67,66,108,2,0,9]);
  assert.equal(text(b),"LOCK step 5");
  rack.editKitSound("cutoff",-27);
  b=bands(sent).at(-1);
  assert.deepEqual(b.slice(5,8),[2,1,100]);assert.equal(text(b),"LOCK step 5");
  rack.releaseKitHit();rack.selectKitSound(2);                                // a sound with no sample yet
  rack.editKitSound("start",1);
  assert.equal(text(bands(sent).at(-1)),"Sound 3");
  rack.stop();
}
assert.deepEqual(bandMessage(1,"Tést"),[240,125,67,66,108,1,84,63,115,116,247]);
console.log("FM-1 cue band: pending cue held, landed/skipped/cancelled shown briefly; kit Start/cutoff readout names the sound or the locked step.");
