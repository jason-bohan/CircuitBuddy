import {defaultPatch,PadEffects,validPatch} from "./buddy-play-voice.js";

export const pressureBloom = {
  slot:"pressure-bloom", name:"Pressure Bloom", root:60,
  file:new URL("./buddy-pads/Pressure-Bloom-C4.wav",import.meta.url).href,
};
// Frame positions always use the source WAV rate, including on 44.1 kHz outputs.
export const bloomZones=[
  {noteStart:0,noteEnd:71,root:60,samples:["Pressure-Bloom-C4.wav","Pressure-Bloom-C4-RR2.wav"]},
  {noteStart:72,noteEnd:127,root:72,samples:["Pressure-Bloom-C5.wav","Pressure-Bloom-C5-RR2.wav"]},
];
export const bloomTakes=bloomZones.flatMap((zone,z)=>zone.samples.map((file,rr)=>({
  zone:z,rr,root:zone.root,noteStart:zone.noteStart,noteEnd:zone.noteEnd,
  file:new URL("./buddy-pads/"+file,import.meta.url).href,samplerate:48000,frames:288000,
  fundamental:440*2**((zone.root-69)/12),loop:1,loopStart:96000,loopEnd:240000,
})));
const defaultRegions=()=>bloomTakes.map(({loop,loopStart,loopEnd})=>({loop,loopStart,loopEnd}));
export function validBloomRegions(regions){
  return Array.isArray(regions)&&regions.length===bloomTakes.length&&regions.every((r,i)=>
    r && (r.loop===0||r.loop===1) && Number.isInteger(r.loopStart) && Number.isInteger(r.loopEnd) &&
    r.loopStart>=0 && r.loopEnd<=bloomTakes[i].frames && r.loopEnd-r.loopStart>=2400);
}

// Sparse per-sixteenth lanes share the recorded chord phrase's length.
export const motionKnobs={cutoff:4,resonance:5,bloom:7};
export function validPadMotion(m,length){
  return m && typeof m==="object" && !Array.isArray(m) && Object.entries(m).every(([name,lane])=>
    Object.hasOwn(motionKnobs,name) && lane && typeof lane==="object" && !Array.isArray(lane) &&
    Object.entries(lane).every(([step,v])=>String(+step)===step && Number.isInteger(+step) &&
      +step>=0 && +step<length && Number.isInteger(v) && v>=0 && v<=100));
}
export function sustainBloom(source, offset=0) {
  if(offset>=5)return;
  source.loopStart=2;
  source.loopEnd=5;
  source.loop=true;
}

// Shares the lab's audio clock and master bus with the backing pattern.
export function bloomPlayer() {
  let ready,regions=defaultRegions(),selected=0,lastPlayed=0;
  let patch=[...defaultPatch],bus,bpm=100;
  const held=new Map(),data=[],rounds=new Map();
  // Retain the last audible point and the scheduler's short lookahead. Live keys
  // between scheduling and the downbeat still start with the value heard then.
  const motion=new Map();
  function patchAt(at){
    const result=[...patch];
    for(const [i,points] of motion){
      for(const point of points)if(point.at<=at)result[i]=point.value;
    }
    return result;
  }
  function scheduleMacro(i,value,at,now){
    const points=motion.get(i)??[];
    while(points.length>1 && points[1].at<=now)points.shift();
    const index=points.findIndex(point=>point.at>=at);
    if(index<0)points.push({at,value});
    else points.splice(index,Number(points[index].at===at),{at,value});
    motion.set(i,points);
    if(i===7)bus?.setBloom(value,at);
    if((i===motionKnobs.cutoff || i===motionKnobs.resonance) && bus){
      const settings=patchAt(at);
      for(const voice of held.values())bus.edit(voice,settings,i,at);
    }
  }
  function load(context) {
    ready??=Promise.all(bloomTakes.map(async (take,i)=>{
      const response=await fetch(take.file);
      if(!response.ok)throw Error("Pressure Bloom sample unavailable");
      const buffer=await context.decodeAudioData(await response.arrayBuffer());
      const pcm=buffer.getChannelData(0),bins=180;
      const peaks=Array.from({length:bins},(_,col)=>{
        let low=0,high=0;
        for(let j=Math.floor(col*pcm.length/bins);j<Math.floor((col+1)*pcm.length/bins);j++){
          low=Math.min(low,pcm[j]);high=Math.max(high,pcm[j]);
        }
        return [low,high];
      });
      data[i]={buffer,peaks};
    })).then(()=>data[0].buffer).catch(error=>{ready=null;throw error;});
    return ready;
  }
  function apply(source,index){
    const r=regions[index],rate=bloomTakes[index].samplerate;
    source.loopStart=r.loopStart/rate;source.loopEnd=r.loopEnd/rate;source.loop=!!r.loop;
  }
  function release(id,at) {
    const voice=held.get(id);
    if(!voice)return;
    held.delete(id);
    const now=at??voice.source.context.currentTime;
    const tail=.008+.91*(patch[3]/100)**2;
    voice.gain.gain.cancelAndHoldAtTime(now);
    voice.gain.gain.setTargetAtTime(0,now,tail);
    voice.source.stop(now+tail*6);
  }
  function attack(context,output,buffer,id,pitch,velocity,at=context.currentTime) {
    release(id,at);
    if(!bus){
      bus=new PadEffects(context,output);bus.apply(patchAt(context.currentTime),bpm);
      for(const point of motion.get(7)??[])if(point.at>context.currentTime)bus.setBloom(point.value,point.at);
    }
    const fx=bus,source=context.createBufferSource(),gain=context.createGain(),filter=context.createBiquadFilter();
    const z=bloomZones.findIndex(zone=>pitch>=zone.noteStart&&pitch<=zone.noteEnd);
    const rr=rounds.get(pitch)??0,index=z*2+rr;
    rounds.set(pitch,1-rr);lastPlayed=index;
    source.buffer=data[index]?.buffer??buffer;
    source.playbackRate.value=2**((pitch-bloomTakes[index].root)/12);
    apply(source,index);
    const voice={source,gain,index,filter};
    fx.attack(voice,patchAt(at),velocity,at);
    for(const knob of [motionKnobs.cutoff,motionKnobs.resonance]){
      for(const point of motion.get(knob)??[])if(point.at>at)fx.edit(voice,patchAt(point.at),knob,point.at);
    }
    source.connect(filter).connect(gain).connect(fx.input);
    source.onended=()=>{if(held.get(id)?.source===source)held.delete(id);fx.detach(source);source.disconnect();filter.disconnect();gain.disconnect();};
    held.set(id,voice);
    source.start(at);
  }
  function setRegions(next){
    if(next!==undefined&&!validBloomRegions(next))throw Error("Invalid Pressure Bloom loop points");
    regions=next?next.map(r=>({...r})):defaultRegions();
    for(const {source,index} of held.values())apply(source,index);
  }
  function setMarker(which,frame){
    const r=regions[selected];
    if(!r.loop)return;
    const min=which==="loopStart"?0:r.loopStart+2400;
    const max=which==="loopEnd"?bloomTakes[selected].frames:r.loopEnd-2400;
    r[which]=Math.max(min,Math.min(max,Math.round(frame)));
    for(const voice of held.values())if(voice.index===selected)apply(voice.source,selected);
  }
  function toggleLoop(){
    regions[selected].loop=1-regions[selected].loop;
    for(const voice of held.values())if(voice.index===selected)apply(voice.source,selected);
  }
  function follow(){
    const playing=[...held.entries()].filter(([id])=>typeof id==="string");
    selected=playing.at(-1)?.[1].index??lastPlayed;
  }
  return {load,attack,release,scheduleMacro,setRegions,setMarker,toggleLoop,follow,
    get patch(){return [...patch];},
    setPatch(next){
      if(!validPatch(next))throw Error("Invalid Buddy Play controls");
      const old=patch;patch=[...next];
      const audible=bus?patchAt(bus.c.currentTime):patch;
      bus?.apply(audible,bpm,old[7]!==patch[7]);
      for(const voice of held.values())for(let i=0;i<13;i++)if(old[i]!==patch[i])bus.edit(voice,audible,i);
    },
    tempo(value){if(bpm!==value){bpm=value;if(bus)bus.apply(patchAt(bus.c.currentTime),bpm,false);}},
    select(index){if(Number.isInteger(index)&&index>=0&&index<bloomTakes.length)selected=index;},
    get regions(){return regions.map(r=>({...r}));},
    get editor(){return {...bloomTakes[selected],...regions[selected],index:selected,peaks:data[selected]?.peaks};},
    clear(){for(const id of held.keys())release(id);rounds.clear();motion.clear();bus?.dispose();bus=null;patch[11]=50;patch[16]=0;}
  };
}
