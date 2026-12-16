// Next playable slice 6: a base sound edit changes every hit of that sound; a lock
// on one held hit changes only that hit. Real bridge lane, real compiled kit mixer.
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {engineSlots,validateSlots} from "../web/engine-slots.js";
import {newKit,hitPacket} from "../web/drum-kit.js";
import {SimulatedRhythm,names,demoSample} from "../web/drum-simulator.js";

const module=await WebAssembly.compile(await readFile(new URL("../web/drum-engine.wasm",import.meta.url)));
const samples=names.map((_,i)=>demoSample(i,8000));
const FRAMES_PER_TICK=320,STEP=6*FRAMES_PER_TICK,BAR=16*STEP; // one step holds a whole 0.24 s kick

function rig(){
  const rhythm=new SimulatedRhythm(module,samples),packets=[],reports=[],drafts=new Map();
  const kit={binding:()=>({pack:0,project:0}),sendKitHit(p){packets.push(p);assert(rhythm.receive(p),"mixer accepts "+p);return true;}};
  const rack=engineSlots({kit,fm:{send(){}},report:m=>reports.push(m),
    storage:{getItem:k=>drafts.get(k),setItem:(k,v)=>drafts.set(k,v)}});
  rack.setKit(newKit(names.map((_,i)=>i)));
  // Kick (sound 1) on steps 1 and 9; snare (sound 2) on step 5.
  rack.toggleKitStep(0,0);rack.toggleKitStep(8,0);rack.toggleKitStep(4,1);
  rack.receiveCR([175,119,1]); // Rhythm focuses the drum kit (slot 1)
  return {rhythm,packets,reports,rack};
}
// Two bars from Start: the step each packet played on, and the mono mix.
function play({rhythm,packets,rack},bars=2){
  packets.length=0;rhythm.core.kit_clear(); // drop auditions struck before Start
  const audio=new Float32Array(bars*BAR),hits=[];
  rack.receiveCR([250]);
  for(let tick=0;tick<bars*96;tick++){
    const before=packets.length;
    rack.receiveCR([248]);
    for(const p of packets.slice(before))hits.push({step:tick/6,packet:p});
    rhythm.render(audio.subarray(tick*FRAMES_PER_TICK,(tick+1)*FRAMES_PER_TICK));
  }
  rack.receiveCR([252]);rhythm.core.kit_clear();
  return {hits,audio};
}
const window=(audio,step)=>Array.from(audio.subarray(step*STEP,step*STEP+STEP));
const packetAt=(run,step)=>run.hits.filter(h=>h.step===step).map(h=>h.packet);

const base=rig(),baseline=play(base);
assert.deepEqual(baseline.hits.map(h=>h.step),[0,4,8,16,20,24]);
assert.deepEqual(packetAt(baseline,0),[hitPacket(0,0,96)]); // unshaped hits keep the nine-byte packet
assert.deepEqual(window(baseline.audio,0),window(baseline.audio,8),"both kicks start identical");

// 1. Base edit: Rhythm Start, nothing held, kit focused, after striking the kick pad.
{
  const r=rig();
  r.rack.finger(r.rack.kitState().pads.indexOf(0),100);r.rack.finger(r.rack.kitState().pads.indexOf(0),0);
  r.rack.receiveCR([175,111,64+40]);
  assert.deepEqual(r.rack.kitState().start.slice(0,2),[40,0]);
  assert.match(r.reports.at(-1),/Sound 1 · Start 40$/);
  const run=play(r);
  for(const step of [0,8,16,24])assert.deepEqual(packetAt(run,step),[hitPacket(0,0,96,40,127)],"every kick hit moves");
  for(const step of [4,20])assert.deepEqual(packetAt(run,step),packetAt(baseline,step),"the snare is untouched");
  assert.notDeepEqual(window(run.audio,0),window(baseline.audio,0));
  assert.deepEqual(window(run.audio,0),window(run.audio,8),"both kicks change the same way");
  // Clamped at the end of the range; a relative turn never wraps.
  r.rack.receiveCR([175,111,127]);r.rack.receiveCR([175,111,127]);
  assert.equal(r.rack.kitState().start[0],127);
}

// 2. Two locks on one held hit: Start (Rhythm encoder) and low-pass cutoff.
const lockedRig=rig();
{
  const {rack}=lockedRig;
  assert.equal(rack.holdKitHit(8,1),false,"no snare on step 9");
  assert(rack.holdKitHit(8,0));
  rack.receiveCR([175,111,64+50]);
  assert.equal(rack.editKitSound("cutoff",-90),37);
  rack.releaseKitHit();
  assert.equal(rack.kitState().start,undefined,"the kick's base Start is unchanged");
  assert.equal(rack.kitState().cutoff,undefined,"the kick's base cutoff is unchanged");
  const run=play(lockedRig);
  for(const step of [8,24])assert.deepEqual(packetAt(run,step),[hitPacket(0,0,96,50,37)],"the held hit carries both locks");
  for(const step of [0,4,16,20])assert.deepEqual(packetAt(run,step),packetAt(baseline,step),"adjacent hits and lanes unchanged");
  // Audio: the adjacent kick (and the snare under it) is sample-identical in both bars.
  for(const step of [0,16])assert.deepEqual(window(run.audio,step),window(baseline.audio,step));
  assert.notDeepEqual(window(run.audio,8),window(baseline.audio,8));
  // The locked hit starts at its new offset and is low-passed: quieter, smoother than an unfiltered start.
  const hp=w=>w.slice(1).reduce((s,v,i)=>s+Math.abs(v-w[i]),0);
  const startOnly=new SimulatedRhythm(module,samples);startOnly.receive(hitPacket(0,0,96,50,127));
  const plain=new Float32Array(STEP);startOnly.render(plain);
  assert(hp(window(run.audio,8))<hp(Array.from(plain)),"cutoff removes high-frequency energy");
}

// 3. Clear just the cutoff lock: Start still applies. Then a base edit leaves the remaining lock in charge.
{
  const {rack}=lockedRig;
  rack.holdKitHit(8,0);
  assert(rack.clearKitLock("cutoff"));
  assert.equal(rack.clearKitLock("cutoff"),false);
  rack.releaseKitHit();
  rack.selectKitSound(0);rack.editKitSound("cutoff",-27); // base cutoff 100 for every kick
  const run=play(lockedRig);
  assert.deepEqual(packetAt(run,8),[hitPacket(0,0,96,50,100)],"Start lock + inherited base cutoff");
  assert.deepEqual(packetAt(run,0),[hitPacket(0,0,96,0,100)],"the unlocked kick follows the base");
}

// 4. Save and reload: locks survive, out-of-range locks are refused, legacy material loads unchanged.
{
  const saved=lockedRig.rack.snapshot();
  assert.deepEqual(saved[0].phrase.notes[8],{pitch:48,velocity:96,gate:1,start:50});
  validateSlots(saved);
  const bad=structuredClone(saved);bad[0].phrase.notes[8].cutoff=128;
  assert.throws(()=>validateSlots(bad),/cutoff lock/);
  const badBase=structuredClone(saved);badBase[0].kit.start=[1,2];
  assert.throws(()=>validateSlots(badBase),/kit/i);
  const fresh=rig();fresh.rack.restore(saved);
  assert.deepEqual(packetAt(play(fresh),8),[hitPacket(0,0,96,50,100)]);
  const legacy=structuredClone(base.rack.snapshot());
  validateSlots(legacy);assert.equal(legacy[0].kit.start,undefined);
  const old=rig();old.rack.restore(legacy);
  assert.deepEqual(play(old).audio,baseline.audio,"legacy kit renders as before");
}

// 5. A removed held hit never turns a lock gesture into a sound edit.
{
  const r=rig();
  assert(r.rack.holdKitHit(0,0));r.rack.toggleKitStep(0,0);
  assert.equal(r.rack.editKitSound("start",10),null);
  assert.equal(r.rack.kitState().start,undefined);
}
// A fresh project session renders the same parallel distortion on exactly the held kick.
{
  const original=rig(),{rack}=original;
  rack.selectKitSound(0);rack.editKitSound("drive",20);
  const inherited=play(original);
  rack.holdKitHit(8,0);rack.editKitSound("drive",92);rack.releaseKitHit();
  const locked=play(original);
  assert.deepEqual(packetAt(locked,8),[hitPacket(0,0,96,0,127,112)]);
  assert.notDeepEqual(window(locked.audio,8),window(inherited.audio,8));
  for(const step of [0,4,16,20])assert.deepEqual(window(locked.audio,step),window(inherited.audio,step));

  const reopened=rig();
  reopened.rack.restore(JSON.parse(JSON.stringify(rack.snapshot())));
  assert.deepEqual(play(reopened).audio,locked.audio);
  reopened.rack.holdKitHit(8,0);
  reopened.rack.editKitSound("drive",-127); // an explicit dry lock overrides a driven sound
  assert.deepEqual(window(play(reopened).audio,8),window(baseline.audio,8));
  assert(reopened.rack.clearKitLock("drive"));
  reopened.rack.releaseKitHit();
  assert.deepEqual(play(reopened).audio,inherited.audio);

  // Render the same simultaneous tail and kick separately and together at unity velocity.
  const render=(...packets)=>{
    const mixer=new SimulatedRhythm(module,[Int16Array.of(9000,-9000,7000),Int16Array.of(-300,200,-300)]);
    for(const packet of packets)assert(mixer.receive(packet));
    const audio=new Float32Array(3);mixer.render(audio);return Array.from(audio,x=>x*32768);
  };
  const wet=hitPacket(0,0,127,0,127,127),tail=hitPacket(0,1,127);
  assert.deepEqual(render(wet),[32767,-32768,28000]);
  assert.deepEqual(render(wet,tail),render(wet).map((x,i)=>x+render(tail)[i]));
  const bad=structuredClone(rack.snapshot());bad[0].phrase.notes[8].drive=128;
  assert.throws(()=>validateSlots(bad),/drive lock/);
}
console.log("Per-hit Drive: adjacent audio, explicit dry, overlap, clear and reopen passed. Kit Start/cutoff: base edit moves every kick, two locks change only the held hit, adjacent hit audio identical, clear one lock, save and legacy reload passed.");
