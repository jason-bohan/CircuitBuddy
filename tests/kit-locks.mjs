// Next playable slice 6: one base sound edit and two locks on one held kit hit.
// The bridge rack drives the compiled kit mixer; every comparison is on rendered PCM
// or on the exact hit packets, so "unchanged" means byte-identical.
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {engineSlots,validateSlots} from "../web/engine-slots.js";
import {newKit,hitPacket,checkKit} from "../web/drum-kit.js";
import {SimulatedRhythm,names,demoSample} from "../web/drum-simulator.js";

const RATE=8000,FRAMES=400;              // one clock tick; a step (6 ticks) outlasts every short demo tail
const samples=names.map((_,i)=>demoSample(i,RATE));
const module=await WebAssembly.compile(await readFile(new URL("../web/drum-engine.wasm",import.meta.url)));
const KICK=0,SNARE=1,BAR=96;

function rig(){
  const drafts=new Map(),reports=[],packets=[];
  let rhythm=new SimulatedRhythm(module,samples);
  const kit={binding:()=>({pack:0,project:0}),sendKitHit(p){packets.push({p:p.slice(),at:clock});return rhythm.receive(p);}};
  const rack=engineSlots({kit,fm:{send(){}},report:m=>reports.push(m),
    storage:{getItem:k=>drafts.get(k),setItem:(k,v)=>drafts.set(k,v)}});
  let clock=0;
  rack.setKit(newKit(names.map((_,i)=>i)));
  // Kick on steps 1 and 5 (the adjacent hit of the same sound), snare on step 3 (another lane).
  for(const [step,sound] of [[0,KICK],[4,KICK],[2,SNARE]])assert(rack.toggleKitStep(step,sound));
  rack.receiveCR([175,119,1]);           // the Rhythm focuses drum track 1: the kit owns the knobs
  return {rack,reports,packets,drafts,
    play(bars=1){
      rhythm=new SimulatedRhythm(module,samples);packets.length=0;clock=0;
      const out=new Float32Array(bars*BAR*FRAMES);
      rack.receiveCR([250]);
      for(;clock<bars*BAR;clock++){rack.receiveCR([248]);rhythm.render(out.subarray(clock*FRAMES,(clock+1)*FRAMES));}
      rack.receiveCR([252]);
      return out;
    }};
}
const window=(pcm,step,bar=0)=>pcm.slice((bar*BAR+step*6)*FRAMES,(bar*BAR+step*6+6)*FRAMES);
const same=(a,b)=>a.length===b.length && a.every((v,i)=>Object.is(v,b[i]));
const roughness=pcm=>pcm.reduce((s,v,i)=>i?s+(v-pcm[i-1])**2:0,0);
const energy=pcm=>pcm.reduce((s,v)=>s+v*v,0);
const hitAt=(packets,step)=>packets.filter(h=>h.at===step*6).map(h=>h.p);
function isolated(packet){
  const r=new SimulatedRhythm(module,samples),out=new Float32Array(6*FRAMES);
  assert(r.receive(packet));r.render(out);return out;
}

// Baseline: nothing edited. Default tone sends the version 1 nine-byte packet.
const a=rig(),baseline=a.play(),baselinePackets=a.packets.map(h=>h.p);
assert.deepEqual(hitAt(a.packets,0),[hitPacket(0,KICK,96)]);
assert.equal(hitAt(a.packets,0)[0].length,9);
assert(same(window(baseline,0),window(baseline,4)),"both kicks start identical");
for(const step of [0,2,4])assert(energy(window(baseline,step))>1,"step "+(step+1)+" sounds");
assert.equal(energy(window(baseline,1)),0,"tails end inside their own step");

// 1. Base edit, nothing held: Rhythm Start (encoder 2, relative) moves the selected sound's Start.
// The finger pad selects the sound, as on the Rhythm; striking it is not part of the loop.
const b=rig();
b.rack.finger(1,0);b.rack.selectKitSound(KICK);
assert(b.rack.receiveCR([175,111,64+20]));
assert.deepEqual(b.rack.kitState().tone[KICK],[20,127]);
assert.equal(b.reports.at(-1),"Sound 1 · Start 20");
const base=b.play();
assert.deepEqual(hitAt(b.packets,0),[[240,125,67,66,88,0,KICK,96,1,20,247]]);
assert.deepEqual(hitAt(b.packets,4),hitAt(b.packets,0),"a base edit reaches every hit of that sound");
assert(!same(window(base,0),window(baseline,0)) && !same(window(base,4),window(baseline,4)));
assert(same(window(base,0),window(base,4)));
assert(same(window(base,2),window(baseline,2)),"the other lane is untouched by the kick's base edit");
// Start 20 skips floor(frames*20/128) frames; the voice then plays the sample as recorded.
const skip=Math.floor(samples[KICK].length*20/128);
assert(same(window(base,0).subarray(0,64),Float32Array.from(samples[KICK].slice(skip,skip+64),v=>Math.trunc(v*96/127)/32768)));

// 2. Two locks on one held hit: Start from the Rhythm, LP cutoff from FM-1 Kit page K2.
const c=rig();
assert.equal(c.rack.holdKitHit(1,KICK),false,"an empty step cannot be held");
assert(c.rack.holdKitHit(0,KICK));
assert(c.rack.receiveCR([175,111,64+30]));
assert(c.rack.receiveFM([175,120,64-60]));
assert.equal(c.reports.at(-1),"Step 1 · Sound 1 · LP cutoff lock 67");
c.rack.holdKitHit(null);
assert.equal(c.rack.kitState().tone,undefined,"a lock never changes the base sound");
const locked=c.play();
assert.deepEqual(hitAt(c.packets,0),[[240,125,67,66,88,0,KICK,96,1,30,2,67,247]]);
// The adjacent kick and the other lane emit and render exactly the baseline.
assert.deepEqual(c.packets.filter(h=>h.at!==0).map(h=>h.p),baselinePackets.slice(1));
assert(same(window(locked,4),window(baseline,4)),"adjacent hit byte-identical");
assert(same(window(locked,2),window(baseline,2)),"other lane byte-identical");
assert(!same(window(locked,0),window(baseline,0)));
// The locked hit is darker (cutoff) and different from the base edit: audibly distinct results.
const lockedHit=window(locked,0),startOnly=isolated([240,125,67,66,88,0,KICK,96,1,30,247]);
assert(roughness(lockedHit)<0.5*roughness(startOnly),"LP cutoff lock removes high-frequency energy");
assert(!same(lockedHit,window(base,0)));
assert(energy(lockedHit.map((v,i)=>v-window(base,0)[i]))>0.01*energy(window(base,0)),"lock and base edit differ audibly");

// 3. Clear just the cutoff lock: Start still applies, the hit and its neighbour stay put.
assert(c.rack.holdKitHit(0,KICK));
assert(c.rack.clearKitLock("cutoff"));assert.equal(c.rack.clearKitLock("cutoff"),false);
c.rack.holdKitHit(null);
const cleared=c.play();
assert.deepEqual(hitAt(c.packets,0),[[240,125,67,66,88,0,KICK,96,1,30,247]]);
assert(same(window(cleared,0),startOnly));
assert(same(window(cleared,4),window(baseline,4)));

// 4. Across a bar boundary with the hit still held: unlocked hits match baseline in both bars.
assert(c.rack.holdKitHit(0,KICK));
assert(c.rack.receiveFM([175,120,64-40]));    // relock cutoff while held, then keep holding
const twoBars=c.play(2),twoBase=a.play(2);
for(const bar of [0,1]){
  assert(same(window(twoBars,4,bar),window(twoBase,4,bar)),"adjacent hit, bar "+(bar+1));
  assert(same(window(twoBars,2,bar),window(twoBase,2,bar)),"other lane, bar "+(bar+1));
  assert.deepEqual(hitAt(c.packets,bar*16),[[240,125,67,66,88,0,KICK,96,1,30,2,87,247]]);
}
c.rack.holdKitHit(null);

// 5. With nothing held the same FM-1 knob edits the base sound, not the lock.
c.rack.selectKitSound(SNARE);
assert(c.rack.receiveFM([175,120,64-27]));
assert.deepEqual(c.rack.kitState().tone[SNARE],[0,100]);
const snareBase=c.play();
assert.deepEqual(hitAt(c.packets,2),[[240,125,67,66,88,0,SNARE,96,2,100,247]]);
assert(same(window(snareBase,4),window(baseline,4)));

// 6. Saved and reloaded: locks and base tone survive; old material loads unchanged.
const saved=c.rack.snapshot();
assert.deepEqual(saved[0].phrase.notes[0],{pitch:48,velocity:96,gate:1,start:30,cutoff:87});
const d=rig();d.rack.restore(saved);
assert.deepEqual(d.rack.snapshot(),saved);
assert.deepEqual(d.play().slice(),c.play().slice());
const legacy=a.rack.snapshot();
assert.equal(legacy[0].kit.tone,undefined);
assert.equal(validateSlots(structuredClone(legacy)).length,8);
const bad=structuredClone(saved);bad[0].phrase.notes[0].start=128;
assert.throws(()=>validateSlots(bad),/lock/);
const badTone=structuredClone(saved[0].kit);badTone.tone[1]=[0,128];
assert.throws(()=>checkKit(badTone),/kit/i);
assert.equal(hitPacket(0,0,96,{start:128}),null);

// 7. The renderer rejects malformed tone pairs instead of playing a wrong sound.
const r=new SimulatedRhythm(module,samples);
for(const p of [[240,125,67,66,88,0,0,96,3,10,247],[240,125,67,66,88,0,0,96,1,10,1,20,247],
  [240,125,67,66,88,0,0,96,1,247],[240,125,67,66,88,0,0,96,1,10,2,20,1,5,247]]){
  assert.equal(r.receive(p),false,"rejected "+p);
}
console.log("Kit base Start edit, two per-hit locks, clear one lock, bar boundary and save passed.");
