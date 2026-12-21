import {rhythmPhraseWave} from "./take-save.js";

export const resampleSeconds=8;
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

export function startRhythmResample(ctx,master,onComplete,onLevel){
  const node=new AudioWorkletNode(ctx,"rhythm-resample",{
    channelCount:2,channelCountMode:"explicit",
    outputChannelCount:[1],processorOptions:{maxFrames:Math.floor(resampleSeconds*ctx.sampleRate),meter:!!onLevel},
  });
  let open=true,timeout;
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
    if(data.type==="level"){
      if(open)onLevel?.(data.peak);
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
  timeout=setTimeout(failed,(resampleSeconds+4)*1000);
  return {stop:()=>{if(open)node.port.postMessage("stop");},cancel:dispose};
}

// Keep the original stereo capture for audition; only the exported copy is
// downmixed. Components accepts mono 48 kHz, signed 16-bit WAV.
export async function rhythmResampleWav(clip){
  if(!clip?.length||clip.duration>resampleSeconds||
     (clip.numberOfChannels!==1&&clip.numberOfChannels!==2))throw Error("No valid resample to export.");
  const rate=48000;
  if(clip.sampleRate===rate)
    return rhythmPhraseWave(Array.from({length:clip.numberOfChannels},(_,i)=>clip.getChannelData(i)));
  const offline=new OfflineAudioContext(1,Math.max(1,Math.round(clip.duration*rate)),rate);
  const source=offline.createBufferSource();
  source.buffer=clip;source.connect(offline.destination);source.start();
  const converted=await offline.startRendering();
  return rhythmPhraseWave([converted.getChannelData(0)]);
}
