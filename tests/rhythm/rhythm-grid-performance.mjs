import {strict as assert} from "node:assert";
import {readFileSync} from "node:fs";
import vm from "node:vm";
import {GridTypeAudition,GridPerformance,BEAT_REPEAT_DIVISIONS,BEAT_REPEAT_PAD,REVERSER_DIVISIONS,REVERSER_PAD,VINYL_VARIANTS,VINYL_PAD,validStockGridLatch,DEFAULT_GRID_SLOTS,validGridSlots,gridFamilyDivisions,gridLatchSnapshot,gridLatchMatchesMap,gridPreset,gridLayoutKey} from "../../web/rhythm-grid-performance.js";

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

// Auto Filter is a custom-only family. Its triangle sweep is one bar,
// stereo channels are independent, and activation resets its local phase.
const filterMap=[...DEFAULT_GRID_SLOTS];
filterMap[0]="autofilter:1";
assert(validGridSlots(filterMap),"Auto Filter custom slot must be recognized");
assert(!DEFAULT_GRID_SLOTS.includes("autofilter:1"));
const makeFilter=()=>new Processor();
const filter=makeFilter();
const filterSend=data=>filter.port.onmessage({data});
function filterRender(p,left,right){
  const output=[new Float32Array(left.length),new Float32Array(right.length)];
  p.process([[Float32Array.from(left),Float32Array.from(right)]],[output]);
  return output;
}
const tone=(n,hz)=>Array.from({length:n},(_,i)=>.35*Math.sin(2*Math.PI*hz*i/48000));
const rms=(a,start,end)=>Math.sqrt(a.slice(start,end).reduce((sum,x)=>sum+x*x,0)/(end-start));
filterSend({bpm:120});
filterSend({performanceAutoFilter:true});
const filtered=filterRender(filter,tone(192000,4000),tone(192000,100));
const low=rms(filtered[0],1200,7200),high=rms(filtered[0],45000,51000);
assert(high>low*3 && high<.25 && low<.05, "low-pass sweeps high frequencies");
assert(Math.abs(rms(filtered[0],97200,103200)-low)<.003,"triangle repeats in one bar");
assert(Math.abs(rms(filtered[1],1200,7200)-.35/Math.sqrt(2))<.025,"low band is retained");
const isolated=makeFilter();
isolated.port.onmessage({data:{performanceAutoFilter:true}});
assert(filterRender(isolated,tone(4096,4000),Array(4096).fill(0))[1].every(x=>x===0),"no stereo bleed");
filterSend({performanceGater:true,gaterDivision:8});
filterRender(filter,Array(2500).fill(.4),Array(2500).fill(.3));
assert.deepEqual(filterRender(filter,[.4],[.3]).map(x=>Math.abs(x[0])),[0,0]);
filterSend({performanceAutoFilter:false});
assert.deepEqual(filterRender(filter,[.4],[.3]).map(x=>Math.abs(x[0])),[0,0],"filter release leaves Gater gap");
filterSend({performanceGater:false});
assert.equal(filterRender(filter,[.123],[-.234])[0][0],Math.fround(.123));
filterSend({performanceAutoFilter:true});
const restarted=filterRender(filter,tone(7200,4000),tone(7200,100));
assert.deepEqual(restarted[0],filtered[0].slice(0,7200),"activation resets phase and filter state");
filterSend({repeatHistoryReset:true});
assert.equal(filterRender(filter,[.123],[-.234])[0][0],Math.fround(.123),"project reset is dry");
const seven=["repeat:1","reverser:1","gater:4","phaser:1","vinyl:2","digitise:1","autofilter:1",...Array(9).fill(null)];
assert(validStockGridLatch(gridLatchSnapshot(seven,true,[17,18,19,20,21,22,23])));
assert(!validStockGridLatch(gridLatchSnapshot(seven,true,[17,18,19,20,21,22,23,24])));
const slower=makeFilter();
slower.port.onmessage({data:{bpm:90}});
slower.port.onmessage({data:{performanceAutoFilter:true}});
const slowOut=filterRender(slower,tone(136000,4000),tone(136000,100))[0];
assert(rms(slowOut,60000,66000)>rms(slowOut,1200,7200)*3);
assert(Math.abs(rms(slowOut,129200,135200)-rms(slowOut,1200,7200))<.003,"period tracks 90 BPM");

// A temporary rate edit belongs to the active pad, not the family or pack.
// Returning to a still-held pad restores its own prior temporary rate.
const rateTransitions=[],ratePad=new GridPerformance((active,division)=>rateTransitions.push([active,division]),{25:1,26:2},25);
ratePad.press(25);
ratePad.editDivision(25,6);
ratePad.press(26);
ratePad.release(false,26);
assert.equal(ratePad.activeDivision,6);
ratePad.release(false,25);
ratePad.press(25);
assert.equal(ratePad.activeDivision,1,"new performance restores preset");
ratePad.toggleLatch();
ratePad.release(false,25);
ratePad.press(25);
ratePad.editDivision(25,3);
ratePad.release(false,25);
assert.equal(ratePad.latchedPad,25,"editing the held latched patch does not unlatch it");
assert.equal(ratePad.activeDivision,3);
ratePad.press(25);ratePad.release(false,25);
assert.equal(ratePad.activePad,null,"subsequent unedited press unlatches");
ratePad.press(25);assert.equal(ratePad.activeDivision,1);
assert(rateTransitions.some(([active,division])=>active&&division===6));
ratePad.reset();
const triplet=new Processor();
triplet.port.onmessage({data:{bpm:120}});
triplet.port.onmessage({data:{performanceGater:true,gaterDivision:6}});
const gates=filterRender(triplet,Array(12000).fill(.5),Array(12000).fill(-.5))[0];
assert.equal(gates[2500],0);
assert(gates[4100]>.4);
assert.equal(gates[6600],0);
assert(gates[8100]>.4);
for(const [division,length] of [[1.5,16000],[12,2000]]){
  const altered=new Processor();
  altered.port.onmessage({data:{bpm:120}});
  const source=Array.from({length:24000},(_,i)=>.4*Math.sin(i*.073)+i/100000);
  const stereo=source.map(x=>-.5*x);
  filterRender(altered,source,stereo);
  altered.port.onmessage({data:{performanceBeatRepeat:true,repeatDivision:division}});
  const wet=filterRender(altered,Array(length*2).fill(0),Array(length*2).fill(0));
  for(let i=0;i<length*2;i++){
    const at=source.length-length+i%length;
    assert.equal(wet[0][i],Math.fround(source[at]));
    assert.equal(wet[1][i],Math.fround(stereo[at]));
  }
}

// Mix is per held/latched pad, with the source preset restored on retirement.
const mixChanges=[];
const mixPads=new GridPerformance(()=>{}, {17:1,19:4},17,{
  mix:{default:100,min:0,max:100}
},params=>mixChanges.push(params.mix));
mixPads.toggleLatch();
mixPads.press(17);
mixPads.editParameter(17,"mix",25);
mixPads.release(false,17);
assert.equal(mixPads.activeParameters.mix,25);
mixPads.press(19);
assert.equal(mixPads.activeParameters.mix,100);
mixPads.editParameter(19,"mix",50);
mixPads.release(true,19);
assert.equal(mixPads.activeParameters.mix,25);
mixPads.editParameter(19,"mix",99);
assert.equal(mixPads.activeParameters.mix,25,"stale pad cannot edit the current one");
mixPads.press(17);mixPads.editParameter(17,"mix",75);mixPads.release(false,17);
assert.equal(mixPads.latchedPad,17);
mixPads.press(17);mixPads.release(false,17);
assert.equal(mixPads.activePad,null);
assert.equal(mixPads.activeParameters.mix,100);
assert.deepEqual(mixChanges,[25,100,50,25,75,100]);
mixPads.press(17);mixPads.editParameter(17,"mix",60);
mixPads.restoreLatch(true,17);
assert.equal(mixPads.activeParameters.mix,100,"load uses preset defaults");

// Changing wet/dry must not recapture or shift the frozen stereo segment.
const wetDry=new Processor();
wetDry.port.onmessage({data:{bpm:120}});
const frozen=Array.from({length:6000},(_,i)=>.25*Math.sin(i*.043)+.08);
const frozenR=frozen.map(x=>-.6*x);
filterRender(wetDry,frozen,frozenR);
wetDry.port.onmessage({data:{performanceBeatRepeat:true,repeatDivision:4}});
const dryL=Array(500).fill(.5),dryR=Array(500).fill(-.2);
for(const [mix,offset] of [[100,0],[50,500],[0,1000],[100,1500]]){
  wetDry.port.onmessage({data:{repeatMix:mix}});
  const wet=filterRender(wetDry,dryL,dryR);
  for(let i=0;i<500;i++){
    const n=i+offset,amount=mix/100;
    assert(Math.abs(wet[0][i]-(Math.fround(dryL[i])*(1-amount)+Math.fround(frozen[n])*amount))<1e-6);
    assert(Math.abs(wet[1][i]-(Math.fround(dryR[i])*(1-amount)+Math.fround(frozenR[n])*amount))<1e-6);
  }
}
for(const [division,length] of [[2,12000],[8,3000]]){
  const reversed=new Processor();
  reversed.port.onmessage({data:{bpm:120}});
  const src=Array.from({length:24000},(_,i)=>.4*Math.sin(i*.073)+i/100000);
  const right=src.map(x=>-.5*x);
  filterRender(reversed,src,right);
  reversed.port.onmessage({data:{performanceReverser:true,reverserDivision:division}});
  const input=Array.from({length},(_,i)=>i/length*.4);
  const next=filterRender(reversed,input,input.map(x=>-x));
  for(let i=0;i<length;i++){
    assert.equal(next[0][i],Math.fround(src[src.length-1-i]));
    assert.equal(next[1][i],Math.fround(right[right.length-1-i]));
  }
  const following=filterRender(reversed,Array(length).fill(0),Array(length).fill(0));
  for(let i=0;i<length;i++)assert.equal(following[0][i],Math.fround(input[length-1-i]));
}

// Independent Digitise controls: sample reduction does not quantise and
// bitcrush does not repeat samples when the corresponding other knob is off.
const digi=new Processor();
digi.port.onmessage({data:{performanceDigitise:true}});
const digitInput=Array.from({length:44},(_,i)=>.26+i*.01);
const digitRight=digitInput.map(x=>-x*.65);
function digiParams(sampleReduction,bitcrush){
  digi.port.onmessage({data:{digitiseParameters:{sampleReduction,bitcrush}}});
  return filterRender(digi,digitInput,digitRight);
}
const bypass=digiParams(0,0);
assert.deepEqual(bypass[0],Float32Array.from(digitInput));
assert.deepEqual(bypass[1],Float32Array.from(digitRight));
const rateOnly=digiParams(100,0);
for(let i=0;i<digitInput.length;i++){
  const n=Math.floor(i/11)*11;
  assert.equal(rateOnly[0][i],Math.fround(digitInput[n]));
  assert.equal(rateOnly[1][i],Math.fround(digitRight[n]));
}
const crushOnly=digiParams(0,100);
for(let i=0;i<digitInput.length;i++){
  assert.equal(crushOnly[0][i],Math.round(Math.fround(digitInput[i])*2)/2);
  assert.equal(crushOnly[1][i],Math.round(Math.fround(digitRight[i])*2)/2);
}
const defaultDigi=digiParams(50,50);
for(let i=0;i<digitInput.length;i++){
  const at=Math.floor(i/6)*6;
  assert.equal(defaultDigi[0][i],Math.round(Math.fround(digitInput[at])*32)/32);
}
digiParams(0,0);
digi.port.onmessage({data:{repeatHistoryReset:true}});
digi.port.onmessage({data:{performanceDigitise:true}});
const resetDigi=filterRender(digi,digitInput,digitRight);
assert.deepEqual(resetDigi[0],defaultDigi[0]);

// Auto Filter static type and resonance, then tempo-related shapes.
const defaultAuto={rate:4,shape:0,depth:40,type:0,frequency:80,resonance:63};
function autoWith(params,left,right){
  const p=new Processor();
  p.port.onmessage({data:{bpm:120}});
  p.port.onmessage({data:{performanceAutoFilter:true}});
  p.port.onmessage({data:{autoFilterParameters:{...defaultAuto,...params}}});
  return filterRender(p,left,right);
}
const lows=tone(24000,100),highs=tone(24000,6000);
const lowPass=autoWith({depth:0},lows,highs);
const highPass=autoWith({depth:0,type:2},lows,highs);
assert(rms(lowPass[0],2000,22000)>rms(highPass[0],2000,22000)*10);
assert(rms(highPass[1],2000,22000)>rms(lowPass[1],2000,22000)*5);
const center=tone(24000,1975);
const band=autoWith({depth:0,type:1},center,lows);
assert(rms(band[0],2000,22000)>rms(band[1],2000,22000)*5);
const resonant=autoWith({depth:0,type:1,resonance:100},center,lows);
assert(rms(resonant[0],2000,22000)>rms(band[0],2000,22000)*3);
const cutoffLow=autoWith({depth:0,frequency:30},center,center);
assert(rms(cutoffLow[0],2000,22000)<rms(lowPass[0],2000,22000)*.04);
const square=autoWith({shape:1,rate:3},tone(96000,4000),tone(96000,4000))[0];
assert(rms(square,26000,40000)>rms(square,2000,16000)*4);
assert(Math.abs(rms(square,50000,64000)-rms(square,2000,16000))<.005,"half-bar square period");
const rampUp=autoWith({shape:2},tone(96000,4000),tone(96000,4000))[0];
const rampDown=autoWith({shape:3},tone(96000,4000),tone(96000,4000))[0];
assert(rms(rampUp,80000,90000)>rms(rampUp,2000,12000)*3);
assert(rms(rampDown,2000,12000)>rms(rampDown,80000,90000)*3);
const worst=autoWith({shape:1,rate:0,depth:100,frequency:100,resonance:100,type:2},tone(96000,6000),tone(96000,8000));
assert(worst.every(channel=>channel.every(x=>Number.isFinite(x)&&Math.abs(x)<4)));

// Phaser light/heavy own different per-variant defaults, including when
// returning to a held variant whose temporary settings differ.
const phaserParamPads=new GridPerformance(()=>{}, {29:1,30:2},29,{
  depth:{default:v=>v===2?80:45,min:0,max:100}
});
phaserParamPads.press(29);assert.equal(phaserParamPads.activeParameters.depth,45);
phaserParamPads.editParameter(29,"depth",0);
phaserParamPads.press(30);assert.equal(phaserParamPads.activeParameters.depth,80);
phaserParamPads.release(false,30);assert.equal(phaserParamPads.activeParameters.depth,0);
phaserParamPads.release(false,29);phaserParamPads.press(29);assert.equal(phaserParamPads.activeParameters.depth,45);

function phaseWith(params,variant=1){
  const p=new Processor();
  p.port.onmessage({data:{bpm:120}});
  p.port.onmessage({data:{performancePhaser:true,phaserVariant:variant}});
  p.port.onmessage({data:{phaserParameters:{rate:3,depth:45,feedback:0,centre:60,...params}}});
  return filterRender(p,tone(96000,1700),Array(96000).fill(0));
}
const noSweep=phaseWith({depth:0}),swept=phaseWith({});
assert(Math.abs(rms(noSweep[0],4000,8000)-rms(noSweep[0],20000,24000))<.001);
assert(Math.abs(rms(swept[0],4000,8000)-rms(swept[0],20000,24000))>.004);
assert(swept[1].every(x=>x===0),"independent stereo");
const slowPhase=phaseWith({rate:4})[0],fastPhase=phaseWith({rate:2})[0];
assert(Math.abs(rms(fastPhase,4000,8000)-rms(fastPhase,28000,32000))<.002);
assert(Math.abs(rms(slowPhase,4000,8000)-rms(slowPhase,28000,32000))>.004);
const centerShift=phaseWith({depth:0,centre:20})[0],resonantPhase=phaseWith({depth:0,feedback:100})[0];
assert(Math.abs(rms(centerShift,4000,8000)-rms(noSweep[0],4000,8000))>.01);
assert(Math.abs(rms(resonantPhase,4000,8000)-rms(noSweep[0],4000,8000))>.01);
assert(phaseWith({depth:100,centre:100,feedback:100},2).every(channel=>channel.every(x=>Number.isFinite(x)&&Math.abs(x)<4)));

// Vinyl parameter isolation: zero additive noise really is silent, each noise
// generator has its own measured signature, and filtering/wobble are independent.
function vinylWith(params,left,right,variant=1){
  const p=new Processor();
  p.port.onmessage({data:{performanceVinyl:true,vinylVariant:variant}});
  p.port.onmessage({data:{vinylParameters:{wobble:0,crackle:0,hiss:0,filter:0,...params}}});
  return filterRender(p,left,right);
}
const silence=Array(96000).fill(0);
const vinylQuiet=vinylWith({},silence,silence);
assert(vinylQuiet.every(channel=>channel.every(x=>x===0)));
const vinylHiss=vinylWith({hiss:100},silence,silence);
assert(rms(vinylHiss[0],0,96000)>.004);
assert.notDeepEqual(vinylHiss[0],vinylHiss[1],"hiss stays stereo");
assert(Math.max(...vinylHiss[0].slice(0,10000))<.012);
const vinylCrackleOnly=vinylWith({crackle:100},silence,silence);
assert(vinylCrackleOnly[0].filter(x=>Math.abs(x)>.025).length>10);
assert(vinylCrackleOnly[0].filter(x=>Math.abs(x)<.000001).length>80000);
const vinylFullTone=vinylWith({},tone(96000,60),tone(96000,10000));
const vinylNarrowTone=vinylWith({filter:100},tone(96000,60),tone(96000,10000));
assert(rms(vinylNarrowTone[0],10000,90000)<rms(vinylFullTone[0],10000,90000)*.6);
assert(rms(vinylNarrowTone[1],10000,90000)<rms(vinylFullTone[1],10000,90000)*.4);
const vinylNoWow=vinylWith({},tone(96000,750),silence)[0];
const vinylWow=vinylWith({wobble:100},tone(96000,750),silence)[0];
function crossingIntervals(samples){
  const cross=[];
  for(let i=4000;i<samples.length;i++)if(samples[i]>=0&&samples[i-1]<0)
    cross.push(i-1-samples[i-1]/(samples[i]-samples[i-1]));
  return cross.slice(1).map((x,i)=>x-cross[i]);
}
const noWowIntervals=crossingIntervals(vinylNoWow),wowIntervals=crossingIntervals(vinylWow);
assert(Math.max(...noWowIntervals)-Math.min(...noWowIntervals)<.02);
assert(Math.max(...wowIntervals)-Math.min(...wowIntervals)>1);

// Edit mode keeps an explicit pack draft, not a new project latch or a
// transient override. Each pad retains its own edited defaults.
const draftFamily=new GridPerformance(()=>{}, {19:4,20:8},19,{mix:{default:100,min:0,max:100}});
draftFamily.press(19);
draftFamily.editDivision(19,2,true);
draftFamily.editParameter(19,"mix",45,true);
draftFamily.release(false,19);
draftFamily.press(20);
assert.equal(draftFamily.activeDivision,8);
assert.equal(draftFamily.activeParameters.mix,100);
draftFamily.release(false,20);
draftFamily.press(19);
assert.equal(draftFamily.activeDivision,2);
assert.equal(draftFamily.activeParameters.mix,45);
draftFamily.editDivision(19,1);
draftFamily.editParameter(19,"mix",0);
draftFamily.release(false,19);
draftFamily.press(19);
assert.equal(draftFamily.activeDivision,2);
assert.equal(draftFamily.activeParameters.mix,45);
const draft=draftFamily.packEditSnapshot();
assert.deepEqual(draft,{"19":{division:2,params:{mix:45}}});
draftFamily.reset();
draftFamily.restoreLatch(true,19);
assert.equal(draftFamily.activeParameters.mix,45);
assert.equal(draftFamily.activeDivision,2);
const restoredDraft=new GridPerformance(()=>{}, {19:4,20:8},19,{mix:{default:100,min:0,max:100}});
assert(restoredDraft.validPackEdit(19,draft["19"],[1,2,4,8]));
assert(!restoredDraft.validPackEdit(19,{division:77},[1,2,4,8]));
assert(!restoredDraft.validPackEdit(20,{params:{mix:101}},[1,2,4,8]));
assert(!restoredDraft.validPackEdit(19,{params:{foo:1}},[1,2,4,8]));
assert(!restoredDraft.validPackEdit(22,draft["19"],[1,2,4,8]));
restoredDraft.restorePackEdits(draft);
restoredDraft.press(19);
assert.equal(restoredDraft.activeDivision,2);
assert.equal(restoredDraft.activeParameters.mix,45);

// Macro 2 auditions only a free family. Old latches survive, momentary
// source is replaced, and the temporary mapping disappears on release.
{
  const audio=[];
  const families=gridFamilyDivisions(DEFAULT_GRID_SLOTS).map((divisions,i)=>i===0?
    new GridPerformance((active,rate)=>audio.push([active,rate]),divisions,19,
      {mix:{min:0,max:100,default:100}},params=>audio.push(params.mix)):
    new GridPerformance(()=>{},divisions));
  const audition=new GridTypeAudition(families),repeat=families[0];
  repeat.press(19);
  repeat.editDivision(19,2);
  repeat.editParameter(19,"mix",90);
  assert(audition.choose(0,19,1));
  families[1].editDivision(19,4);
  assert(audition.choose(1,19,2));
  assert(audition.choose(2,19,0));
  assert.equal(repeat.activeDivision,2);
  assert.equal(repeat.activeParameters.mix,90);
  assert.deepEqual(audio.slice(-2),[[true,2],90]);
  assert.deepEqual(repeat.packEditSnapshot(),{});
  repeat.release(false,19);
  repeat.press(19);
  assert.equal(repeat.activeDivision,4);
  assert.equal(repeat.activeParameters.mix,100);
}

const auditionFamilies=gridFamilyDivisions(DEFAULT_GRID_SLOTS).map(divisions=>new GridPerformance(()=>{},divisions));
const auditor=new GridTypeAudition(auditionFamilies);
const sourceFamily=auditionFamilies[0],targetFamily=auditionFamilies[1],busyFamily=auditionFamilies[2];
busyFamily.restoreLatch(true,27);
sourceFamily.press(19);
assert(!auditor.available(0,19).includes(2));
assert.equal(auditor.choose(0,19,2),false);
assert.equal(sourceFamily.activePad,19);
assert(auditor.choose(0,19,1));
assert(!sourceFamily.active);
assert.equal(targetFamily.activePad,19);
assert.equal(targetFamily.activeDivision,1);
assert(auditor.choose(1,19,0));
assert.equal(sourceFamily.activePad,19);
assert(!targetFamily.active);
assert(!Object.hasOwn(targetFamily.divisions,19));
sourceFamily.release(false,19);
sourceFamily.restoreLatch(true,19);
sourceFamily.press(19);
assert(auditor.choose(0,19,5));
assert.equal(sourceFamily.latchedPad,19);
assert.equal(auditionFamilies[5].activePad,19);
assert(auditor.choose(5,19,6));
assert(!auditionFamilies[5].active);
assert.equal(auditionFamilies[6].activePad,19);
auditor.finish(false);
assert.equal(sourceFamily.latchedPad,19);
assert.equal(busyFamily.latchedPad,27);
assert(auditionFamilies.every((f,index)=>index===0||!Object.hasOwn(f.divisions,19)));
assert.equal(auditionFamilies[6].latchedPad,null);
sourceFamily.press(19);
auditor.choose(0,19,1);
auditor.choose(1,19,0);
sourceFamily.release(false,19);
assert.equal(sourceFamily.latchedPad,19,"reverting edited held patch must not remove original latch");

// Edit-mode reassignment is allowed only on a physically held unlatched
// source pad and an inactive target. Other pads/latches remain untouched.
const editFamilies=gridFamilyDivisions(DEFAULT_GRID_SLOTS).map(divisions=>new GridPerformance(()=>{},divisions));
const typeEdit=new GridTypeAudition(editFamilies);
const editRepeat=editFamilies[0],editGater=editFamilies[2];
editRepeat.restorePackEdits({17:{division:2},19:{division:8}});
editRepeat.restoreLatch(true,17);
editRepeat.press(17);
assert.equal(typeEdit.commitHeld(0,17,2),false);
editRepeat.release(true,17);
editRepeat.press(19);
editGater.restoreLatch(true,27);
assert.equal(typeEdit.commitHeld(0,19,2),false);
editGater.restoreLatch(true,null);
assert(typeEdit.commitHeld(0,19,2));
assert.equal(editRepeat.latchedPad,17);
assert.equal(editRepeat.activePad,17);
assert.equal(editRepeat.packEdits.get(17).division,2);
assert(!editRepeat.packEdits.has(19));
assert(!Object.hasOwn(editRepeat.divisions,19));
assert.equal(editGater.activePad,19);
assert.equal(editGater.activeDivision,4);
editGater.release(false,19);
assert.equal(editGater.latchedPad,19);
