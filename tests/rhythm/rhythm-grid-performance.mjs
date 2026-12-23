import {strict as assert} from "node:assert";
import {readFileSync} from "node:fs";
import vm from "node:vm";
import {GridPerformance,BEAT_REPEAT_DIVISIONS,BEAT_REPEAT_PAD,REVERSER_DIVISIONS,REVERSER_PAD,VINYL_VARIANTS,VINYL_PAD,validStockGridLatch,DEFAULT_GRID_SLOTS,validGridSlots,gridFamilyDivisions,gridLatchSnapshot,gridLatchMatchesMap,gridPreset,gridLayoutKey} from "../../web/rhythm-grid-performance.js";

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

// Default pack's four tempo-related divisions. A changed choice restarts at
// full gain, and the actual worklet uses the new period, not just a lit pad.
send({cc:53,value:0});
for(const division of [1,2,4,8]){
  const frames=24000/division;
  send({performanceGater:true,gaterDivision:division});
  assert.deepEqual(render(1),[[.5],[-.5]],`division ${division} onset`);
  render(Math.floor(frames*.75));
  assert.deepEqual(render(1).flat().map(Math.abs),[0,0],`division ${division} silent interval`);
  render(Math.ceil(frames*.25)+64);
  assert.deepEqual(render(1),[[.5],[-.5]],`division ${division} next cycle`);
  send({performanceGater:false});
}

const rates=[];
const variants=new GridPerformance((active,division)=>rates.push(active?division:0));
variants.press(26); variants.press(28); // eighth, then thirty-second
assert.equal(variants.activePad,28);
variants.release(false,28);assert.equal(variants.activePad,26,"earlier held rate resumes");
variants.release(false,26);assert.equal(variants.active,false);
assert.deepEqual(rates.splice(0),[2,8,2,0]);
variants.press(25);variants.press(27);variants.release(false,25);
assert.equal(variants.activePad,27,"releasing the superseded hold must not cancel the active pad");
variants.release(false,27);assert.deepEqual(rates.splice(0),[1,4,0]);
variants.toggleLatch(); variants.press(26);variants.release(false,26);
assert.equal(variants.activePad,26);
variants.press(28);variants.release(true,28);assert.equal(variants.activePad,26,"cancellation restores latched rate");
variants.press(28);variants.release(false,28);assert.equal(variants.activePad,28,"only one Gater variant latches");
variants.press(28);assert.equal(variants.activePad,28);variants.release(false,28);assert.equal(variants.active,false);
assert.deepEqual(rates.splice(0),[2,8,2,8,0]);
variants.reset();assert.equal(variants.latch,false);

variants.toggleLatch();variants.press(26);variants.release(false,26);variants.press(28);
variants.toggleLatch(true);assert.equal(variants.active,false);
assert.deepEqual(rates.splice(0),[2,8,0],"latch off cancels all holds without briefly restoring the old rate");

// Exercise the actual controller -> worklet path, not just transition flags.
const sounding=new GridPerformance((active,division)=>send({performanceGater:active,gaterDivision:division}));
sounding.press(26);render(9000);
assert.deepEqual(render(1).flat().map(Math.abs),[0,0],"eighth-note hold has reached its gap");
sounding.press(28);assert.deepEqual(render(1),[[.5],[-.5]],"new faster hold restarts at full gain");
render(2250);assert.deepEqual(render(1).flat().map(Math.abs),[0,0],"faster hold has its own gap");
sounding.release(false,28);assert.deepEqual(render(1),[[.5],[-.5]],"restored slower hold restarts cleanly");
render(4500);assert.deepEqual(render(1),[[.5],[-.5]],"earlier period really resumed");
sounding.release(false,26);assert.deepEqual(render(1),[[.5],[-.5]],"last release restores dry");

// Both performance families own their own holds, latest variant and latch.
const repeatTransitions=[],gateTransitions=[];
const repeatPads=new GridPerformance((active,division)=>repeatTransitions.push(active?division:0),BEAT_REPEAT_DIVISIONS,BEAT_REPEAT_PAD);
const gatePads=new GridPerformance((active,division)=>gateTransitions.push(active?division:0));
for(const [pad,division] of Object.entries(BEAT_REPEAT_DIVISIONS)){
  repeatPads.press(+pad);repeatPads.release(false,+pad);
  assert.deepEqual(repeatTransitions.splice(0),[division,0]);
}
repeatPads.press(17);gatePads.press(26);repeatPads.press(22);
repeatPads.release(false,17);assert.equal(repeatPads.activePad,22);
assert.equal(gatePads.activePad,26);
repeatPads.release(false,22);assert(!repeatPads.active);assert.equal(gatePads.activePad,26);
assert.deepEqual(repeatTransitions.splice(0),[1,6,0]);
gatePads.release(false,26);assert.deepEqual(gateTransitions.splice(0),[2,0]);
repeatPads.toggleLatch();gatePads.toggleLatch();
repeatPads.press(21);repeatPads.release(false,21);gatePads.press(25);gatePads.release(false,25);
repeatPads.press(22);repeatPads.release(true,22);
assert.equal(repeatPads.activePad,21);assert.equal(gatePads.activePad,25);
repeatPads.toggleLatch(true);gatePads.toggleLatch(true);
assert(!repeatPads.active&&!gatePads.active);
assert.deepEqual(repeatTransitions,[3,6,3,0]);assert.deepEqual(gateTransitions,[1,0]);

// Stock reverser: release orders and cancellation do not touch the other family.
const reverseTransitions=[];
const reversePads=new GridPerformance((active,division)=>reverseTransitions.push(active?division:0),REVERSER_DIVISIONS,REVERSER_PAD);
reversePads.press(23);reversePads.press(24);reversePads.release(false,23);
assert.equal(reversePads.activePad,24);
reversePads.release(false,24);assert(!reversePads.active);
assert.deepEqual(reverseTransitions.splice(0),[1,4,0]);
reversePads.toggleLatch();reversePads.press(23);reversePads.release(false,23);
reversePads.press(24);reversePads.release(true,24);assert.equal(reversePads.activePad,23);
reversePads.toggleLatch(true);assert(!reversePads.active);
assert.deepEqual(reverseTransitions,[1,4,1,0]);

// The two stock Vinyl variants are a separate family: a held fallback and
// cancellation retain the prior latch without touching any other state.
const vinylTransitions=[];
const vinylPads=new GridPerformance((active,variant)=>vinylTransitions.push(active?variant:0),VINYL_VARIANTS,VINYL_PAD);
vinylPads.press(31);vinylPads.press(32);vinylPads.release(false,32);vinylPads.release(false,31);
assert.deepEqual(vinylTransitions.splice(0),[1,2,1,0]);
vinylPads.toggleLatch();vinylPads.press(31);vinylPads.release(false,31);
vinylPads.press(32);vinylPads.release(true,32);assert.equal(vinylPads.activePad,31);
vinylPads.press(32);vinylPads.release(false,32);vinylPads.press(32);vinylPads.release(false,32);
assert.deepEqual(vinylTransitions,[1,2,1,2,0]);
assert(!vinylPads.active);

// Stable project state is distinct from a temporary held variant.
assert(validStockGridLatch({version:1,enabled:true,pads:[17,24,27,29,32]}));
assert(validStockGridLatch({version:1,enabled:false,pads:[]}));
for(const invalid of [null,{}, {version:2,enabled:true,pads:[]},
  {version:1,enabled:false,pads:[17]}, {version:1,enabled:true,pads:[17,18]},
  {version:1,enabled:true,pads:[true]}, {version:1,enabled:true,pads:[16]},
  {version:1,enabled:true,pads:[32,32]}, {version:1,enabled:true,pads:["17"]}])
  assert(!validStockGridLatch(invalid));
const savedTransitions=[];
const savedRepeat=new GridPerformance((active,division)=>savedTransitions.push(active?division:0),BEAT_REPEAT_DIVISIONS,BEAT_REPEAT_PAD);
savedRepeat.restoreLatch(true,17);
savedRepeat.press(22);assert.equal(savedRepeat.latchedPad,17);
savedRepeat.cancelHolds();assert.equal(savedRepeat.activePad,17);
savedRepeat.restoreLatch(false,null);
assert.deepEqual(savedTransitions,[1,6,1,0]);

// A pack can move any supported variant or leave an empty performance slot.
const custom=[...DEFAULT_GRID_SLOTS];
custom[0]="gater:4";custom[1]="reverser:1";custom[2]=null;custom[3]="gater:2";
assert(validGridSlots(custom));assert.equal(gridPreset(custom[0]).label,"1/16");
assert.equal(gridPreset(custom[2]),null);
const mapped=gridFamilyDivisions(custom);
assert.equal(mapped[2][17],4);assert.equal(mapped[1][18],1);assert.equal(mapped[0][19],undefined);
const customLatch=gridLatchSnapshot(custom,true,[17,18]);
assert.equal(customLatch.version,2);assert.equal(customLatch.layout,gridLayoutKey(custom));
assert(validStockGridLatch(customLatch));assert(gridLatchMatchesMap(customLatch,custom));
assert(!validStockGridLatch({...customLatch,pads:[17,20]}));
assert(!validStockGridLatch({...customLatch,pads:[19]}));
assert(!gridLatchMatchesMap(customLatch,DEFAULT_GRID_SLOTS));
assert(!gridLatchMatchesMap({version:1,enabled:true,pads:[27]},custom));
assert.equal(gridLatchSnapshot(DEFAULT_GRID_SLOTS,true,[27]).version,1);
for(const badMap of [custom.slice(0,15),[...custom,"gater:4"],Array(16),Array(16).fill("constructor"),Array(16).fill("gater:99")])
  assert(!validGridSlots(badMap));

// Digitise's listening model reduces sample rate and quantises both channels
// independently. Other effects may coexist and project reset retires the hold.
const digitiser=new Processor();
const digitSend=data=>digitiser.port.onmessage({data});
function digitRender(left,right){
  const output=[new Float32Array(left.length),new Float32Array(right.length)];
  digitiser.process([[Float32Array.from(left),Float32Array.from(right)]],[output]);
  return output.map(channel=>Array.from(channel));
}
const ramp=Array.from({length:24},(_,i)=>i*.013+.021);
const right=ramp.map(x=>-.7*x);
digitSend({performanceDigitise:true});
const crushed=digitRender(ramp,right);
for(let i=0;i<ramp.length;i++){
  const head=Math.floor(i/6)*6;
  assert.equal(crushed[0][i],Math.round(ramp[head]*32)/32);
  assert.equal(crushed[1][i],Math.round(right[head]*32)/32);
}
digitSend({performanceGater:true,gaterDivision:8});
digitRender(Array(2500).fill(.4),Array(2500).fill(-.3));
assert.deepEqual(digitRender([.4],[-.3]).flat().map(Math.abs),[0,0]);
digitSend({performanceDigitise:false});
assert.deepEqual(digitRender([.4],[-.3]).flat().map(Math.abs),[0,0],"release Digitise without removing the Gater gap");
digitSend({performanceGater:false});
assert.equal(digitRender([.123],[-.234])[0][0],Math.fround(.123));
digitSend({performanceDigitise:true});
digitRender([.8],[-.7]);
digitSend({repeatHistoryReset:true});
assert.equal(digitRender([.123],[-.234])[0][0],Math.fround(.123),"project reset leaves dry, not a prior sample");
