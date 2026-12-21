import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";

let Processor;
class AudioWorkletProcessor {
  constructor(){
    this.messages=[];
    this.port={postMessage:(message,transfer)=>this.messages.push(structuredClone(message,{transfer}))};
  }
}
runInNewContext(readFileSync(new URL("../../web/rhythm-resample-worklet.js",import.meta.url),"utf8"),{
  AudioWorkletProcessor, sampleRate:48000,
  registerProcessor(name,implementation){
    assert.equal(name,"rhythm-resample");
    Processor=implementation;
  },
});
const tap=new Processor({processorOptions:{maxFrames:5}});
const out=new Float32Array(4);
assert.equal(tap.process([[Float32Array.of(.25,.5,.75,1),Float32Array.of(-.25,-.5,-.75,-1)]],[[out]]),true);
assert.equal(tap.messages.length,0);
assert.equal(tap.process([[Float32Array.of(.125,.25,.5,.75)]],[[out]]),false);
assert.deepEqual([...out],[0,0,0,0],"the master tap must never duplicate audible output");
const [final]=tap.messages;
assert.equal(final.frames,5,"the last render quantum must be clipped to the frame cap");
assert.equal(final.peak,1);
assert.deepEqual([...final.channels[0]],[.25,.5,.75,1,.125]);
assert.deepEqual([...final.channels[1]],[-.25,-.5,-.75,-1,.125],"stereo preserved; mono mirrored");
tap.port.onmessage();
assert.equal(tap.messages.length,1,"manual stop after an automatic stop cannot deliver twice");
const silence=new Processor({processorOptions:{maxFrames:8}});
assert.equal(silence.process([[]],[[out]]),true);
silence.port.onmessage();
assert.equal(silence.messages[0].frames,4);
assert.equal(silence.messages[0].peak,0);
assert.equal(silence.process([[]],[[out]]),false);
console.log("Rhythm resample frame cap, stereo, silent output and stop passed");

const metered=new Processor({processorOptions:{maxFrames:10000,meter:true}});
const quiet=new Float32Array(128).fill(.125),right=quiet.slice();
right[7]=-1; // One clipped transient, on the right only.
const silentOutput=new Float32Array(128);
for(let block=0;block<38;block++){
  metered.process([[quiet,block===0?right:quiet]],[[silentOutput]]);
  const expected=block<18?0:block<37?1:2;
  assert.equal(metered.messages.length,expected,"peak traffic is bounded to about 20 Hz");
}
assert.deepEqual(metered.messages,[{type:"level",peak:1},{type:"level",peak:.125}]);
metered.port.onmessage();
assert.equal(metered.messages[2].frames,38*128);
assert.equal(metered.messages[2].channels[1][7],-1,"metering does not alter PCM");
assert.ok(silentOutput.every(value=>value===0),"metering is not live monitoring");

const tracked=new Processor({processorOptions:{maxFrames:5000,progress:true}});
for(let block=0;block<39;block++)tracked.process([[quiet,right]],[[silentOutput]]);
assert.deepEqual(tracked.messages,[
  {type:"progress",frames:2432},
  {type:"progress",frames:4864},
]);
assert.equal(tracked.process([[quiet,right]],[[silentOutput]]),false);
assert.equal(tracked.messages.at(-1).frames,5000);
assert.equal(tracked.messages.at(-1).channels[1][7],-1);
assert.ok(silentOutput.every(value=>value===0));
const both=new Processor({processorOptions:{maxFrames:5000,meter:true,progress:true}});
for(let block=0;block<19;block++)both.process([[quiet,right]],[[silentOutput]]);
assert.deepEqual(both.messages,[{type:"level",peak:1,frames:2432}],"one message carries both external metrics");
both.port.onmessage();
assert.equal(both.messages.at(-1).frames,2432);
assert.equal(both.process([[quiet,right]],[[silentOutput]]),false);

const {rhythmResampleWav}=await import("../../web/rhythm-resample.js");
const channels=[Float32Array.of(.75,1,-1,.4),Float32Array.of(-.25,1,-1,-.4)];
const clip={length:4,duration:4/48000,sampleRate:48000,numberOfChannels:2,
  getChannelData:i=>channels[i]};
const wav=await rhythmResampleWav(clip),view=new DataView(wav.buffer);
assert.equal(view.getUint16(22,true),1);
assert.equal(view.getUint32(24,true),48000);
assert.equal(view.getUint16(34,true),16);
assert.equal(view.getUint32(40,true),8);
assert.deepEqual([44,46,48,50].map(i=>view.getInt16(i,true)),[8192,32767,-32768,0]);
assert.deepEqual([...channels[0]], [.75,1,-1,Math.fround(.4)],"export does not change the stereo slot");
const trimmedWav=await rhythmResampleWav(clip,1,3),trimmedView=new DataView(trimmedWav.buffer);
assert.equal(trimmedView.getUint32(40,true),4);
assert.deepEqual([44,46].map(i=>trimmedView.getInt16(i,true)),[32767,-32768]);
for(const [start,end] of [[0,0],[-1,3],[1,5],[.5,3]])
  await assert.rejects(()=>rhythmResampleWav(clip,start,end),/valid trim/);
await assert.rejects(()=>rhythmResampleWav(null),/valid resample/);
console.log("WAV export mono fold, PCM16 limits, frame count and source integrity passed");

const {fixedResampleSeconds,startRhythmResample}=await import("../../web/rhythm-resample.js");
assert.deepEqual([8,16,32,64].map(steps=>fixedResampleSeconds(steps,120)),[1,2,4,8]);
assert.deepEqual([8,16,32,64].map(steps=>fixedResampleSeconds(steps,60)),[2,4,8,null]);
assert.equal(fixedResampleSeconds(24,120),null);
assert.equal(fixedResampleSeconds(8,0),null);
assert.equal(fixedResampleSeconds(8,Infinity),null);
let capturedFrames;
globalThis.AudioWorkletNode=class {
  constructor(_ctx,_name,options){capturedFrames=options.processorOptions.maxFrames;this.port={close(){}};}
  connect(){}
  disconnect(){}
};
const fakeCtx={sampleRate:44100},tapSource={connect(){},disconnect(){}};
const take=startRhythmResample(fakeCtx,tapSource,()=>{},undefined,undefined,1.5);
assert.equal(capturedFrames,66150,"the frame cap is calculated on the audio clock");
take.cancel();
assert.throws(()=>startRhythmResample(fakeCtx,tapSource,()=>{},undefined,undefined,8.01),/duration/i);
delete globalThis.AudioWorkletNode;
