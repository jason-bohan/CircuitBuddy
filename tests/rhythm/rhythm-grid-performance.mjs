import {strict as assert} from "node:assert";
import {readFileSync} from "node:fs";
import vm from "node:vm";
import {GridPerformance} from "../../web/rhythm-grid-performance.js";

let Processor;
vm.runInNewContext(readFileSync(new URL("../../web/rhythm-fx.js",import.meta.url),"utf8"),{
  sampleRate:48000,
  AudioWorkletProcessor:class {port={};},
  registerProcessor:(_,value)=>Processor=value,
});
const processor=new Processor();
const send=data=>processor.port.onmessage({data});
function render(frames,sample=.5){
  const input=[new Float32Array(frames).fill(sample),new Float32Array(frames).fill(-sample)];
  const output=[new Float32Array(frames),new Float32Array(frames)];
  processor.process([input],[output]);
  return output.map(x=>[...x]);
}
send({bpm:120}); // 6,000 frames per sixteenth at 48 kHz.
render(5000); // Activation deliberately out of phase with the running clock.
send({performanceGater:true});
assert.deepEqual(render(1),[[.5],[-.5]],"starts at full volume");
render(4000);
assert.deepEqual(render(1).flat().map(Math.abs),[0,0],"held pad gates the mix");
send({performanceGater:false});
assert.deepEqual(render(1),[[.5],[-.5]],"release is immediately dry");

send({cc:46,value:1});
send({performanceGater:true});
assert.deepEqual(render(1),[[.5],[-.5]],"Gater replaces rather than stacks on legacy filter");
render(4000);
send({cc:46,value:0});
send({cc:53,value:1});
assert.deepEqual(render(6).flat().map(Math.abs),Array(12).fill(0),"changing legacy choice while held does not cancel or restart Gater");
send({performanceGater:false});
const restored=render(6,.47).map(channel=>channel.at(-1));
assert.deepEqual(restored,[.46875,-.46875],"release restores the new legacy Digitiser selection");

const transitions=[];
const pad=new GridPerformance(active=>transitions.push(active));
pad.press();pad.release();
assert.deepEqual(transitions.splice(0),[true,false]);
pad.toggleLatch();pad.press();pad.release(true);
assert.equal(pad.active,false,"a cancelled press doesn't latch");
assert.deepEqual(transitions.splice(0),[true,false]);
pad.press();pad.release();assert(pad.active);
pad.press();assert(pad.active,"unlatch waits for release");
pad.release();assert(!pad.active);
assert.deepEqual(transitions.splice(0),[true,false]);
pad.press();pad.release();pad.toggleLatch();assert(!pad.active);
pad.toggleLatch();pad.press();pad.release();pad.reset();
assert(!pad.active&&!pad.latch);
assert.deepEqual(transitions,[true,false,true,false]);
console.log("Rhythm Grid FX: full-volume onset, held gate, restore dry or legacy, session latch and cancel");
