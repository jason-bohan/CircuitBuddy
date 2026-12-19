// Buddy Grid pads through the bridge: hold Patterns and tap a section pad (AF 120) to cue or
// cancel a section on the launcher; a held Rhythm kit pad (AF 113/114) selects its nearest hit
// so Rhythm Start (AF 111) locks that step only. docs/SEQUENCER_GESTURES.md, docs/PARAMETER_LOCKS.md
import assert from "node:assert/strict";
import {engineSlots} from "../../web/engine-slots.js";
import {newKit} from "../../web/drum-kit.js";
import {blankPhrase} from "../../web/jacquard-take.js";

function rig(){
  const saved=new Map(),reports=[],sent=[];
  const kit={binding:()=>({pack:0,project:0}),sendKitHit:()=>true,drumNote(){},showKit(){}};
  const rack=engineSlots({kit,fm:{send:m=>sent.push(m)},report:m=>reports.push(m),
    storage:{getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)}});
  return {rack,reports,sent};
}
const clock=(rack,code,n=1)=>{while(n-->0)rack.receiveCR([code]);};

// 1. Cue and cancel a section from the Rhythm.
{
  const {rack,reports}=rig();
  rack.project();
  rack.receiveCR([175,119,11]);rack.receiveFM([240,125,67,66,66,3,4,247]);   // Bass on track 4
  assert(rack.receiveCR([175,120,2]));
  assert.equal(reports.at(-1),"Press Play to cue a section.");             // no launcher, no bar line yet
  const events=[],launch=rack.sections({onEvent:e=>events.push(e)});
  launch.store("Fill","Engine 4",{...blankPhrase(),bars:1,notes:{0:{pitch:40,velocity:100,gate:5}}});
  rack.receiveCR([175,120,2]);
  assert.equal(reports.at(-1),"No section cued · Live: Verse");            // stopped: the launcher refuses
  clock(rack,250);clock(rack,248,30);
  assert(rack.receiveCR([175,120,2]));                                     // pad 2 = Fill
  assert.equal(launch.pending.section,"Fill");
  assert.match(reports.at(-1),/Live: Verse \/ Next: Fill/);
  assert(rack.receiveCR([175,120,0]));                                     // the waiting pad again: cancel
  assert.equal(launch.pending,null);
  assert.equal(events.at(-1).kind,"cancelled");
  assert.equal(reports.at(-1),"Live: Verse");
  rack.receiveCR([175,120,2]);clock(rack,248,66);                          // pulses 30-95 stay in Verse
  assert.equal(launch.live,"Verse");
  clock(rack,248);                                                          // the bar line, as the pads show it
  assert.equal(launch.live,"Fill");
  assert.equal(events.at(-1).kind,"launch");
  rack.receiveCR([175,120,0]);
  assert.match(reports.at(-1),/^No section cued/);                          // nothing waiting to cancel
  rack.stop();
}

// 2. The bridge builds its own launcher at Start when nothing else did.
{
  const {rack,reports}=rig();
  rack.project();
  clock(rack,250);clock(rack,248,10);
  rack.receiveCR([175,120,2]);
  assert.match(reports.at(-1),/Live: Verse \/ Next: Fill/);
  clock(rack,252);
  assert.equal(reports.at(-1),"Live: Verse");                               // Stop drops the cue
  rack.stop();
}

// 3. A held Rhythm kit pad selects its hit's step; Start locks that hit only.
{
  const {rack,reports}=rig();
  rack.setKit(newKit([...Array(16).keys()]));
  rack.toggleKitStep(0,0);rack.toggleKitStep(8,0);rack.toggleKitStep(4,1);  // kick 1 and 9, snare 5
  rack.receiveCR([175,119,1]);                                              // the drum kit
  const pad=rack.kitState().pads.indexOf(0),notes=()=>rack.snapshot()[0].phrase.notes;
  assert.equal(rack.receiveCR([175,114,1<<pad]),false,"the drum panel still sees the held mask");
  assert.equal(reports.at(-1),"Step 1 · Sound 1 held");
  rack.receiveCR([175,111,64+30]);
  assert.equal(notes()[0].start,30);
  assert.equal(notes()[8].start,undefined,"the other kick is untouched");
  assert.equal(rack.kitState().start,undefined,"the sound's base Start is untouched");
  rack.receiveCR([175,114,0]);                                              // release: base edits again
  rack.receiveCR([175,111,64+5]);
  assert.equal(rack.kitState().start[0],5);
  assert.equal(notes()[0].start,30,"the lock survives a base edit");
  // While playing, the hit nearest the playhead: just after step 9 picks step 9, not step 1.
  clock(rack,250);clock(rack,248,8*6+2);
  rack.receiveCR([175,114,1<<pad]);
  assert.equal(reports.at(-1),"Step 9 · Sound 1 held");
  rack.receiveCR([175,111,64-4]);
  assert.equal(notes()[8].start,1);                                         // base 5, locked 4 lower
  assert.equal(notes()[0].start,30);
  // A second pad held on top moves the selection; lifting the first keeps it.
  const snare=rack.kitState().pads.indexOf(1);
  rack.receiveCR([175,114,(1<<pad)|(1<<snare)]);
  assert.equal(reports.at(-1),"Step 5 · Sound 2 held");
  rack.receiveCR([175,114,1<<snare]);
  rack.receiveCR([175,111,64+7]);
  assert.equal(notes()[4].start,7);
  rack.receiveCR([175,114,0]);clock(rack,252);rack.stop();
}
// 4. Releasing the selected pad retargets the surviving hold, including across mask bytes.
for(const second of [1,7]){
  const {rack,reports,sent}=rig();
  const k=newKit([...Array(16).keys()]);
  [k.pads[1],k.pads[second]]=[k.pads[second],k.pads[1]];
  rack.setKit(k);
  rack.toggleKitStep(0,0);rack.toggleKitStep(8,0);rack.toggleKitStep(4,1);
  rack.receiveCR([175,119,1]);
  const maskCC=second===7?113:114, both=second===7?1:3, survivor=second===7?0:1;
  const notes=()=>rack.snapshot()[0].phrase.notes;
  rack.receiveCR([175,114,1]);                           // Hold kick first.
  rack.receiveCR([175,maskCC,both]);                     // Hold snare as well.
  assert.equal(reports.at(-1),"Step 5 · Sound 2 held");
  rack.receiveCR([175,maskCC,survivor]);                 // Release snare, keep kick held.
  rack.receiveCR([175,111,64+5]);
  assert.equal(notes()[0].start,5,"the surviving kick takes the Start lock");
  assert.equal(notes()[8].start,undefined,"the other kick is untouched");
  assert.equal(notes()[4].start,undefined,"the released snare is untouched");
  assert.equal(rack.kitState().start,undefined,"neither base sound changes");
  assert.equal(reports.at(-1),"Step 1 · Sound 1 · Start 5 · locked");
  const readout=sent.at(-1);
  assert.deepEqual(readout.slice(0,8),[240,125,67,66,108,2,0,5]);
  assert.equal(String.fromCharCode(...readout.slice(8,-1)),"LOCK step 1");
  rack.receiveCR([175,114,0]);                           // Last release resumes base edits.
  rack.receiveCR([175,111,64+3]);
  assert.deepEqual(rack.kitState().start.slice(0,2),[3,0],"base edit stays on kick");
  assert.equal(notes()[0].start,5,"the per-hit lock survives the base edit");
  rack.stop();
}
console.log("Rhythm cue and kit lock: Patterns pads cue and cancel Fill on the bar line through the launcher; a held Rhythm kit pad locks Start on its nearest hit only.");
