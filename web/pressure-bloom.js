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
// Keep the guard interval in source frames, including short percussion hits.
const minSpan=take=>Math.min(take.frames,Math.max(1,Math.round(take.samplerate*.05)));
function defaultRegions(takes){
  return takes.map(take=>({
    loop:take.loop?1:0,
    loopStart:take.loopStart,
    loopEnd:take.loopEnd,
  }));
}
export function validBloomRegions(regions,takes=bloomTakes,length=64){
  return Array.isArray(regions)&&regions.length===takes.length&&regions.every((r,i)=>
    r && (r.loop===0||r.loop===1) && Number.isInteger(r.loopStart) && Number.isInteger(r.loopEnd) &&
    r.loopStart>=0 && r.loopEnd<=takes[i].frames && r.loopEnd-r.loopStart>=
      (takes===bloomTakes?minSpan(takes[i]):(r.loop?1:0)) &&
    (r.slides===undefined || (r.slides && typeof r.slides==="object" && !Array.isArray(r.slides) &&
      Object.hasOwn(r.slides,"0") && Object.entries(r.slides).every(([s,frame])=>
        String(+s)===s && Number.isInteger(+s) && +s>=0 && +s<length &&
        Number.isInteger(frame) && frame>=0 && frame<takes[i].frames))));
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
export function bloomPlayer(takes=bloomTakes,bank={data:[],pending:new Map()}) {
  if(!Array.isArray(takes)||!takes.length)throw Error("This instrument has no sample takes");
  let regions=defaultRegions(takes),selected=0,lastPlayed=0,lastMidi=null,selectedMidi=null,locked=false;
  let patch=[...defaultPatch],bus,bpm=100;
  const held=new Map(),{data,pending}=bank,rounds=new Map();
  let outlet=null;
  const slideTakes=new Set(),heardStart=new Map(),sources=new Map(),sequenceRounds=new Map();
  // A velocity is the top of its layer. Choose the next available layer up,
  // or the loudest available take when the instrument has only a soft layer.
  const zones=Array.from({length:128},(_,pitch)=>{
    const grouped=new Map();
    takes.forEach((take,index)=>{
      if(pitch<take.noteStart||pitch>take.noteEnd)return;
      const velocity=take.velocity??127;
      if(!grouped.has(velocity))grouped.set(velocity,[]);
      grouped.get(velocity).push(index);
    });
    return [...grouped].sort(([a],[b])=>a-b).map(([velocity,indices])=>({
      velocity,indices:indices.sort((a,b)=>takes[a].rr-takes[b].rr),
    }));
  });
  function layerFor(pitch,velocity){
    const layers=zones[pitch];
    return layers?.find(layer=>velocity<=layer.velocity)??layers?.at(-1);
  }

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
  async function loadTake(context,i){
    if(data[i])return data[i].buffer;
    if(pending.has(i))return pending.get(i);
    const request=(async()=>{
      const response=await fetch(takes[i].file);
      if(!response.ok)throw Error("Could not load "+(takes[i].name??"Pressure Bloom sample")+" (HTTP "+response.status+")");
      const buffer=await context.decodeAudioData(await response.arrayBuffer());
      const bins=180,peaks=Array.from({length:bins},()=>[0,0]);
      for(let ch=0;ch<buffer.numberOfChannels;ch++){
        const pcm=buffer.getChannelData(ch);
        for(let col=0;col<bins;col++){
          const end=Math.floor((col+1)*pcm.length/bins);
          let [low,high]=peaks[col];
          for(let j=Math.floor(col*pcm.length/bins);j<end;j++){
            low=Math.min(low,pcm[j]);high=Math.max(high,pcm[j]);
          }
          peaks[col]=[low,high];
        }
      }
      data[i]={buffer,peaks};
      return buffer;
    })();
    pending.set(i,request);
    try{return await request;}finally{pending.delete(i);}
  }
  function neededTakes(notes,index){
    let indices;
    if(takes===bloomTakes)indices=takes.map((_,i)=>i);
    else if(index!==undefined){
      if(!Number.isInteger(index)||!takes[index])throw Error("Unknown sample take");
      indices=[index];
    }else if(notes.length){
      const matching=new Set();
      for(const note of notes){
        const layer=layerFor(note.pitch??note,note.velocity??127);
        for(const i of layer?.indices??[])matching.add(i);
      }
      indices=[...matching];
    }else indices=[selected];
    return indices;
  }
  async function load(context,notes=[],index){
    const buffers=await Promise.all(neededTakes(notes,index).map(i=>loadTake(context,i)));
    return buffers[0]??null;
  }
  async function preload(context,notes,current){
    const indices=neededTakes(notes);
    for(const i of indices){
      if(!current())return false;
      await loadTake(context,i);
    }
    return indices.length>0;
  }
  function audibleRegion(index){
    const r=regions[index],start=heardStart.get(index);
    if(start===undefined||!r.loop)return r;
    const width=r.loopEnd-r.loopStart,loopStart=Math.min(start,takes[index].frames-width);
    return {...r,loopStart,loopEnd:loopStart+width};
  }
  function apply(source,index){
    const r=audibleRegion(index),rate=takes[index].samplerate;
    source.loopStart=r.loopStart/rate;source.loopEnd=r.loopEnd/rate;source.loop=!!r.loop;
  }
  function updateSources(index){
    for(const [source,take] of sources)if(take===index)apply(source,index);
  }
  function playSlides(step){
    for(const i of slideTakes){
      const frame=regions[i].slides[step];
      if(frame!==undefined){heardStart.set(i,frame);updateSources(i);}
    }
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
  function attack(context,output,buffer,id,pitch,velocity,at=context.currentTime,sequenced=false) {
    let layer=layerFor(pitch,velocity);
    if(!layer)return false;
    // Keep the attack and its new gain on time while a live edit fetches a new layer.
    if(sequenced && layer.indices.some(i=>pending.has(i)&&!data[i])){
      layer=zones[pitch].find(candidate=>candidate.indices.every(i=>data[i]))??layer;
    }
    const order=sequenced&&slideTakes.size?sequenceRounds:rounds;
    const rr=order.get(layer)??0,index=layer.indices[rr];
    // The stock offline audio renderer can explicitly supply its C4 source.
    // Factory voices require the buffer for their exact zone, layer and take.
    const sample=data[index]?.buffer??(takes===bloomTakes&&index===0?buffer:null);
    if(!sample)return false;
    release(id,at);
    if(!bus){
      outlet=context.createGain();outlet.connect(output);
      bus=new PadEffects(context,outlet);bus.apply(patchAt(context.currentTime),bpm);
      for(const point of motion.get(7)??[])if(point.at>context.currentTime)bus.setBloom(point.value,point.at);
    }
    const fx=bus,source=context.createBufferSource(),gain=context.createGain(),filter=context.createBiquadFilter();
    order.set(layer,(rr+1)%layer.indices.length);lastPlayed=index;lastMidi=pitch;
    source.buffer=sample;
    const rate=2**((pitch-takes[index].root)/12);
    source.playbackRate.value=rate;
    apply(source,index);
    const voice={source,gain,index,filter,pitch,rate,startedAt:at};
    fx.attack(voice,patchAt(at),velocity,at);
    for(const knob of [motionKnobs.cutoff,motionKnobs.resonance]){
      for(const point of motion.get(knob)??[])if(point.at>at)fx.edit(voice,patchAt(point.at),knob,point.at);
    }
    source.connect(filter).connect(gain).connect(fx.input);
    sources.set(source,index);
    source.onended=()=>{sources.delete(source);if(held.get(id)?.source===source)held.delete(id);fx.detach(source);source.disconnect();filter.disconnect();gain.disconnect();};
    held.set(id,voice);
    source.start(at);
    follow();
    return true;
  }
  function setRegions(next){
    if(next!==undefined&&!validBloomRegions(next,takes))throw Error("Invalid Pressure Bloom loop points");
    regions=next?structuredClone(next):defaultRegions(takes);
    heardStart.clear();slideTakes.clear();
    regions.forEach((r,i)=>{if(r.slides)slideTakes.add(i);});
    for(const {source,index} of held.values())apply(source,index);
  }
  function setMarker(which,frame,step){
    const r=regions[selected];
    if(!r.loop)return;
    if(!Number.isFinite(frame))return;
    const audible=audibleRegion(selected),width=r.loopEnd-r.loopStart;
    if(which==="loopPosition"){
      const position=Math.max(0,Math.min(takes[selected].frames-width,Math.round(frame)));
      if(step!==undefined){
        r.slides??={0:audible.loopStart};
        r.slides[step]=position;
        slideTakes.add(selected);heardStart.set(selected,position);
      }else{
        heardStart.delete(selected);
        r.loopStart=position;r.loopEnd=position+width;
      }
    }else{
      if(which!=="loopStart"&&which!=="loopEnd")return;
      r.loopStart=audible.loopStart;r.loopEnd=audible.loopEnd;heardStart.delete(selected);
      const span=Math.min(minSpan(takes[selected]),Math.max(1,width));
      const min=which==="loopStart"?0:r.loopStart+span;
      const max=which==="loopEnd"?takes[selected].frames:r.loopEnd-span;
      r[which]=Math.max(min,Math.min(max,Math.round(frame)));
    }
    for(const voice of held.values())if(voice.index===selected)apply(voice.source,selected);
  }
  function toggleLoop(){
    const r=regions[selected];
    if(!r.loop && r.loopEnd<=r.loopStart){r.loopStart=0;r.loopEnd=takes[selected].frames;}
    r.loop=1-r.loop;
    for(const voice of held.values())if(voice.index===selected)apply(voice.source,selected);
  }
  function follow(){
    if(locked)return;
    const playing=[...held.entries()].filter(([id])=>typeof id==="string");
    const live=playing.at(-1)?.[1];
    selected=live?.index??lastPlayed;selectedMidi=live?.pitch??lastMidi;
  }
  return {load,preload,attack,release,scheduleMacro,setRegions,setMarker,toggleLoop,follow,playSlides,
    get hasSlides(){return slideTakes.size>0;},
    slideLane(index){return regions[index].slides;},
    slideBase(index){return regions[index].loopStart;},
    slideTravel(index){return takes[index].frames-(regions[index].loopEnd-regions[index].loopStart);},
    editSlide(index,step,frame,audition=false){
      const r=regions[index];
      if(!r.loop)return false;
      r.slides??={0:r.loopStart};
      r.slides[step]=Math.max(0,Math.min(this.slideTravel(index),Math.round(frame)));
      slideTakes.add(index);
      if(audition){heardStart.set(index,r.slides[step]);updateSources(index);}
      return true;
    },
    beginPhrase(){sequenceRounds.clear();},
    get takes(){return takes;},
    get lastMidi(){return lastMidi;},
    get locked(){return locked;},
    setLocked(value){locked=!!value;if(!locked)follow();},
    readyNote(pitch,velocity=127){
      const layer=layerFor(pitch,velocity);
      return !!layer&&layer.indices.every(i=>data[i]);
    },
    get patch(){return [...patch];},
    setPatch(next){
      if(!validPatch(next))throw Error("Invalid Buddy Play controls");
      const old=patch;patch=[...next];
      const audible=bus?patchAt(bus.c.currentTime):patch;
      bus?.apply(audible,bpm,old[7]!==patch[7]);
      for(const voice of held.values())for(let i=0;i<13;i++)if(old[i]!==patch[i])bus.edit(voice,audible,i);
    },
    tempo(value){if(bpm!==value){bpm=value;if(bus)bus.apply(patchAt(bus.c.currentTime),bpm,false);}},
    select(index){if(Number.isInteger(index)&&index>=0&&index<takes.length){selected=index;selectedMidi=null;}},
    get regions(){return structuredClone(regions);},
    get editor(){
      const voice=[...held.values()].filter(v=>v.index===selected).at(-1);
      const playback=voice?{startedAt:voice.startedAt,rate:voice.rate,now:voice.source.context.currentTime}:null;
      return {...takes[selected],...audibleRegion(selected),index:selected,midi:selectedMidi,locked,peaks:data[selected]?.peaks,playback};
    },
    get soundingTake(){
      const voice=[...held.values()].at(-1);
      if(voice)return {index:voice.index,rr:takes[voice.index].rr,midi:voice.pitch};
      if(lastMidi!==null)return {index:lastPlayed,rr:takes[lastPlayed].rr,midi:lastMidi};
      return null;
    },
    retire(){
      if(!outlet){this.clear();return;}
      const at=outlet.context.currentTime;
      outlet.gain.setValueAtTime(1,at);outlet.gain.linearRampToValueAtTime(0,at+.012);
      setTimeout(()=>this.clear(),30);
    },
    clear(){for(const id of held.keys())release(id);rounds.clear();motion.clear();heardStart.clear();bus?.dispose();bus=null;outlet?.disconnect();outlet=null;patch[11]=50;patch[16]=0;}
  };
}
