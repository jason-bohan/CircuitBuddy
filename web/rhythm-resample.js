import {rhythmPhraseWave} from "./take-save.js";

export const resampleSeconds=8;
export const sampleRecThreshold=10**(-54/20);
const sampleRecArmSeconds=30;
export const fixedResampleSteps=Object.freeze([8,16,32,64]);
export function fixedResampleSeconds(steps,bpm){
  if(!fixedResampleSteps.includes(steps)||!Number.isFinite(bpm)||bpm<=0)return null;
  const seconds=15*steps/bpm; // Four sixteenth-note steps per quarter-note beat.
  return seconds<=resampleSeconds?seconds:null;
}
// This digital pad only changes the completed clip, never the device's
// analog input or the raw meter. It cannot undo clipping before the browser.
const sampleRecPadGain=10**(-12/20);
export function attenuateSampleRecInput(clip){
  for(let channel=0;channel<clip.numberOfChannels;channel++){
    const samples=clip.getChannelData(channel);
    for(let frame=0;frame<samples.length;frame++)samples[frame]*=sampleRecPadGain;
  }
}
const modules=new WeakMap();

export async function prepareRhythmResample(ctx){
  let ready=modules.get(ctx);
  if(!ready){
    ready=ctx.audioWorklet.addModule("./rhythm-resample-worklet.js").catch(error=>{
      modules.delete(ctx);throw error;
    });
    modules.set(ctx,ready);
  }
  await ready;
}

export function startRhythmResample(ctx,master,onComplete,onLevel,onProgress,seconds=resampleSeconds,{threshold=false,onStarted}={}){
  if(!Number.isFinite(seconds)||seconds<=0||seconds>resampleSeconds)
    throw new RangeError("Invalid sample recording duration");
  const maxFrames=Math.max(1,Math.round(seconds*ctx.sampleRate));
  const node=new AudioWorkletNode(ctx,"rhythm-resample",{
    channelCount:2,channelCountMode:"explicit",
    outputChannelCount:[1],processorOptions:{maxFrames,meter:!!onLevel,progress:!!onProgress,threshold:threshold?sampleRecThreshold:0},
  });
  let open=true,timeout,waiting=threshold;
  function dispose(){
    if(!open)return false;
    open=false;
    clearTimeout(timeout);
    master.disconnect(node);node.disconnect();node.port.close();
    return true;
  }
  function failed(){
    if(dispose())onComplete(null,"Resample interrupted · slot unchanged");
  }
  node.port.onmessage=({data})=>{
    if(!open)return;
    if(data.type==="started"){
      if(waiting){
        waiting=false;clearTimeout(timeout);timeout=setTimeout(failed,(seconds+4)*1000);
        onStarted?.();
      }
      return;
    }
    if(data.type==="level"||data.type==="progress"){
      if(data.type==="level")onLevel?.(data.peak);
      if(data.frames!==undefined)onProgress?.(data.frames,maxFrames);
      return;
    }
    const {frames,channels,peak}=data;
    if(!dispose())return;
    if(!frames||!(peak>0.00001)){onComplete(null,"No audio captured · slot unchanged");return;}
    const clip=ctx.createBuffer(2,frames,ctx.sampleRate);
    channels.forEach((channel,i)=>clip.copyToChannel(channel.subarray(0,frames),i));
    onComplete(clip);
  };
  node.onprocessorerror=failed;
  master.connect(node);
  node.connect(ctx.destination); // Keeps the tap pulling; its output is silent.
  timeout=waiting?setTimeout(()=>{
    if(dispose())onComplete(null,"No input crossed the threshold · slot unchanged");
  },sampleRecArmSeconds*1000):setTimeout(failed,(seconds+4)*1000);
  return {stop:()=>{if(open)node.port.postMessage("stop");},cancel:dispose};
}

// Keep the original stereo capture for audition; only the exported copy is
// downmixed. Components accepts mono 48 kHz, signed 16-bit WAV.
export async function rhythmResampleWav(clip,start=0,end=clip?.length){
  if(!clip?.length||clip.duration>resampleSeconds||
     (clip.numberOfChannels!==1&&clip.numberOfChannels!==2))throw Error("No valid resample to export.");
  if(!Number.isInteger(start)||!Number.isInteger(end)||start<0||end>clip.length||end<=start)
    throw Error("No valid trim to export.");
  const rate=48000;
  if(clip.sampleRate===rate)
    return rhythmPhraseWave(Array.from({length:clip.numberOfChannels},(_,i)=>clip.getChannelData(i).subarray(start,end)));
  const offline=new OfflineAudioContext(1,Math.max(1,Math.round((end-start)*rate/clip.sampleRate)),rate);
  const source=offline.createBufferSource();
  source.buffer=clip;source.connect(offline.destination);source.start(0,start/clip.sampleRate,(end-start)/clip.sampleRate);
  const converted=await offline.startRendering();
  return rhythmPhraseWave([converted.getChannelData(0)]);
}
