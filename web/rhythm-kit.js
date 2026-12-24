import {CB_SYSEX_HEADER, cbSysex, encode7bit21, encodeAsciiLabel} from "./sysex.js";
import {rhythmDirectory, rhythmProjects, fetchRhythmProject, fetchRhythmSample, wavePreview, cropRhythmWave, saveRhythmTake} from "./rhythm-sample.js";
import {isBuddyStateName} from "./rhythm-state-names.js";
import {isRhythm} from "./scan-midi.js";
import {hitPacket} from "./drum-kit.js";

export function* packPcm16Chunks(samples,chunkSize=160){
  for(let i=0;i<samples.length;i+=chunkSize){
    const chunk=[],end=Math.min(i+chunkSize,samples.length);
    for(let j=i;j<end;j++){
      chunk.push(...encode7bit21(samples[j]&65535));
    }
    yield chunk;
  }
}

const KIT_POOL_FRAMES=16384;
const FM_KIT_RATE=44100, RHYTHM_KIT_RATE=48000;
// Exact 48 kHz → 44.1 kHz ratio. Match the per-slot rounding in inspect_legacy_kit.py.
const KIT_RATE_UP=147,KIT_RATE_DOWN=160,KIT_FILTER_RADIUS=48;
let kitRateKernels;
function kitRateKernel(){
  if(kitRateKernels)return kitRateKernels;
  // Blackman-windowed sinc, with transition room below the new Nyquist.
  const cutoff=.9,r=KIT_FILTER_RADIUS;
  kitRateKernels=Array.from({length:KIT_RATE_UP},(_,phase)=>
    Float64Array.from({length:r*2},(_,i)=>{
      const x=i+1-r-phase/KIT_RATE_UP;
      if(Math.abs(x)>=r)return 0;
      const w=.42+.5*Math.cos(Math.PI*x/r)+.08*Math.cos(2*Math.PI*x/r);
      return w*(x===0?cutoff:Math.sin(Math.PI*cutoff*x)/(Math.PI*x));
    }));
  return kitRateKernels;
}
function kitPcmAtDeviceRate(wav,{rate,count,pcmOffset},frames){
  const view=new DataView(wav.buffer,wav.byteOffset,wav.byteLength);
  const samples=new Int16Array(frames);
  const at=i=>view.getInt16(pcmOffset+2*i,true);
  if(rate===FM_KIT_RATE){
    for(let i=0;i<frames;i++)samples[i]=at(i);
    return samples;
  }
  const kernels=kitRateKernel(),r=KIT_FILTER_RADIUS;
  for(let i=0;i<frames;i++){
    const time=i*KIT_RATE_DOWN,center=Math.floor(time/KIT_RATE_UP);
    const k=kernels[time%KIT_RATE_UP],first=center+1-r;
    let sum=0,weight=0;
    // Normalize only the taps inside the WAV at the two edges; no tail padding.
    for(let j=Math.max(0,-first),end=Math.min(k.length,count-first);j<end;j++){
      sum+=k[j]*at(first+j);
      weight+=k[j];
    }
    samples[i]=Math.max(-32768,Math.min(32767,Math.round(sum/weight)));
  }
  return samples;
}

// Following a native Rhythm project keeps its playback unchanged. The separate
// FM-1 kit bank gets device-rate copies for routed kit hits.
export function rhythmKit(access,fm,report,onBinding=()=>{},onMidiMap=()=>{},onConfirmedReload=null,onPackChange=()=>{}){
  let pack,rows=[],tracks=[],epoch=0,selected=-1,running=false,queued=Promise.resolve(),audition;
  const peaks=new Map(),miniatures=new Map();
  let mappedSlots=[],readingMiniature=false,projectName="";
  const bindingKey="circuitbuddy.rhythm.followProject";
  let extraKit,polyPort=null,polyVersion=0,reportedDriveFallback=false,mapSignature="";
  const sampleAt=ch=>extraKit?extraKit.refs[ch]:tracks[ch]?.slot;
  let binding, pendingRow, bindingInProgress=false, kitEntry, confirmedReload, reloadInFlight;
  let synthSelected=false,requireFreshFollow=false;
  let fmEpoch=0,fmUploadQueue=Promise.resolve(),fmKitPack=null,fmKitPoolUsed=0,fmKitQueued=false,fmKitRefs=null,fmKitWarning="",fmKitRetry=false;
  const fmKitSlots=new Set();
  let interactiveCount=0;
  const interactiveWaiters=[];
  const waitForInteractive=()=>interactiveCount===0?Promise.resolve():new Promise(r=>interactiveWaiters.push(r));
  const endInteractive=()=>{if(interactiveCount>0 && --interactiveCount===0)while(interactiveWaiters.length)interactiveWaiters.shift()();};
  const fmReady=()=>fm && fm.state==="connected" && typeof fm.send==="function";
  const output=()=>[...access.outputs.values()].find(p=>isRhythm(p)&&p.state==="connected");
  const isSettings=d=>d.length>=27 && [240,0,32,41,1,99,9].every((v,i)=>d[i]===v);
  const isCompleteSettings=d=>isSettings(d) && d[d.length-1]===247 && d[25]<32;
  let channels=[],saving=false;
  const sampleCache=new Map();
  async function sourceWave(id,slot){
    const key=`${id}:${slot}`;
    if(sampleCache.has(key))return sampleCache.get(key);
    const pending=fetchRhythmSample(access,id,slot);
    sampleCache.set(key,pending);
    try{return await pending;}catch(e){if(sampleCache.get(key)===pending)sampleCache.delete(key);throw e;}
  }
  let selectedSlot=-1, loadingRow=false;
  async function settings(requireComplete=false){
    const input=[...access.inputs.values()].find(p=>isRhythm(p)&&p.state==="connected"),port=output();
    if(!input||!port)throw Error("Connect the Rhythm.");
    await input.open();
    return new Promise((resolve,reject)=>{
      const finish=()=>{clearTimeout(timer);input.removeEventListener("midimessage",got);};
      function got({data}){if(isSettings(data) && (!requireComplete || data[data.length-1]===247)){finish();resolve({id:data[25],channels:[...data.slice(7,15)],complete:data[data.length-1]===247});}}
      const timer=setTimeout(()=>{finish();reject(Error("Could not read the active Rhythm pack."));},2500);
      input.addEventListener("midimessage",got);
      try{port.send([240,0,32,41,1,99,73,247]);}catch(e){finish();reject(e);}
    });
  }
  function endPreview(restoreSlot=true){
    if(!audition)return;
    const {port,ch,slot,timer}=audition;audition=null;clearTimeout(timer);
    if(port.state==="connected"){
      port.send([128+ch,60,0]);
      if(restoreSlot)port.send([176+ch,8,slot]);
    }
  }
  function retireFmKit(){
    fmEpoch++;
    fmKitQueued=false;fmKitWarning="";fmKitRetry=false;
    if(fmKitPack!==null && fmReady()){
      try{fm.send(cbSysex(55,127));}catch{}
    }
    fmKitPack=null;fmKitSlots.clear();fmKitPoolUsed=0;
  }
  function activeKitSlots(){
    if(pack===undefined || !Number.isInteger(pack) || pack<0 || pack>=32)return [];
    const raw=fmKitRefs??(extraKit?.primary ? extraKit.primary.sounds : extraKit?.refs ? extraKit.refs : tracks.map(t=>t.slot));
    return [...new Set(raw)].filter(s=>Number.isInteger(s) && s>=0 && s<128 && rows.some(r=>r.id===s));
  }
  function prepareFmKit(refs){
    const next=[...new Set(refs.filter(s=>Number.isInteger(s) && s>=0 && s<128))].sort((a,b)=>a-b);
    const plan=next.length?next:null;
    if(JSON.stringify(plan)===JSON.stringify(fmKitRefs)){
      // A repeated assignment can recover a failed send, without restarting a
      // completed or still-pending upload (or retrying on every hit).
      return fmKitRetry && fmReady()?syncFmKit():fmUploadQueue;
    }
    fmKitRefs=plan;
    retireFmKit();
    return syncFmKit();
  }
  function syncFmKit(){
    if(!fmReady())return Promise.resolve();
    const targetPack=pack,slots=activeKitSlots();
    if(targetPack===undefined || !slots.length)return Promise.resolve();
    const current=fmEpoch;
    fmKitRetry=false;
    fmUploadQueue=fmUploadQueue.catch(()=>{}).then(async()=>{
      if(current!==fmEpoch || !fmReady() || pack!==targetPack)return;
      if(fmKitPack!==targetPack){
        fmKitQueued=false;
        fm.send(cbSysex(55,targetPack));
        fmKitPack=targetPack;fmKitSlots.clear();fmKitPoolUsed=0;
      }
      for(const slot of slots){
        if(interactiveCount>0)await waitForInteractive();
        if(current!==fmEpoch || !fmReady() || pack!==targetPack)return;
        if(fmKitSlots.has(slot))continue;
        let wav,parsed;
        try{
          wav=await sourceWave(targetPack,slot);
          if(current!==fmEpoch || !fmReady() || pack!==targetPack || fmKitSlots.has(slot))continue;
          parsed=wavePreview(wav,1);
        }catch{continue;}
        if(interactiveCount>0)await waitForInteractive();
        if(current!==fmEpoch || !fmReady() || pack!==targetPack)return;
        const {rate,count}=parsed;
        if(rate!==FM_KIT_RATE && rate!==RHYTHM_KIT_RATE)continue;
        const frames=rate===FM_KIT_RATE?count:Math.max(1,Math.round(count*KIT_RATE_UP/KIT_RATE_DOWN));
        // Test the converted length before allocating; never shorten a required sound.
        if(frames>KIT_POOL_FRAMES-fmKitPoolUsed)continue;
        const samples=kitPcmAtDeviceRate(wav,parsed,frames);
        fm.send(cbSysex(56,targetPack,slot,...encode7bit21(frames)));
        let sentChunks=0;
        for(const chunk of packPcm16Chunks(samples)){
          if(interactiveCount>0)await waitForInteractive();
          if(current!==fmEpoch || !fmReady() || pack!==targetPack)return;
          fm.send(cbSysex(58,targetPack,slot,...chunk));
          if(++sentChunks%8===0)await new Promise(r=>setTimeout(r,4));
        }
        if(current!==fmEpoch || !fmReady() || pack!==targetPack)return;
        fmKitSlots.add(slot);
        fmKitPoolUsed+=frames;
      }
      // Web MIDI send only queues data. It is not a device acknowledgement.
      if(current===fmEpoch && fmReady() && pack===targetPack && fmKitSlots.size>0)fmKitQueued=true;
    }).catch(error=>{
      if(current===fmEpoch){
        retireFmKit();
        fmKitRetry=true;
        report("FM-1 kit upload failed: "+error.message);
      }
    });
    return fmUploadQueue;
  }
  function stop(restorePreview=true){retireFmKit();fmKitRefs=null;confirmedReload=reloadInFlight=null;kitEntry=null;projectName="";mappedSlots=[];miniatures.clear();extraKit=null;sampleCache.clear();mapActive=false;heldMask=0;endPreview(restorePreview);epoch++;selected=-1;selectedSlot=-1;loadingRow=false;tracks=[];peaks.clear();binding=null;onBinding();pendingRow=undefined;bindingInProgress=false;synthSelected=false;}
  function forget(restorePreview=true){stop(restorePreview);localStorage.removeItem(bindingKey);}
  const follow=(id,project,firstRow)=>followProject(id,project,firstRow);
  function packMismatchError(message,device){
    const error=Error(message);
    if(device?.complete && Number.isInteger(device.id) && device.id>=0 && device.id<32){
      error.packChanged=true;
      onPackChange({packChanged:true,pack:device.id});
    }
    return error;
  }
  async function followProject(id,project,firstRow){
    // Only an explicit Follow can consume this observation. Stop, a newer
    // project message, another Follow, or a port loss invalidates the attempt.
    const reset=confirmedReload?.pack===id && confirmedReload?.project===project?confirmedReload:null;
    stop();reloadInFlight=reset;const current=epoch;bindingInProgress=true;pendingRow=firstRow;
    try{
      let device=await settings(!!reset);
      if(current!==epoch)return;
      if(device.id!==id)throw packMismatchError("Open the saved project's pack on the Rhythm.",device);
      const list=await rhythmDirectory(access,id);
      if(current!==epoch)return;
      const image=await fetchRhythmProject(access,id,project);
      if(current!==epoch)return;
      if(image.length!==0x29484||String.fromCharCode(...image.slice(0,4))!=="RUSE")
        throw Error("Choose a native Rhythm user project.");
      // A pack can change silently during the file reads, even on reconnect.
      // Settings confirms the pack, not which project slot has applied.
      device=await settings(true);
      if(current!==epoch)return;
      if(device.id!==id)throw packMismatchError("Rhythm pack changed. Follow its current project.",device);
      channels=device.channels;pack=id;rows=list;
      // Native session: eight sample slots, then per-track macro records (41 bytes each).
      tracks=Array.from({length:8},(_,i)=>({slot:image[0x28cec+i],
        volume:image[0x28d30+41*i]&127,tune:image[0x28d20+41*i]&127,start:image[0x28d21+41*i]&127,length:image[0x28d22+41*i]&127}));
      projectName=String.fromCharCode(...image.slice(16,48)).split("\0",1)[0].trimEnd().replace(/[^ -~]/g,"?");
      const session={pack:id,project};
      binding=session;onBinding();localStorage.setItem(bindingKey,JSON.stringify(session));
      bindingInProgress=false;
      if(reset && reloadInFlight===reset && current===epoch && binding===session){
        reloadInFlight=null;onConfirmedReload(session);
      }
      if(pendingRow!==undefined)show(pendingRow,true);
      void syncFmKit();
      if(current!==epoch)return;
      report("Following "+projectName+". Tap a drum row.");
    }finally{if(current===epoch){bindingInProgress=false;reloadInFlight=null;}}
  }
  function loseLink(){
    // The pack can stay the same while the applied project changes offline.
    // Keep the persisted draft/last selection, but never revive it automatically after reconnect.
    requireFreshFollow=true;
    channels=[];pack=undefined;rows=[];
    stop(false);
  }
  async function restore(firstRow){
    if(requireFreshFollow){
      report("Rhythm reconnected. Follow its current project under Rhythm kit.");
      return;
    }
    // A cold browser open knows even less than a reconnect: the persisted
    // binding is only the last manual choice, not a live project identity.
    // Preserve the draft and binding hint without opening any saved file.
    if(!binding && !bindingInProgress && (localStorage.getItem(bindingKey) || firstRow!==undefined))
      report("Choose the current Rhythm project under Rhythm kit to follow its drums.");
  }
  async function assign(id){
    forget();
    const current=epoch,list=await rhythmDirectory(access,id);
    if(current!==epoch)return;
    const device=await settings(true);
    if(current!==epoch)return;
    const playable=list.filter(row=>!isBuddyStateName(row.name));
    if(!playable.length)throw Error("This pack has no playable samples.");
    if(device.id!==id)throw packMismatchError("Choose the pack currently active on the Rhythm.",device);
    channels=device.channels;
    if(channels.some(v=>v>15)||new Set(channels).size!==8)throw Error("Each Rhythm track needs its own MIDI channel for kit follow.");
    const port=output();if(!port)throw Error("Connect the Rhythm.");
    pack=id;rows=list;tracks=playable.slice(0,8).map(row=>({slot:row.id,start:0,length:127}));
    tracks.forEach(({slot},ch)=>{
      for(const [cc,value] of [[8,slot],[22,0],[86,0],[23,127],[87,127]])port.send([176+channels[ch],cc,value]);
    });
    report("Linked "+tracks.length+" Rhythm tracks. Tap a Note pad with the sequencer stopped.");
    void syncFmKit();
    show(0);
  }
  function mark(ch){
    const t=tracks[ch];fm.send(cbSysex(53,ch,t.slot,t.start,t.length));
  }
  // Replace the native pad labels and invalidate the old miniature generation.
  // The selected tile name is also rendered in the LCD's wide detail row.
  function kitStatus(text){
    const label=encodeAsciiLabel(text);
    fm.send(cbSysex(59,0,label.length,...label,0,0,0,0,0,0,0));
    fm.send(cbSysex(94,...label));
  }
  function enterKit(){
    if(!binding || kitEntry?.checking)return;
    const entry=kitEntry={checking:true,next:null};
    const expected=binding;
    // Cancel old display work, not transport, auditions or drum triggers.
    epoch++;loadingRow=false;mapActive=false;selected=selectedSlot=-1;
    kitStatus("Checking Rhythm pack");
    function unavailable(){
      if(kitEntry!==entry || binding!==expected)return;
      entry.checking=false;entry.next=null;
      kitStatus("Follow saved project");
      report("Could not verify the Rhythm pack. Follow its current saved project.");
    }
    settings(true).then(device=>{
      if(kitEntry!==entry || binding!==expected)return;
      if(!Number.isInteger(device.id) || device.id<0 || device.id>=32){unavailable();return;}
      if(device.id!==expected.pack){packChanged(device.id);return;}
      kitEntry=null;
      (entry.next ?? (()=>kitMap(0,undefined,undefined,true)))();
    },unavailable);
    return true;
  }
  function packChanged(nextPack){
    const checking=!!kitEntry;
    forget(false);pack=undefined;rows=[];
    if(checking)kitStatus("Follow saved project");
    onPackChange({packChanged:true,pack:nextPack});
    report("Rhythm pack changed. Follow its current project.");
  }
  function show(ch,force=false){
    if(kitEntry){if(kitEntry.checking)kitEntry.next=()=>show(ch,force);return;}
    const t=tracks[ch],slot=sampleAt(ch),row=rows.find(row=>row.id===slot);
    if((!force||loadingRow) && selected===ch && selectedSlot===slot)return;
    const current=++epoch;selected=ch;selectedSlot=slot;
    if(!row){report("No saved sample in Rhythm slot "+(slot+1)+".");return;}
    loadingRow=true;interactiveCount++;
    queued=queued.catch(()=>{}).then(async()=>{
      if(current!==epoch)return;
      if(!peaks.has(row.id)){
        const wav=await sourceWave(pack,row.id);
        if(current!==epoch)return;
        const p=wavePreview(wav,100).peaks;
        peaks.set(row.id,Array.from({length:100},(_,i)=>p[Math.floor(i*p.length/100)]).flat().map(v=>Math.round((v+32768)*127/65535)));
      }
      const name=encodeAsciiLabel(row.name,95);
      console.info("[rhythm-kit] show cmd 52 track",ch+1,"slot",slot,row.name);
      fm.send(cbSysex(52,ch,slot,extraKit?0:t.start,extraKit?127:t.length,name.length,...name,...peaks.get(row.id),pack));
      report("Rhythm track "+(ch+1)+" · "+row.name);
    }).catch(e=>{if(current===epoch){selectedSlot=-1;report(e.message);}})
      .finally(()=>{endInteractive();if(current===epoch)loadingRow=false;});
  }
  let mapActive=false,heldMask=0;
  function kitMap(ch,refs,layout,preservePreview=false){
    if(kitEntry){if(kitEntry.checking)kitEntry.next=()=>kitMap(ch,refs,layout,preservePreview);return;}
    if(!preservePreview)endPreview();
    ++epoch;loadingRow=false;synthSelected=false;selected=ch;selectedSlot=tracks[ch]?.slot??-1;
    const slots=Array.from({length:8},(_,i)=>refs?refs[i]:sampleAt(i));
    const signature=JSON.stringify([pack,slots,layout?.shape,layout?.positions]);
    if(mapActive && signature===mapSignature){fm.send(cbSysex(61,ch,heldMask&127,heldMask>>7));return;}
    mappedSlots=slots;
    mapSignature=signature;
    mapActive=true;
    if(layout)fm.send(cbSysex(63,layout.shape,0,...layout.positions));
    const body=[ch];
    for(let t=0;t<8;t++){const ref=refs?refs[t]:sampleAt(t);
      const name=(refs||extraKit) && ref===null?"Empty":rows.find(r=>r.id===ref)?.name??("Sound "+(t+1));
      const chars=encodeAsciiLabel(name,48);body.push(chars.length,...chars);}
    fm.send(cbSysex(59,...body));
    if(projectName)fm.send(cbSysex(94,...encodeAsciiLabel(projectName)));
    fm.send(cbSysex(61,ch,heldMask&127,heldMask>>7));
  }
  async function padOverview(d){
    const map=mappedSlots,pad=d[7],slot=map[pad],id=pack;
    if(kitEntry || !mapActive || pad>=8 || !map.length)return;
    const reply=pairs=>fm.send(cbSysex(93,d[5],d[6],pad,...pairs));
    if(!rows.some(r=>r.id===slot)){reply([]);return;}
    if(miniatures.has(slot)){reply(miniatures.get(slot));return;}
    if(readingMiniature)return; // the FM-1 retries missing pads
    readingMiniature=true;
    try{
      const wav=await fetchRhythmSample(access,id,slot);
      if(!mapActive || map!==mappedSlots || pack!==id)return;
      const bins=wavePreview(wav,16).peaks;
      const pairs=Array.from({length:16},(_,i)=>bins[Math.floor(i*bins.length/16)])
        .flat().map(v=>Math.round((v+32768)*127/65535));
      miniatures.set(slot,pairs);reply(pairs);
    }catch(error){if(map===mappedSlots)report(error.message);}
    finally{readingMiniature=false;}
  }
  function receive(d){
    const reload=confirmedReload || reloadInFlight;
    if(reload && isCompleteSettings(d) && d[25]!==reload.pack)
      confirmedReload=reloadInFlight=null;
    if(d.length===2 && d[0]===0xcf){
      // A reload can replace the active tracks even when its slot number is the same.
      const checking=!!kitEntry;
      // Channel 16 program changes 0–63 select immediately. 64–127
      // queue a selection and must not qualify as an observed reload.
      const queuedProject=d[1]>=64;
      // A kit-only client has no Mixer reset to confirm.
      const reloaded=!queuedProject && typeof onConfirmedReload==="function" && binding?.project===d[1]?binding:null;
      forget(false);confirmedReload=reloaded;
      if(checking)kitStatus("Follow saved project");
      report(queuedProject
        ?"Rhythm project change queued. Once it switches, follow the current project to edit its pads."
        :"Rhythm project change detected. Once it switches, follow the current project to edit its pads.");
      return false;
    }
    if(d.length===7 && [...CB_SYSEX_HEADER,89].every((v,i)=>v===d[i]) && (d[5]===1 || d[5]===2) && d[6]===247){
      polyPort=output();polyVersion=d[5];reportedDriveFallback=false;return true;
    }
    if(d[0]===175 && (d[1]===114||d[1]===113)){
      heldMask=d[1]===114?(heldMask&128)|d[2]:(heldMask&127)|((d[2]&1)<<7);
      if(mapActive && selected>=0)fm.send(cbSysex(61,selected,heldMask&127,heldMask>>7));return true;
    }
    if(d[0]===175 && d[1]===119)mapActive=false;
    if(d[0]===175 && d[1]===116 && d[2]>=1 && d[2]<=8){kitMap(d[2]-1);return true;}
    if(d[0]===250||d[0]===251){endPreview();running=true;}
    if(d[0]===252)running=false;
    if(d[0]===175 && d[1]===119 && d[2]>=10 && d[2]<=15){
      endPreview();
      if(!bindingInProgress)epoch++;
      selected=-1;selectedSlot=-1;loadingRow=false;pendingRow=undefined;synthSelected=true;
      return true;
    }
    if(d.length===3 && d[0]===0xaf && d[1]===119 && d[2]===9){
      endPreview();
      synthSelected=true;pendingRow=undefined;selected=-1;selectedSlot=-1;loadingRow=false;
      if(!bindingInProgress)epoch++;
      // fm1-base remote button protocol: pulse HOME (bit 6) to enter physical WTS.
      fm.send([240,125,76,67,1,64,0,247]);
      fm.send([240,125,76,67,1,0,0,247],performance.now()+60);
      report("WTS · play the FM-1 keys. Rhythm button 1 returns to the drum kit.");
      return true;
    }
    if(d.length===3 && d[0]===0xaf && d[1]===119 && d[2]>=1 && d[2]<=8){
      synthSelected=false;
      if(tracks[d[2]-1])show(d[2]-1,true);
      else if(bindingInProgress)pendingRow=d[2]-1;
      else if(!running)restore(d[2]-1).catch(e=>report(e.message));
      else report("Choose the current Rhythm project under Rhythm kit to follow its drums.");
      return true;
    }
    if(!tracks.length){
      if(!bindingInProgress && isCompleteSettings(d))onPackChange({packObserved:d[25]});
      return false;
    }
    if(isSettings(d)){
      if(!isCompleteSettings(d))return false; // partial or malformed settings cannot establish identity
      if(d[25]!==pack)packChanged(d[25]);
      else if(channels.some((v,i)=>v!==d[7+i])){
        const next=Array.from(d.slice(7,15));
        if(next.some(v=>v>15)||new Set(next).size!==8){
          stop();report("Check the Rhythm track MIDI channels before following its kit.");
        }else{endPreview();channels=next;onMidiMap();}
      }
      return false;
    }
    const ch=channels.indexOf(d[0]&15),t=tracks[ch];if(!t)return false;
    if(!binding && !synthSelected && (d[0]>>4)===9 && d[2] && !running)show(ch);
    if((d[0]>>4)===11){
      if(d[1]===8){t.slot=d[2];if(!extraKit && selected===ch && !running)show(ch);}
      if(d[1]===22||d[1]===23){
        t[d[1]===22?"start":"length"]=d[2];if(!extraKit && selected===ch)mark(ch);
        return true;
      }
    }
    return false;
  }
  function edit(d){
    const ch=d[5],t=tracks[ch];
    if(extraKit)return;
    if(d.length!==10||selected!==ch||!t||d[6]!==t.slot)return;
    const port=output();if(!port)return;
    if(t.start!==d[7]){t.start=d[7];port.send([176+channels[ch],22,t.start]);port.send([176+channels[ch],86,0]);}
    if(t.length!==d[8]){t.length=d[8];port.send([176+channels[ch],23,t.length]);port.send([176+channels[ch],87,127]);}
  }
  function replace(d){
    endPreview();
    const ch=d[5],t=tracks[ch],port=output();
    if(!port||d.length!==9||!t||ch!==selected||sampleAt(ch)!==d[6]||!rows.some(r=>r.id===d[7]))return;
    if(extraKit){extraKit.refs[ch]=d[7];extraKit.save(ch);void syncFmKit();show(ch,true);return;}
    const channel=channels[ch];t.slot=d[7];port.send([176+channel,8,t.slot]);
    if(!running){port.send([144+channel,60,96]);port.send([128+channel,60,0],performance.now()+140);}
    void syncFmKit();
    show(ch,true);
  }
  function preview(d){
    endPreview();
    const ch=d[5],t=tracks[ch],port=output();
    if(!port||d.length!==9||!t||ch!==selected||sampleAt(ch)!==d[6]||!rows.some(r=>r.id===d[7]))return;
    if(extraKit?.primary){
      const k=extraKit.primary;
      if(!sendKitHit(hitPacket(pack,d[7],96),k.output==="fm1"?k.sounds:undefined) && k.output!=="fm1")
        report("Polyphonic Rhythm renderer unavailable");
      return;
    }
    if(running){report("Stop the Rhythm transport to audition a replacement.");return;}
    const channel=channels[ch];port.send([176+channel,8,d[7]]);port.send([144+channel,60,96]);
    audition={port,ch:channel,slot:t.slot,timer:setTimeout(endPreview,700)};
  }
  async function savePad(d,sourceWav){
    if(d.length!==16)return;
    const [lo,hi,id,ch,slot,dest,inLo,inHi,outLo,outHi]=d.slice(5,-1);
    const start=inLo+128*inHi,end=outLo+128*outHi;
    const message=text=>{
      if(fm.state!=="disconnected")fm.send(cbSysex(70,lo,hi,...encodeAsciiLabel(text,46)));
    };
    if(saving){message("Save already in progress");return;}
    if(!sourceWav || id!==pack || selected!==ch || sampleAt(ch)!==slot || !tracks[dest] || start>=end){
      message("Tap another drum, then return");return;
    }
    try{
      const read=()=>cropRhythmWave(sourceWav,start,end);
      await writePad(id,dest,"Cut "+(slot+1)+" "+start+"-"+end,read,message);
    }catch(e){message(e.panelMessage??e.message);report(e.message);}
  }
  async function writePad(id,dest,stem,readWave,message,sourceCurrent=()=>true){
    if(saving)throw Error("Save already in progress");
    const session=binding,owner=extraKit,target=tracks[dest],priorSlot=sampleAt(dest),port=output();
    if(!port || !session || !target || id!==session.pack)throw Error("Follow the destination Rhythm project first");
    const stillCurrent=()=>sourceCurrent() && binding===session && owner===extraKit && tracks[dest]===target && sampleAt(dest)===priorSlot && output()===port;
    saving=true;
    try{
      const wav=await readWave();
      if(!stillCurrent())throw Error("Project or pad changed");
      const row=await saveRhythmTake(access,id,stem,wav,stillCurrent);
      let active;
      try{active=await settings(true);}catch{
        // Keep the filename in the bridge log, but fit the outcome into the panel reply.
        const error=new Error("Saved "+row.name+". Reconnect to assign the track.");
        error.panelMessage="WAV saved; pad not assigned.";
        throw error;
      }
      if(!stillCurrent() || active.id!==id || active.channels[dest]!==channels[dest]){
        message("WAV saved; pad changed");report("Saved "+row.name+". Pad assignment skipped after a project or device change.");return {...row,assigned:false};
      }
      if(!rows.some(r=>r.id===row.id))rows.push(row);
      sampleCache.set(`${id}:${row.id}`,Promise.resolve(wav));
      peaks.delete(row.id);miniatures.delete(row.id);
      endPreview();
      if(owner){
        owner.refs[dest]=row.id;owner.save(dest);message("Saved to pad "+(dest+1));
        void syncFmKit();
        if(selected===dest)show(dest,true);return {...row,assigned:true};
      }
      for(const [cc,value] of [[8,row.id],[22,0],[86,0],[23,127],[87,127]])
        port.send([176+channels[dest],cc,value]);
      Object.assign(target,{slot:row.id,start:0,length:127});
      message("Saved to pad "+(dest+1));report(row.name+" verified. Save the Rhythm project to keep pad "+(dest+1)+".");
      void syncFmKit();
      if(selected===dest)show(dest,true);
      return {...row,assigned:true};
    }finally{saving=false;}
  }
  function unavailableFmKit(message){
    if(message!==fmKitWarning){fmKitWarning=message;report(message);}
    return false;
  }
  function sendKitHit(packet,required){
    if(!packet || !binding || packet[5]!==binding.pack)return false;
    if(required){
      // One owner for a configured Buddy kit. Leave legacy Rhythm rendering alone.
      if(!fmReady())return unavailableFmKit("Connect the FM-1 to play this kit.");
      if(!fmKitQueued || fmKitPack!==packet[5] ||
        !fmKitSlots.has(packet[6]) || !required.every(slot=>slot===null || fmKitSlots.has(slot)))
        return unavailableFmKit("FM-1 kit is not ready. Check the assigned samples and kit memory.");
      try{fm.send(packet);fmKitWarning="";return true;}
      catch{return unavailableFmKit("Could not send the drum hit to the FM-1.");}
    }
    let sent=false;
    if(fmReady() && fmKitQueued && fmKitPack===packet[5]){
      try{fm.send(packet);sent=true;}catch{}
    }
    const port=output();
    if(port && port===polyPort){
      let polyPacket=packet;
      if(packet.length===12 && polyVersion<2){
        // Keep the hit, Start and Cutoff audible on the original kit renderer.
        polyPacket=hitPacket(packet[5],packet[6],packet[7],packet[8],packet[9]);
        if(!reportedDriveFallback){reportedDriveFallback=true;report("Kit Drive needs renderer v2. Playing the kit with Drive bypassed.");}
      }
      port.send(polyPacket);sent=true;
    }
    return sent;
  }
  return {sourceWave,savePad,padOverview,printPhrase(id,dest,name,readWave,sourceCurrent){
      if(extraKit)throw Error("Select the main drum kit to print onto a Rhythm track.");
      return writePad(id,dest,name,readWave,()=>{},sourceCurrent);
    },selectSlotKit(refs,save){
      extraKit=refs?{refs,save}:null;mapActive=false;
    },usePrimaryPads(k,persist){
      if(extraKit?.primary===k)return;
      extraKit={primary:k,refs:k.pads.map(s=>k.sounds[s]),save(pad){
        k.sounds[k.pads[pad]]=this.refs[pad];
        this.refs=k.pads.map(s=>k.sounds[s]);mapActive=false;persist();
      }};
    },clearPrimaryPads(){
      if(extraKit?.primary){extraKit=null;mapActive=false;selectedSlot=-1;++epoch;loadingRow=false;}
    },binding:()=>binding,formantSeed:()=>binding && channels[7]<16 && channels.filter(ch=>ch===channels[7]).length===1?
      {pack:binding.pack,channel:channels[7],preset:tracks[7].slot<16?tracks[7].slot:127,morph:tracks[7].tune,attack:tracks[7].start}:null,
    sampleRefs:()=>tracks.map(t=>t.slot),sampleList:()=>rows.slice(),sendKitHit,
    resetKitPort(){polyPort=null;},showKit(ch,mask=0,refs,layout){heldMask=mask;kitMap(ch,refs,layout);},
    midiChannelMap:()=>binding?channels.slice():null,
    mixerChannelsReady(){return !!binding && channels.length===8 && channels.every(c=>c<16) && new Set(channels).size===8;},
    trimNative(first,end,percent){
      const port=output();
      if(!port || !binding || !this.mixerChannelsReady())return;
      for(let i=first;i<end;i++)port.send([176+channels[i],29,Math.round(tracks[i].volume*percent/100)]);
    },
    drumNote(track,velocity,ref){const port=output(),ch=channels[track];if(!port||ch==null||ch>15)return;
      const previous=tracks[track]?.slot,flip=velocity && ref!=null && previous!=null && previous!==ref;
      if(flip)port.send([176+ch,8,ref]);
      port.send([velocity?144+ch:128+ch,60,velocity]);
      if(flip)port.send([176+ch,8,previous]);},showDrum:ch=>{mapActive=false;if(tracks[ch])show(ch,true);},packs:async()=>{const {id}=await settings();return (await rhythmDirectory(access)).filter(p=>p.id===id);},
    projects:id=>rhythmProjects(access,id),currentProject:id=>binding?.pack===id?binding.project:null,
    enterKit,leaveKit(){kitEntry=null;},kitDisplayPending:()=>!!kitEntry,syncFmKit,prepareFmKit,debugState:()=>({pack,selected,selectedSlot,running,loadingRow,interactiveCount,fmKitPack,fmKitQueued,fmKitPoolUsed,fmKitSlots:[...fmKitSlots]}),follow,restore,forget,assign,receive,edit,replace,preview,stop,loseLink};
}
