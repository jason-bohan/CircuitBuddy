import {CB_SYSEX_HEADER, cbSysex, encode7bit21, encodeAsciiLabel} from "./sysex.js";
import {isBuddyStateName} from "./rhythm-state-names.js";
import {rhythmPacksBridge} from "./rhythm-packs-bridge.js";
import {bridgeSongInventory} from "./bridge-song-inventory.js";
import {hostedArpPanel} from "./hosted-arp-panel.js";
import {splitKeyboard} from "./split-keyboard.js";
import {formantLive} from "./formant-live.js";
import {engineSlots,fullBassPatch} from "./engine-slots.js";
import {fetchRhythmSample, rhythmDirectory, wavePreview, saveRhythmTake} from "./rhythm-sample.js";
import {readTake,readPCM,writeTrackPCM} from "./take-save.js";
import {rhythmKit,packPcm16Chunks} from "./rhythm-kit.js";
import {liveJacquard} from "./jacquard-live.js";
import {blankPhrase} from "./jacquard-take.js";
import {forwardStart, isRhythm, isScan} from "./scan-midi.js";
import {mixerFeed} from "./mixer-feed.js";
import {rhythmSendReadback} from "./rhythm-send-readback.js";
import {trackTwoBassRoute,trackTwoToken} from "./track-two-bass.js";
import {decodeTrackTwoAssignment,encodeTrackTwoAssignment} from "./track-two-assignment.js";
import {rehearseTrackTwoSwitch} from "./track-two-switch.js";
import {rehearseTrackTwoClock} from "./track-two-clock.js";

const limit=32768;
function encodePeaks(peaks){
  const bytes=[];
  for(let i=0;i<100;i++)
    for(const sample of peaks[Math.floor(i*peaks.length/100)])bytes.push(Math.round((sample+32768)*127/65535));
  return bytes;
}

// A directory read returns all IDs. Keep the snapshot in the bridge so scrolling
// sends at most sixteen names and a row keeps its identity throughout the browse.
function directoryPages(read){
  let cached;
  return async function* packets(kind,pack,request){
    const paged=request.length===7, page=request[6];
    if(!paged || request[5]!==2 || cached?.kind!==kind || cached.pack!==pack){
      const rows=await read(kind===0?undefined:pack);
      cached={kind,pack,rows:kind===0?rows:rows.filter(row=>!isBuddyStateName(row.name))};
    }
    const rows=cached.rows;
    if(rows.length>128)throw Error("Directory exceeds 128 entries.");
    let first=0,end=rows.length;
    if(paged){
      const actual=Math.min(page,Math.max(0,Math.ceil(rows.length/16)-1));
      first=16*actual;end=Math.min(first+16,end);
      yield [37,[rows.length&127,rows.length>>7,actual]];
    }
    for(const {id,name} of rows.slice(first,end))yield [32,[id,...encodeAsciiLabel(name,95)]];
    yield [35,[]];
  };
}
export async function* samplePackets(wav, preview=false, region=null, overviewOnly=false, drumEditor=false) {
  const {rate,count,peaks,pcmOffset}=wavePreview(wav,100);
  if(region && (!Number.isInteger(region[0]) || !Number.isInteger(region[1]) || region[0]<0 || region[1]>127 || region[0]>=region[1]))
    throw Error("Invalid selection.");
  const first=region?Math.floor(count*region[0]/127):0;
  const last=region?Math.ceil(count*region[1]/127):preview?Math.min(count,rate):count;
  const sourceFrames=last-first;
  const duration=sourceFrames/rate;
  const targetRate=region?22050:Math.min(rate,preview?12000:24000,Math.floor(limit/duration));
  if(region && Math.round(duration*targetRate)>limit)throw Error("Shorten selection");
  const frames=overviewOnly?0:region?Math.max(1,Math.round(duration*targetRate)):(drumEditor || targetRate>=8000)?Math.min(limit, Math.round(duration*targetRate)):0;
  const overview=encodePeaks(peaks);
  yield [33,[...encode7bit21(frames),...encode7bit21(targetRate),...overview]];
  if(!frames)return;
  // Resample the audition copy with the browser's band-limited resampler.
  const renderRate=Math.max(8000,targetRate);
  const ctx=new OfflineAudioContext(1,frames,renderRate);
  const src=ctx.createBufferSource();src.buffer=ctx.createBuffer(1,sourceFrames,rate);
  const data=src.buffer.getChannelData(0),view=new DataView(wav.buffer,wav.byteOffset,wav.byteLength);
  for(let i=0;i<sourceFrames;i++)data[i]=view.getInt16(pcmOffset+2*(first+i),true)/32768;
  if(renderRate!==targetRate)src.playbackRate.value=renderRate/targetRate;
  src.connect(ctx.destination);src.start();
  const pcm=(await ctx.startRendering()).getChannelData(0);
  const samples=new Int16Array(pcm.length);
  for(let i=0;i<pcm.length;i++)samples[i]=Math.round(Math.max(-1,Math.min(32767/32768,pcm[i]))*32768);
  for(const chunk of packPcm16Chunks(samples))yield [34,chunk];
}
export async function connectBridge(report, onScan = ()=>{}, onTake=()=>{}, onKit=()=>{}, onRecorder=()=>{}, {lengthMode,onMode,onTrackTwoBass,onTrackTwoPlayback,onHostedArpReturn,onHostedArpRoute,onTransport,onLink,onProjectChange,onSongInventory,onSongInventoryInvalidated,trackTwoPicker=false}={}) {
  const access=await navigator.requestMIDIAccess({sysex:true});
  const fm=ports=>[...ports.values()].find(p=>/CircuitBuddy FM-1/i.test(p.name)&&p.state==="connected");
  const input=fm(access.inputs),output=fm(access.outputs);
  if(!input||!output)throw Error("Connect an FM-1 running CircuitBuddy, then retry.");
  await Promise.all([input.open(),output.open()]);
  let latest,editorSource,takeOffer,queue=Promise.resolve(),ack,live=true,trackProtocol=false;
  let rhythm,rhythmOutput,rhythmListener,rhythmGeneration=0,trackTwoBass,recorder;
  let rhythmPlaying=false,stopBlocked=false;
  const transportState=()=>({playing:rhythmPlaying,stopBlocked});
  const isStopBlockedError=error=>{
    const message=error?.message||String(error||"");
    return error?.code==="RHYTHM_DIRECTORY_BEGIN_REFUSED" ||
      /Stop the Rhythm|Stop Rhythm|refused to open the file browser|refreshing packs/i.test(message);
  };
  const playbackEnabled=trackTwoPicker || typeof onTrackTwoPlayback==="function";
  let pickerFocus=false,pickerOffer=null,pickerActions;
  function retirePicker(){pickerOffer=null;pickerFocus=false;}
  const pickPacket=(op,token,...end)=>cbSysex(111,op,1,4,...token,...end);
  function pickerCurrent(offer){
    return live && pickerFocus && pickerOffer===offer && offer.binding===trackTwoProject() &&
      offer.portGeneration===rhythmGeneration && input.state==="connected" && output.state==="connected";
  }
  async function openPicker(){
    const binding=trackTwoProject();
    if(!binding || !pickerActions || !pickerFocus){
      console.info("[fm1-bridge] openPicker skip",{binding,hasActions:!!pickerActions,pickerFocus});
      if(!binding && pickerFocus)report("Follow the current Rhythm project before choosing a Track 2 engine.");
      return;
    }
    if(!pickerActions.changeable()){console.info("[fm1-bridge] openPicker not changeable");report("Stop the Rhythm (or wait for SD save/restore) before choosing a Track 2 engine.");return;}
    const offer=(pickerOffer??={binding,portGeneration:rhythmGeneration,issued:new Set()});
    if(!pickerCurrent(offer) || offer.opening || offer.choosing){
      console.info("[fm1-bridge] openPicker skip offer",{current:pickerCurrent(offer),opening:!!offer.opening,choosing:!!offer.choosing});
      return;
    }
    // Firmware may still show the first offer, or have dismissed it locally.
    // Keep issued IDs for this focus until one is chosen or focus changes.
    if(offer.issued.size>=32){report("Choose on the FM-1, or switch away from Track 2 and back.");return;}
    offer.opening=true;
    try{
      const ready=await trackTwoBass.waitForCapability();
      if(!pickerCurrent(offer)){console.info("[fm1-bridge] openPicker stale after cap",{ready});return;}
      if(!pickerActions.changeable()){console.info("[fm1-bridge] openPicker not changeable after cap",{ready});report("Stop the Rhythm before choosing a Track 2 engine.");return;}
      if(!ready){console.info("[fm1-bridge] openPicker no firmware reply");report("Track 2 picker did not get a firmware reply. Hold Track 2 to retry.");return;}
      const token=trackTwoToken();
      console.info("[fm1-bridge] sending cmd 111 op 5",token);
      output.send(pickPacket(5,token));
      offer.issued.add(token.join(","));
    }catch(e){console.info("[fm1-bridge] openPicker error",e);if(pickerCurrent(offer))report("Could not open the Track 2 picker.");}
    finally{offer.opening=false;}
  }
  function receivePicker(data){
    if(!trackTwoPicker || data.length!==14 || !CB_SYSEX_HEADER.every((b,i)=>data[i]===b) ||
       data[4]!==111 || data[5]!==6 || data[6]!==1 || data[7]!==4 || data[13]!==247)return false;
    const offer=pickerOffer,token=Array.from(data.slice(8,12)),choice=data[12];
    if(!offer || !pickerCurrent(offer) || offer.choosing || choice>1 || !offer.issued.has(token.join(",")))return true;
    offer.issued.clear();offer.choosing=true;
    const deadline=performance.now()+4500;
    const valid=()=>pickerCurrent(offer) && performance.now()<deadline;
    pickerActions.choose(choice,valid).catch(()=>false).then(ok=>{
      offer.choosing=false;
      if(!pickerCurrent(offer))return;
      try{output.send(pickPacket(7,token,ok?choice:2));}
      catch{report("The FM-1 did not receive the Track 2 result.");}
    });
    return true;
  }
  const trackTwoProject=()=>rhythm?.state==="connected" && rhythmOutput?.state==="connected" ? kit.binding() : null;
  const hostedArp=hostedArpPanel({
    sendPanel:m=>{if(live && output.state==="connected")output.send(m);},
    source:()=>formant.arpSource(),focus:()=>formant.arpFocus(),
    target:i=>slots.arpReturnTarget(i),onReturn:onHostedArpRoute,
  });
  const songInventory=bridgeSongInventory({access,canScan:()=>live && !archiveJob && !restoreJobs,
    onInvalidated:onSongInventoryInvalidated});
  const packs=rhythmPacksBridge({
    send:m=>{
      if(live && input.state==="connected" && output.state==="connected"){
        output.send(m);
        if(m[4]===113 && m[5]===2){
          const flags=m[12];
          if(flags&2){
            stopBlocked=true;
            report("Stop Rhythm to refresh packs.");
            onTransport?.(transportState());
          }else if((flags&1) && !(flags&6) && stopBlocked){
            stopBlocked=false;
            onTransport?.(transportState());
          }
        }
      }
    },
    readCatalogue:async(pair,permit)=>{
      try{
        const rows=await rhythmDirectory(access,undefined,{pair,permit});
        if(stopBlocked){
          stopBlocked=false;
          onTransport?.(transportState());
        }
        return rows;
      }catch(e){
        if(isStopBlockedError(e) || rhythmPlaying){
          stopBlocked=true;
          report("Stop Rhythm to refresh packs.");
          onTransport?.(transportState());
        }
        throw e;
      }
    },
    canScan:()=>live && !archiveJob && !restoreJobs,
  });
  function syncHostedArp(){hostedArp.refresh();hostedArp.panelFocus(formant.arpFocus());}
  const formant=formantLive(m=>{if(output.state==="connected")output.send(m);},
    m=>{if(rhythmOutput?.state==="connected")rhythmOutput.send(m);},
    (slot,cc,value,previous)=>slots.hostedControl(slot,cc,value,previous),report,syncHostedArp,()=>slots.track8StatusChanged());
  const kit=rhythmKit(access,output,report,()=>{
    if(latest?.[2]===6)latest=undefined;
    editorSource=undefined;
    retirePicker();
    trackTwoBass?.refresh();
    recorder?.trackTwoRebind();
    hostedArp.disable();
    formant.bind(kit.formantSeed(),kit.binding()?.pack??null);
    slots.project();publishMixerRoutes();syncRhythmSends();
  },()=>{
    // A remap can make the former Formant channel a different track.
    formant.bind(kit.formantSeed(),kit.binding()?.pack??null);publishMixerRoutes();syncRhythmSends();
  },session=>{
    // 107/10 resets only FM-1 Buddy trims for this exact followed project.
    // The resulting 107/9 report is read-only; do not send Rhythm CC29 here.
    if(!live || kit.binding()!==session || rhythm?.state!=="connected" ||
       rhythmOutput?.state!=="connected" || input.state!=="connected" || output.state!=="connected")return;
    output.send(cbSysex(107,10,session.pack,session.project));
  },change=>{
    if(live)onProjectChange?.(change);
  });
  if(playbackEnabled || typeof onTrackTwoBass==="function"){
    trackTwoBass=trackTwoBassRoute({
      send:message=>output.send(message),
      online:()=>live && input.state==="connected" && output.state==="connected",
      canClear:()=>live && output.state==="connected",
      project:trackTwoProject,
    });
  }
  const keyboard=splitKeyboard(m=>output.send(m),m=>recorder.receiveFM(m),data=>start({data}),report,
    m=>recorder.splitPrimary(m[1],m[2],slots.primarySplit));
  let mixerOpen=false,mixerTypes=[],nativeMask=-1,pendingMixerSlot=-1;
  // Buddy Mixer state for web/mixer.html; polls 107/7 only while a mixer view is open.
  const mixerView=mixerFeed({request:()=>{if(live && output.state==="connected")output.send(cbSysex(107,7));},
    trims:()=>{if(live && output.state==="connected")output.send(cbSysex(107,9));},
    trim:(slot,delta)=>{if(live && mixerOpen && output.state==="connected")output.send(cbSysex(107,3,slot,64+delta));}});
  const rhythmSends=rhythmSendReadback(snapshot=>mixerView.sends(snapshot));
  function syncRhythmSends(){
    const ready=live && rhythm?.state==="connected" && rhythmOutput?.state==="connected" &&
      input.state==="connected" && output.state==="connected";
    rhythmSends.bind(ready?kit.binding():null,ready?kit.midiChannelMap():null);
  }
  function publishMixerRoutes(){
    const enabled=!!rhythmOutput && kit.mixerChannelsReady();
    const kitCount=mixerTypes.filter(t=>t===1).length;
    let mask=enabled && kitCount===1 && mixerTypes[0]===1?1:0;
    if(enabled && formant.ownsTrack8()){
      const slot=mixerTypes.indexOf(8);
      if(slot>=0)mask|=1<<slot;
    }
    if(mask!==nativeMask){nativeMask=mask;output.send(cbSysex(107,5,mask&127,mask>>7));mixerView.mask(mask);}
  }
  function sendRack(m){
    // Restore can force a native rack reset at the same project binding.
    // Retire the opt-in lane before queuing that reset; binding alone can't
    // tell callers that they now need to arm again.
    if(trackTwoBass && m.length===9 && CB_SYSEX_HEADER.every((byte,i)=>m[i]===byte) &&
       m[4]===80 && m[7]===1 && m[8]===247){retirePicker();trackTwoBass.clear();}
    mixerView.sent(m);
    output.send(m);
  }
  const slots=engineSlots({fm:{send:sendRack},kit,report,lengthMode,onMode,hosted:formant,onReassign:hostedArp.retireSlot,onRack:data=>{keyboard.rack(data);mixerView.rack(data);mixerTypes=data.filter((_,i)=>i%3===0);output.send(cbSysex(87,...data));publishMixerRoutes();hostedArp.refresh();},
    trackProtocol:()=>trackProtocol,transport:start=>recorder.transport(start),onJumpCR:(job,confirmed)=>recorder.jumpCR(job,confirmed),
    readClip:(slot,rev,count)=>readPCM(input,output,rev,count,slot),
    writeClip:(slot,id,pcm,current)=>writeTrackPCM(input,output,slot,id,pcm,current)});
  let lastStopAt=null;
  function panic(){
    keyboard.close();
    slots.panic();
    if(live && output.state==="connected"){
      output.send([0xbe,123,0]);
      output.send([0xbc,123,0]);
    }
    if(live && rhythmOutput?.state==="connected"){
      for(let ch=0;ch<16;ch++)rhythmOutput.send([0xb0+ch,123,0]);
    }
  }
  onKit(Object.assign(kit,{rack:slots,panic,transportState}));
  recorder=liveJacquard({fm:output,report,slots,lengthMode,onMode,trackTwoPlayback:playbackEnabled,binding:()=>kit.binding(),
    ports:()=>({input:rhythm,output:rhythmOutput})});
  let archiveJob=null,restoreJobs=0;
  function archive(){
    if(recorder.parked())return Promise.reject(Error("Return Track 2 to WTS before saving the legacy archive."));
    if(!archiveJob){
      const generation=rhythmGeneration,project=kit.binding();
      const current=()=>live && generation===rhythmGeneration && project===kit.binding() &&
        rhythm?.state==="connected" && rhythmOutput?.state==="connected";
      archiveJob=recorder.archive(access,current).finally(()=>{archiveJob=null;});
    }
    return archiveJob;
  }
  onRecorder({mode:value=>slots.mode(value)||recorder.mode(value),inputTrigger:()=>slots.inputTrigger()||recorder.inputTrigger(),panic,archive,async restore(){
    restoreJobs++;
    try{return await recorder.restore(access);}finally{restoreJobs--;}
  }});
  let directory=directoryPages(pack=>rhythmDirectory(access,pack));
  async function serve(request){
    const [lo,hi,kind,pack,slot]=request;
    let seq=0;
    async function send(cmd,data){
      for(let attempt=0;attempt<3;attempt++){
        if(latest!==request||!live)throw Error("Selection changed.");
        const received=await new Promise((resolve,reject)=>{
          const timer=setTimeout(()=>resolve(false),550);
          const finish=received=>{clearTimeout(timer);resolve(received);};
          ack={lo,hi,seq,finish:()=>finish(true),cancel:()=>finish(false)};
          try{output.send(cbSysex(cmd,lo,hi,seq&127,seq>>7,...data));}
          catch(e){clearTimeout(timer);reject(e);}
        });
        ack=undefined;
        if(latest!==request||!live)throw Error("Selection changed.");
        if(received){seq++;return;}
      }
      throw Error("FM-1 stopped acknowledging. Press EDIT to retry.");
    }
    let heartbeat;
    try{
      if(latest!==request||!live)return;
      heartbeat=setInterval(()=>{
        if(live && latest===request && output.state==="connected")output.send(cbSysex(18,lo,hi));
      },2000);
      report(kind<2?"Reading names from the Rhythmâ€¦":"Reading sample audioâ€¦");
      if(kind<2){
        for await(const [cmd,data] of directory(kind,pack,request))await send(cmd,data);
        if(stopBlocked){stopBlocked=false;onTransport?.(transportState());}
        report("Directory ready on the FM-1.");
      }else if(kind>=2 && kind<=6){
        const wav=kind===6?await kit.sourceWave(pack,slot):await fetchRhythmSample(access,pack,slot);
        if(latest!==request||!live)return;
        for await(const [cmd,data] of samplePackets(wav,kind===3,kind===5?request.slice(6,8):null,kind===4,kind===6))await send(cmd,data);
        await send(35,[]);
        if(latest!==request || !live)return;
        if(kind===6)editorSource={request,wav};
        report(kind===3?"Preview on the FM-1.":"Waveform ready on the FM-1.");
      }
    }catch(e){
      if(latest!==request||!live)return;
      const blocked=isStopBlockedError(e) || rhythmPlaying;
      const message=blocked?"Stop Rhythm to refresh packs.":e.message;
      if(blocked){
        stopBlocked=true;
        onTransport?.(transportState());
      }
      report(message);
      try{await send(36,encodeAsciiLabel(message,95));}catch{/* The FM-1 has its own timeout. */}
    }finally{clearInterval(heartbeat);}
  }
  function receive({data,currentTarget}){
    if((data[0]&240)===176 && data[1]===123){panic();return;}
    if(currentTarget===input && (receivePicker(data) || trackTwoBass?.receive(data) || hostedArp.packet(data) || packs.packet(data)))return;
    if(data[4]===107 && data.at(-1)===247 && CB_SYSEX_HEADER.every((b,i)=>data[i]===b)){
      mixerView.message(data);
      if(data.length===8 && data[5]===4 && data[6]<2){
        mixerOpen=!!data[6];
        if(!mixerOpen)pendingMixerSlot=-1;
      }
      if(data.length===9 && data[5]===6 && data[6]<8 && data[7]<=100 && (nativeMask&(1<<data[6]))){
        if(mixerTypes[data[6]]===8 && formant.ownsTrack8())kit.trimNative(7,8,data[7]);
        if(mixerTypes[data[6]]===1)kit.trimNative(0,formant.ownsTrack8() || mixerTypes.includes(8)?7:8,data[7]);
      }
      return;
    }
    if(formant.fm(data)){
      if(data[0]===158 || data[0]===142)slots.receiveFM(data);
      return;
    }
    if(data.length===7 && CB_SYSEX_HEADER.every((b,i)=>data[i]===b) && data[4]===83 && data[5]===1 && data[6]===247){
      trackProtocol=true;return;
    }
    keyboard.octaveReport(data);
    keyboard.acknowledged(data);
    if(slots.receiveFM(data)||recorder.receiveFM(data))return;
    if(isScan(data)){onScan(data[2]);return;}
    if(!CB_SYSEX_HEADER.every((b,i)=>data[i]===b)||data.at(-1)!==247)return;
    if(data[4]===90 && data.length===14 && editorSource && editorSource.request===latest){
      const [lo,hi,,pack,slot]=latest;
      const from=data[9]+128*data[10],to=data[11]+128*data[12];
      if(data[5]===lo && data[6]===hi && data[7]===pack && data[8]===slot && from<to){
        const {peaks}=wavePreview(editorSource.wav,100,from,to);
        output.send(cbSysex(91,...data.slice(5,-1),...encodePeaks(peaks)));
      }
      return;
    }
    if(data[4]===92 && data.length===9){kit.padOverview(data);return;}
    if(data[4]===60 && data.length===7){kit.showDrum(data[5]);return;}
    if(data[4]===69 && data.length===16){
      const [lo,hi,pack,,slot]=data.slice(5,10);
      if(editorSource && editorSource.request===latest && latest[0]===lo && latest[1]===hi &&
          latest[3]===pack && latest[4]===slot){
        const source=editorSource;
        if(source.saving)return;
        source.saving=true;
        kit.savePad(data,source.wav).catch(e=>report(e.message)).finally(()=>{source.saving=false;});
      }else{
        const retry="Tap another drum, then return";
        output.send(cbSysex(70,lo,hi,...encodeAsciiLabel(retry,95)));report(retry);
      }
      return;
    }
    if(data[4]===54){kit.edit(data);return;}
    if(data[4]===55){kit.preview(data);return;}
    if(data[4]===56){kit.replace(data);return;}
    if(data[4]===48 && data.length===12){
      const rev=Array.from(data.slice(5,7)),count=data[7]+128*data[8]+16384*data[9];
      const offer=takeOffer={},generation=rhythmGeneration;
      const isCurrent=()=>live && takeOffer===offer && generation===rhythmGeneration &&
        input.state==="connected" && output.state==="connected" &&
        rhythm?.state==="connected" && rhythmOutput?.state==="connected";
      const requireCurrent=()=>{
        if(!isCurrent())throw Error("Take or connection changed. Reconnect if needed and press SAVE again.");
      };
      const readWave=async()=>{
        requireCurrent();
        const wav=await readTake(input,output,rev,count);
        requireCurrent();
        return wav;
      };
      onTake({pack:data[10],isCurrent,packs:async()=>{
        requireCurrent();
        const rows=await rhythmDirectory(access);
        requireCurrent();
        return rows;
      },readWave,save:async(pack,name)=>{
        const wav=await readWave();
        const row=await saveRhythmTake(access,pack,name,wav,isCurrent);
        // An already-started write may finish. Only acknowledge it to the
        // device that requested it, without replacing a newer take's status.
        if(isCurrent()){
          try{output.send(cbSysex(51,...rev,...encodeAsciiLabel("Saved "+row.name,95)));}
          catch{/* The verified SD file still counts if the FM-1 dropped. */}
        }
        return row;
      }});
    }
    if(data[4]===17 && data.length===10 && ack && data[5]===ack.lo && data[6]===ack.hi && (data[7]+128*data[8])===ack.seq)ack.finish();
    if(data[4]===16 && (data[7]===5 ? data.length===14 : (data[7]<=4 || data[7]===6) && (data.length===11||data.length===12||data[7]<2 && data.length===13 && data[11]<8))){
      if(data[7]===6 && kit.kitDisplayPending?.())return;
      const request=Array.from(data.slice(5,-1));
      latest=request;editorSource=undefined;queue=queue.then(()=>serve(request));
    }
  }
  input.addEventListener("midimessage",receive);
  function start({data}){
    if((data[0]&240)===176 && data[1]===123){panic();return;}
    if(data[0]===252){
      const now=performance.now();
      if(lastStopAt!==null && now-lastStopAt<400){lastStopAt=null;panic();}
      else lastStopAt=now;
    }else if(data[0]===250 || data[0]===251)lastStopAt=null;
    if(data.length===3 && data[0]===175 && data[1]===75){
      if(data[2]===1 && !archiveJob && live && rhythm?.state==="connected" && rhythmOutput?.state==="connected"){
        const generation=rhythmGeneration,project=kit.binding();
        const current=()=>live && generation===rhythmGeneration && kit.binding()===project;
        report("Saving Buddy kit and engine parts to SD…");
        archive().then(row=>{
          if(current())report("Verified Buddy archive "+row.name+". Use native Save twice for native project edits.");
        }).catch(e=>{if(current())report("Buddy archive save failed: "+e.message);});
      }
      return;
    }
    if(data[0]===175 && data[1]===92 && (!live || !rhythm ||
       rhythm.state!=="connected" || input.state!=="connected" || output.state!=="connected"))return;
    let dashboard=false;
    if(data.length===3 && data[0]===175 && data[1]===93){
      // The module distinguishes a Sample track button from a Note page button.
      if(data[2]===0 && kit.enterKit?.()){
        if(latest?.[2]===6)latest=undefined;
        editorSource=undefined;
      }
      pendingMixerSlot=-1;
      if(!mixerOpen || data[2]>=16)return;
      const slot=data[2]&7;
      if(data[2]<8){pendingMixerSlot=slot;return;} // Sample sends its engine selection next.
      if(slot!==1)retirePicker();
      data=[175,119,slot?8+slot:1]; // Note normally uses this key for a page.
      dashboard=true;
    }
    if(data.length===3 && data[0]===175 && data[1]===119 && data[2]>=1 && data[2]<=15){
      if(data[2]>=9)kit.leaveKit?.();
      const slot=data[2]>=9?data[2]-8:0;
      // Earlier modules also identify slots 2–8 unambiguously in Sample view.
      dashboard=mixerOpen && (dashboard || pendingMixerSlot===slot || data[2]>=9);
      pendingMixerSlot=-1;
      if(dashboard){mixerOpen=false;output.send(cbSysex(107,1));}
    }
    if(data.length===3 && data[0]===175 && data[1]===95 && data[2]===1){
      output.send(cbSysex(107,1));return;
    }
    if(data.length===3 && data[0]===175 && data[1]===94){
      const packed=data[2];
      if(packed<64)output.send(cbSysex(107,2,packed>>3,packed&7));
      return;
    }
    if(data.length===3 && data[0]===175 && data[1]>=48 && data[1]<56){
      const slot=data[1]-48;
      if(live && mixerOpen && rhythm?.state==="connected" && output.state==="connected" &&
         kit.binding() && slot>=2 && mixerTypes[slot]===2 && data[2]>0 && data[2]<128)
        output.send(cbSysex(107,8,slot,data[2]));
      return; // a held-Mixer turn must never fall through to level or an editor
    }
    if(data.length===3 && data[0]===175){
      const control=data[1],slot=control===96?0:control===111?1:control-80;
      if(slot>=0 && slot<8 && (mixerOpen || (control>=80 && control<=87))){
        if(mixerOpen){output.send(cbSysex(107,3,slot,data[2]));mixerView.knob(slot);}
        // Mixer closed: on Formant these are native synth macros, not sample filters.
        else if(!formant.turn(data) && slots.kitFocused()){
          const param=control===84?"drive":control===86?"cutoff":null;
          if(param)slots.editFocusedKitSound(param,data[2]-64);
        }
        return;
      }
      if(control===110)output.send(cbSysex(107,4)); // recover after reconnect
    }
    if(formant.rhythm(data)){publishMixerRoutes();return;}
    if(keyboard.receive(data))return;
    if(data[0]===175 && data[1]===119 && data[2]>=10 && data[2]<=15)kit.receive(data);
    if(slots.receiveCR(data,dashboard)){if(data[0]===175 && data[1]===119)recorder.receiveCR(data);return;}
    if(recorder.receiveCR(data))return;
    if(data[0]===0xad){output.send(data);return;}
    if(!kit.receive(data))forwardStart(rhythm,output,data);
  }
  let linkState;
  const reportLink=state=>{
    if(linkState===state)return;
    linkState=state;
    onLink?.(state);
  };
  function refreshRhythm(){
    trackTwoBass?.refresh();
    const connected=ports=>[...ports.values()].find(p=>isRhythm(p)&&p.state==="connected");
    hostedArp.attach(connected(access.inputs),connected(access.outputs));
    const fmOnline=input.state==="connected" && output.state==="connected";
    const nextOutput=fmOnline?connected(access.outputs):undefined;
    const next=nextOutput?connected(access.inputs):undefined;
    const pairedOutput=next?nextOutput:undefined;
    // A Web MIDI device can lose one port before the other. Stop routing its
    // pads and release held notes until both halves of the link are back.
    if(!fmOnline)reportLink("fm1-disconnected");
    else if(!next)reportLink("rhythm-disconnected");
    if(next===rhythm && pairedOutput===rhythmOutput)return;
    lastStopAt=null;
    rhythmPlaying=false;
    stopBlocked=false;
    const generation=++rhythmGeneration;
    retirePicker();
    trackTwoBass?.clear();
    formant.bind(null);
    latest=editorSource=undefined;
    ack?.cancel();
    const hadRhythm=!!rhythm;
    if(hadRhythm){if(output.state==="connected")keyboard.close();recorder.invalidate();}
    kit.resetKitPort();
    rhythm?.removeEventListener("midimessage",rhythmListener);
    rhythm=next;rhythmOutput=pairedOutput;packs.attach(rhythm,rhythmOutput);songInventory.attach(rhythm,rhythmOutput);directory=directoryPages(pack=>rhythmDirectory(access,pack));
    const current=()=>live && generation===rhythmGeneration;
    const source=rhythm;
    rhythmListener=event=>{
      if(!current() || event.currentTarget!==source || source.state!=="connected" ||
         rhythmOutput?.state!=="connected" || input.state!=="connected" || output.state!=="connected")return;
      packs.observe(source,event.data);
      songInventory.observe(source,event.data);
      const d=event.data;
      if(d.length===1 && (d[0]===250 || d[0]===251)){
        if(!rhythmPlaying){rhythmPlaying=true;onTransport?.(transportState());}
      }else if(d.length===1 && d[0]===252){
        const wasPlaying=rhythmPlaying,wasBlocked=stopBlocked;
        rhythmPlaying=false;
        stopBlocked=false;
        if(wasBlocked)report("Rhythm stopped. Ready to refresh packs.");
        if(wasPlaying || wasBlocked)onTransport?.(transportState());
      }
      if(hostedArp.rhythm(source,event.data)||rhythmSends.receive(event.data))return;
      const track=d.length===3 && d[0]===175 && d[1]===119;
      if(trackTwoPicker && (track || d[0]===207))retirePicker();
      start(event);
      // A saved-project choice is not evidence of the currently applied project.
      if(d.length===2 && d[0]===0xcf && d[1]<128)onProjectChange?.({queued:d[1]>=64});
      // Decode the physical Track 2 hold gesture after the normal rack/recorder
      // routes have settled. A Track 2 tap (AF 77 09) only focuses Track 2.
      const t2Hold=d.length===3 && d[0]===175 && d[1]===108 && d[2]===7;
      if(trackTwoPicker && t2Hold){console.info("[fm1-bridge] opening Track 2 picker","hold-2");pickerFocus=true;void openPicker();}
    };
    rhythm?.addEventListener("midimessage",rhythmListener);
    if(hadRhythm)kit.loseLink();else kit.stop();
    if(rhythm){
      reportLink("rhythm-connecting");
      rhythm.open().then(()=>{
        if(!current() || rhythm.state!=="connected" || rhythmOutput?.state!=="connected"
           || input.state!=="connected" || output.state!=="connected")return;
        reportLink("connected");
        return kit.restore().then(()=>{if(current())slots.project();});
      },e=>{
        if(current()){
          reportLink("rhythm-unavailable");
          report(e.message);
        }
      }).catch(e=>{if(current())report(e.message);});
    }
  }
  refreshRhythm();
  output.send(cbSysex(55,127));output.send(cbSysex(107,4));output.send(cbSysex(107,9));
  access.addEventListener("statechange",refreshRhythm);
  output.send(cbSysex(5,1,1,1,1,1,1,1));
  report(trackTwoPicker?"Track 2 pilot connected. Stop the Rhythm, then hold Track 2.":
    "Connected. Press EDIT on the FM-1 to browse the Rhythm.");
  if(playbackEnabled){
    // Opt-in bridge pilot: no default traffic or Save integration.
    // Raw arm/note calls aren't exposed on this connection, so playback has
    // one owner. The common file lock also fences an in-flight legacy save.
    const switcher=rehearseTrackTwoSwitch({project:trackTwoProject,bass:trackTwoBass,
      wtsNote:(pitch,velocity)=>output.send([velocity?158:142,pitch,velocity])});
    const changeable=()=>live && !archiveJob && !restoreJobs && recorder.switchable();
    let transitioning=false,bassConfirmation,bassDraft;
    function draftFor(scope){
      if(bassDraft && (bassDraft.scope!==scope || bassDraft.epoch!==trackTwoBass.generation()))bassDraft=null;
      return bassDraft;
    }
    async function transition(unavailable,run,permit=()=>true){
      const scope=trackTwoProject(), portGeneration=rhythmGeneration;
      if(transitioning || !scope || !changeable() || !permit())return unavailable;
      const epoch=trackTwoBass.generation(), interval=recorder.stoppedInterval();
      const connected=()=>live && rhythmGeneration===portGeneration && trackTwoProject()===scope &&
        input.state==="connected" && output.state==="connected";
      const current=()=>connected() && changeable() && recorder.stoppedInterval()===interval && permit();
      transitioning=true;
      try{
        return await navigator.locks.request("circuitbuddy-rhythm-files",()=>
          current() && trackTwoBass.generation()===epoch ? run(scope,current,connected) : unavailable);
      }finally{transitioning=false;}
    }
    const confirmedBass=()=>recorder.parked() && !!bassConfirmation &&
      bassConfirmation.owner===switcher.generation() &&
      bassConfirmation.epoch===trackTwoBass.generation();
    const playback=Object.freeze({
      probe:trackTwoBass.probe,
      inspectNative:trackTwoBass.inspectNative,
      captureBassKeys(onEdge){
        return transition(null,async(_scope,current)=>{
          if(!confirmedBass())return null;
          const capture=await trackTwoBass.captureKeys(onEdge);
          if(capture && (!current() || !confirmedBass())){capture.cancel();return null;}
          return capture;
        });
      },
      readBassPatch(){
        return transition(null,async(_scope,current)=>{
          if(!confirmedBass())return null;
          const patch=await trackTwoBass.inspectPatch();
          return current() && confirmedBass()?patch:null;
        });
      },
      async selectBass(bytes,permit){
        if(bytes!==undefined && !(bytes instanceof Uint8Array))return false;
        const imported=bytes?.slice();
        return transition(false,async(scope,current,connected)=>{
          if(!trackTwoBass.ready())return false;

          const before=switcher.generation(), draft=draftFor(scope);
          // Old or already armed peers are left exactly as found. Version 1
          // only tells us a write is understood, not that it took effect.
          const preflight=await trackTwoBass.inspectNative();
          if(preflight?.armed!==false || !current() || switcher.generation()!==before)return false;
          let candidate=imported;
          if(!candidate){
            const legacy=await recorder.trackTwoSnapshot();
            if(!legacy || !current() || switcher.generation()!==before)return false;
            try{
              candidate=encodeTrackTwoAssignment({scope,legacy,assignment:{
                kind:"bass",patch:draft?.patch ?? fullBassPatch([62,38,0,0]),phrase:draft?.phrase ?? blankPhrase(),
              }});
            }catch{return false;}
          }
          const {assignment}=decodeTrackTwoAssignment(candidate,scope);
          const armed=await switcher.restoreBass(()=>candidate,run=>{
            // Mask all legacy WTS sources before the arm. During readback the
            // parked clock is silent, even if the musician starts transport.
            if(!current() || switcher.generation()!==before || !recorder.parkTrackTwo(()=>{}))return false;
            return run();
          });
          if(!armed)return false;
          const owner=switcher.generation(), armedEpoch=trackTwoBass.generation();
          const status=await trackTwoBass.inspectNative();
          if(status?.armed===true && current() && switcher.generation()===owner){
            const clock=rehearseTrackTwoClock(switcher,owner,assignment.phrase);
            if(recorder.parkTrackTwo(clock)){
              bassConfirmation={owner,epoch:trackTwoBass.generation(),phrase:assignment.phrase};
              bassDraft=null;
              return true;
            }
          }
          // Never report success or resume the old sound after an
          // unconfirmed write. The stopped switch-back can verify clearance.
          if(connected()){
            const retain=draft && draft===draftFor(scope) && trackTwoBass.generation()===armedEpoch;
            switcher.recoverWts();
            if(retain)draft.epoch=trackTwoBass.generation();
          }
          return false;
        },permit);
      },
      async selectWts(permit){
        return transition(null,async(scope,current)=>{
          if(!recorder.parked())return null;
          let draft=draftFor(scope);
          if(confirmedBass()){
            const patch=await trackTwoBass.inspectPatch();
            // Avoid cutting the live sound if we cannot safely keep its edits.
            if(!patch || !current() || !confirmedBass())return null;
            draft={scope,patch,phrase:bassConfirmation.phrase};
          }
          const legacy=switcher.recoverWts();
          // Our own clear advances the route epoch; an unrelated reset must
          // never carry the draft forward to a different native connection.
          if(draft){
            draft.epoch=trackTwoBass.generation();
            bassDraft=draft;
          }
          const generation=switcher.generation();
          let status=await trackTwoBass.inspectNative();
          if(!current() || switcher.generation()!==generation)return null;
          if(status?.armed===true){
            // A previous clear may have been dropped. Re-send only while
            // parked and to the same still-connected project and native port.
            draft=draftFor(scope);
            trackTwoBass.reassertClear();
            if(draft)draft.epoch=trackTwoBass.generation();
            const retry=switcher.generation();
            status=await trackTwoBass.inspectNative();
            if(!current() || switcher.generation()!==retry)return null;
          }
          return status?.armed===false && recorder.resumeWts()?legacy:null;
        },permit);
      },
    });
    if(trackTwoPicker)pickerActions={
      changeable,
      async choose(choice,permit){
        if((choice===0 && !recorder.parked()) || (choice===1 && confirmedBass())){
          // Confirm a no-op too. The native bit alone cannot prove Bass owns
          // the bridge clock after an uncertain arm/clear or a rack restore.
          return transition(false,async(_scope,current)=>{
            const status=await trackTwoBass.inspectNative();
            return current() && status?.armed===(choice===1);
          },permit);
        }
        return choice===1 ? playback.selectBass(undefined,permit) : !!(await playback.selectWts(permit));
      },
    };
    onTrackTwoPlayback?.(Object.freeze({
      probe:playback.probe,inspectNative:playback.inspectNative,readBassPatch:playback.readBassPatch,
      captureBassKeys:playback.captureBassKeys,
      selectBass:bytes=>playback.selectBass(bytes),selectWts:()=>playback.selectWts(),
    }));
  }else if(trackTwoBass){
    const {probe,arm,note,clear,generation}=trackTwoBass;
    onTrackTwoBass(Object.freeze({probe,arm,note,clear,generation}));
  }
  onHostedArpReturn?.(Object.freeze({enable:hostedArp.enable,disable:hostedArp.disable}));
  onSongInventory?.(Object.freeze({scan:songInventory.scan,cancel:songInventory.cancel,checkSamples:songInventory.checkSamples}));
  globalThis.__cbDump=()=>({
    fm1:{in:input.state,out:output.state,trackProtocol,mixerOpen,mixerTypes,nativeMask,pendingMixerSlot,ack:!!ack,latest},
    rhythm:{in:rhythm?.state??null,out:rhythmOutput?.state??null,binding:kit.binding(),kit:kit.debugState?.(),transport:transportState()},
    trackTwo:{picker:trackTwoPicker,focus:pickerFocus,offer:pickerOffer?{opening:!!pickerOffer.opening,choosing:!!pickerOffer.choosing,issued:pickerOffer.issued.size}:null},
  });
  return ()=>{
    if(globalThis.__cbDump)delete globalThis.__cbDump;
    hostedArp.attach(null,null);packs.attach(null,null);songInventory.attach(null,null);
    retirePicker();
    trackTwoBass?.close();
    live=false;syncRhythmSends();mixerView.close();if(output.state==="connected")output.send(cbSysex(107,5,0,0));if(output.state==="connected")keyboard.close();slots.stop();recorder.stop();if(output.state==="connected"){output.send([0xbe,123,0]);output.send([0xbc,123,0]);}
    kit.stop();input.removeEventListener("midimessage",receive);
    access.removeEventListener("statechange",refreshRhythm);
    rhythm?.removeEventListener("midimessage",rhythmListener);
  };
}
