import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {engineSlots,validateSlots} from "../../web/engine-slots.js";
import {newKit,hitPacket} from "../../web/drum-kit.js";
import {SimulatedRhythm,names,demoSample} from "../../web/drum-simulator.js";

const module=await WebAssembly.compile(await readFile(new URL("../../web/drum-engine.wasm",import.meta.url)));
const samples=[...names.map((_,i)=>demoSample(i,8000)),...names.map((_,i)=>demoSample(i,8000))];
const FRAMES_PER_TICK=320;

function makeRig(drafts=new Map()){
  const rhythm=new SimulatedRhythm(module,samples),packets=[],reports=[],racks=[];
  const kit={
    binding:()=>({pack:0,project:0}),
    sendKitHit(p){packets.push(p);assert(rhythm.receive(p),"mixer accepts "+p);return true;},
    showKit(){},
    usePrimaryPads(){},
    clearPrimaryPads(){},
  };
  const rack=engineSlots({
    kit,
    fm:{send(){}},
    report:m=>reports.push(m),
    onRack:data=>racks.push(data),
    storage:{getItem:k=>drafts.get(k),setItem:(k,v)=>drafts.set(k,v)},
  });
  return {rhythm,packets,reports,racks,drafts,rack};
}

function playBar({rhythm,packets,rack}){
  packets.length=0;rhythm.core.kit_clear();
  const audio=new Float32Array(16*6*FRAMES_PER_TICK),hits=[];
  let activeAtStep0=0;
  rack.receiveCR([250]);
  for(let tick=0;tick<96;tick++){
    const before=packets.length;
    rack.receiveCR([248]);
    for(const p of packets.slice(before))hits.push({step:tick/6,packet:p});
    rhythm.render(audio.subarray(tick*FRAMES_PER_TICK,(tick+1)*FRAMES_PER_TICK));
    if(tick===0)activeAtStep0=rhythm.core.kit_active();
  }
  rack.receiveCR([252]);
  return {hits,activeAtStep0};
}

// 1. Track 3 Drum Kit + WTS Track 2 + per-hit locks + finger pad remap + save & cold-reopen
{
  const rig=makeRig();
  const {rack,packets,racks}=rig;

  // Customize WTS on Track 2 (slots[1]) and leave Track 1 (slots[0]) empty.
  rack.receiveCR([175,119,9]);
  rack.receiveFM([190,93,2]);
  rack.receiveFM([190,74,42]);
  const wtsBefore=structuredClone(rack.snapshot()[1]);
  assert.deepEqual(wtsBefore,{type:2,patch:[32,2,42]});

  // Assign Drum Kit on Track 3 (slots[2]) and focus Track 3 via Rhythm (10 = track 3).
  const k3=newKit(Array.from({length:16},(_,i)=>16+i));
  rack.setKit(k3,2);
  rack.receiveCR([175,119,10]);
  assert.equal(rack.kitFocused(),true,"Track 3 kit is focused");
  const latestRack=racks.at(-1);
  assert.equal(latestRack[3],2,"Track 2 strip stays WTS");
  assert.equal(latestRack[6],1,"Track 3 strip is Drum Kit");
  assert.equal(latestRack[8],2,"Track 3 strip has focus");

  // Program hits on Track 3.
  assert.equal(rack.toggleKitStep(0,0,2),true);
  assert.equal(rack.toggleKitStep(8,0,2),true);
  assert.equal(rack.toggleKitStep(4,1,2),true);

  // Program per-hit locks on step 8, sound 0 on Track 3 (Start via relative encoder, Cutoff & Drive).
  assert.equal(rack.holdKitHit(8,0,2),true);
  rack.receiveCR([175,111,64+45]);
  assert.equal(rack.editKitSound("cutoff",-80,2),47);
  assert.equal(rack.editKitSound("drive",60,2),60);
  rack.releaseKitHit();
  assert.equal(rack.kitState(2).start,undefined,"base Start on Track 3 is untouched");
  assert.equal(rack.kitState(2).cutoff,undefined,"base Cutoff on Track 3 is untouched");

  // Remap finger pad 0 on Track 3 to sound 12 (sample 28) and strike it via Rhythm pad.
  const remapped=rack.kitState(2);
  remapped.pads[0]=12;
  rack.setKit(remapped,2);
  packets.length=0;
  rack.receiveCR([164,0,110]);
  rack.receiveCR([164,0,0]);
  assert.deepEqual(packets,[hitPacket(0,28,110)],"remapped pad 0 on Track 3 strikes sound 12 (sample 28)");

  // Cold-reopen from saved storage into a brand-new engineSlots instance.
  const savedKey="CircuitBuddy.Slots.0.0";
  validateSlots(JSON.parse(rig.drafts.get(savedKey)));
  const reopened=makeRig(rig.drafts);
  reopened.rack.project();

  const snap=reopened.rack.snapshot();
  assert.equal(snap[0],null,"Track 1 remains empty after cold reopen");
  assert.deepEqual(snap[1],wtsBefore,"WTS on Track 2 is untouched after cold reopen");
  assert.equal(snap[2].type,1,"Track 3 remains Drum Kit");
  assert.equal(reopened.rack.kitState(2).pads[0],12,"remapped finger pad survives cold reopen");
  assert.equal(snap[2].phrase.notes[0].pitch,48);
  assert.equal(snap[2].phrase.notes[4].pitch,49);
  assert.equal(snap[2].phrase.notes[8].start,45);
  assert.equal(snap[2].phrase.notes[8].cutoff,47);
  assert.equal(snap[2].phrase.notes[8].drive,60);

  const run=playBar(reopened);
  assert.deepEqual(run.hits.map(h=>h.step),[0,4,8]);
  assert.deepEqual(run.hits[0].packet,hitPacket(0,16,96));
  assert.deepEqual(run.hits[1].packet,hitPacket(0,17,96));
  assert.deepEqual(run.hits[2].packet,hitPacket(0,16,96,45,47,60));
}

// 2. Dual-kit isolation (Track 1 + Track 3 simultaneously) & shared 8-voice pool (KIT_VOICES = 8)
{
  const rig=makeRig();
  const {rack,racks}=rig;
  rack.project();

  const k1={...newKit(Array.from({length:16},(_,i)=>i)),shape:0,positions:[0,1,2,3,8,9,10,11],pads:[0,1,2,3,4,5,6,7]};
  const k3={...newKit(Array.from({length:16},(_,i)=>16+i)),shape:4,positions:[16,17,18,19,24,25,26,27],pads:[8,9,10,11,12,13,14,15]};
  rack.setKit(k1,0);
  rack.setKit(k3,2);

  // Separate mixer strips for Track 1 (index 0) and Track 3 (index 2), WTS at index 1.
  const strip=racks.at(-1);
  assert.deepEqual([strip[0],strip[3],strip[6]],[1,2,1]);

  // Program distinct patterns and locks on Track 1 and Track 3; verify isolation.
  rack.toggleKitStep(0,0,0);
  rack.holdKitHit(0,0,0);rack.editKitSound("start",20,0);rack.releaseKitHit();

  rack.toggleKitStep(0,5,2);
  rack.holdKitHit(0,5,2);rack.editKitSound("cutoff",-97,2);rack.releaseKitHit();
  rack.selectKitSound(5,2);rack.editKitSound("drive",50,2);

  // Editing Track 3 must not touch Track 1, and vice versa.
  assert.equal(rack.kitState(0).drive,undefined,"Track 3 base drive did not touch Track 1");
  assert.equal(rack.kitState(2).start,undefined,"Track 1 lock did not touch Track 3");
  assert.deepEqual(rack.kitState(0).positions,[0,1,2,3,8,9,10,11]);
  assert.deepEqual(rack.kitState(2).positions,[16,17,18,19,24,25,26,27]);
  assert.deepEqual(rack.kitState(0).pads,[0,1,2,3,4,5,6,7]);
  assert.deepEqual(rack.kitState(2).pads,[8,9,10,11,12,13,14,15]);

  // Save and cold-reopen preserves both kits independently.
  const reopened=makeRig(rig.drafts);
  reopened.rack.project();
  const s=reopened.rack.snapshot();
  assert.equal(s[0].phrase.notes[0].start,20);
  assert.equal(s[2].phrase.notes[0].cutoff,30);
  assert.equal(s[2].kit.drive[5],50);
  assert.equal(s[0].kit.drive,undefined);

  // Shared 8-voice mixer pool: 5 simultaneous hits on Track 1 + 4 on Track 3 = 9 hits -> capped at 8 active voices.
  for(const sound of [1,2,3,4])reopened.rack.toggleKitStep(0,sound,0);
  for(const sound of [6,7,8])reopened.rack.toggleKitStep(0,sound,2);
  const run=playBar(reopened);
  assert.equal(run.hits.filter(h=>h.step===0).length,9,"both kits emitted 9 total hits at step 0");
  assert.equal(run.activeAtStep0,8,"shared mixer pool caps active voices at KIT_VOICES = 8");
}

console.log("Track 3 Drum Kit + WTS Track 2 + pad remap + save/reopen + dual-kit 8-voice isolation passed.");
