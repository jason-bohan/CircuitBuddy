import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {AudioRig} from "../../web/audio.js";
import {menus} from "../../web/menus.js";
import {defaultOrgan} from "../../web/organ.js";

const module=await WebAssembly.compile(readFileSync(new URL("../../web/organ.wasm",import.meta.url)));
const dsp=new WebAssembly.Instance(module).exports;
const rate=48000;
dsp.init(rate);
const stereo=new Float32Array(dsp.memory.buffer,dsp.render(0),256);
function take(frames) {
  const left=new Float32Array(frames), right=new Float32Array(frames);
  for(let i=0;i<frames;i+=128) {
    const n=Math.min(128,frames-i);
    dsp.render(n);
    left.set(stereo.subarray(0,n),i);right.set(stereo.subarray(128,128+n),i);
  }
  return {left,right};
}
function amplitude(signal,hz) {
  let a=0,b=0;
  for(let i=0;i<signal.length;++i) {
    const phase=2*Math.PI*i*hz/rate;
    a+=signal[i]*Math.cos(phase); b+=signal[i]*Math.sin(phase);
  }
  return 2*Math.hypot(a,b)/signal.length;
}
dsp.patch(0,0);dsp.key_on(1,69,127);take(rate/8);
const flute=take(rate/4).left;
assert.ok(amplitude(flute,440)>.04 && amplitude(flute,880)<.001);
dsp.patch(3,127);take(rate/8);
const full=take(rate/4);
assert.ok(amplitude(full.left,880)>.006,"held note acquired its 4-foot stop");
assert.ok(full.left.some((v,i)=>Math.abs(v-full.right[i])>.01),"rotor has a stereo image");
dsp.key_on(2,76,127);take(rate/8);
const dyad=take(rate/4).left;
assert.ok(amplitude(dyad,440)>.009 && amplitude(dyad,659.255)>.009);
dsp.key_off(1);take(rate/8);
const remaining=take(rate/4).left;
assert.ok(amplitude(remaining,440)<.001 && amplitude(remaining,659.255)>.009);
dsp.key_off(2);take(rate/8);
assert.ok(take(128).left.every(v=>v===0));
assert.ok(menus.engines.items.some(([name])=>name==="Organ"));
const rig=new AudioRig(),calls=[];
rig.organ={start:()=>{calls.push("organ on");return ()=>calls.push("organ off");}};
rig.jacquard={start:()=>{calls.push("wts on");return ()=>calls.push("wts off");}};
rig.engine="Organ";rig.note("key",60);rig.engine="WTS";rig.note("key",62);rig.release("key");
assert.deepEqual(calls,["organ on","organ off","wts on","wts off"]);
assert.deepEqual(rig.organPatch,defaultOrgan);
console.log("Organ WASM: held registrations, stereo rotor, independent chord notes and keyboard routing pass.");
