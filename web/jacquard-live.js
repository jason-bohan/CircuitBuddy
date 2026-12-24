import {CB_SYSEX_HEADER, cbSysex, encode7bit21} from "./sysex.js";
import {checkedPhrase,validateSlots,bandMessage} from "./engine-slots.js";
import {JacquardTake,blankPhrase,HeldSteps} from "./jacquard-take.js";
import {jacquardPort} from "./jacquard-record.js";
import {saveRhythmTake,fetchRhythmSample,rhythmDirectory} from "./rhythm-sample.js";

// A private RIFF chunk travels with an ordinary mono WAV in an explicitly chosen
// empty sample slot. The Rhythm's file service verifies the whole archive.
export function phraseWave(phrase){
  const body=new TextEncoder().encode(JSON.stringify(phrase));
  const wav=new Uint8Array(54+body.length+(body.length&1)),v=new DataView(wav.buffer);
  const tag=(at,s)=>wav.set(new TextEncoder().encode(s),at);
  tag(0,"RIFF");v.setUint32(4,wav.length-8,true);tag(8,"WAVE");tag(12,"fmt ");
  v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
  v.setUint32(24,48000,true);v.setUint32(28,96000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);
  tag(36,"data");v.setUint32(40,2,true);tag(46,"cbSQ");v.setUint32(50,body.length,true);wav.set(body,54);return wav;
}
export function decodePhraseWave(wav){
  const v=new DataView(wav.buffer,wav.byteOffset,wav.byteLength);
  const tag=at=>String.fromCharCode(...wav.subarray(at,at+4));
  if(wav.length<54 || tag(0)!=="RIFF" || tag(8)!=="WAVE" || tag(46)!=="cbSQ" ||
      v.getUint32(4,true)!==wav.length-8)throw Error("Incomplete phrase archive.");
  const len=v.getUint32(50,true);
  if(len>wav.length-54)throw Error("Incomplete phrase data.");
  const saved=checkedPhrase(JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(wav.subarray(54,54+len))));
  if(saved.engineSlots!==undefined || saved.rackOnly===true)validateSlots(saved.engineSlots);
  return saved;
}
export function liveJacquard({fm,ports,binding,report,slots,lengthMode,onMode=()=>{},trackTwoPlayback=false}){
  let kitFlags=0,lastPad=0,kitJob=Promise.resolve(),layoutIndex=0,layoutData=[],restoreLayout=false;
  let kitSelected=true,kitMode="overdub";
  const defaultLayout={shape:0,pads:[20,21,22,23,28,29,30,31]};
  let layout=JSON.parse(localStorage.getItem("CircuitBuddy.drumLayout")||"null")||defaultLayout;
  function sendLayout(edit=0){fm.send(cbSysex(63,layout.shape,edit,...layout.pads));}
  const heldSteps=new HeldSteps();
  let pinned=null,focus=null,polySerial=0,polyFrame="",lastBar=0;
  let cacheKey="",context=null,ready=null,readyPending=false,serial=0,selection=false,roll=false,closing=false;
  let sdkEpoch=0,linkEpoch=0,observedBinding=binding();
  // Capture at the user gesture, before any lock or asynchronous status read.
  // Keep the physical pair separate so only a partly staged image on that
  // same link can offer safe picker recovery after a project edge.
  function sdkScope(allowUnknown=false){
    const {input,output}=ports(),project=binding(),epoch=sdkEpoch,link=linkEpoch;
    const linked=()=>{const now=ports();return !closing&&link===linkEpoch&&input&&output&&
      now.input===input&&now.output===output&&input.state!=="disconnected"&&output.state!=="disconnected";};
    const current=()=>linked()&&epoch===sdkEpoch&&binding()===project&&(allowUnknown||!!project);
    const check=()=>{
      if(!allowUnknown&&!project)throw Error("Follow the current Rhythm project before editing.");
      if(!current())throw Error("Rhythm project or link changed; old SDK operation retired.");
    };
    return {input,output,current,check,io:()=>jacquardPort(input,output,{current,linkCurrent:linked})};
  }
  let lastFrame="",lastPaint=0,write=null,stoppedByFM=false,nativeFrame=null,previousNative=null;
  let clockTimer=0,nextClock=0,clockInterval=25,lastClock=0,clockTimeout=0;
  let parked=null, stopped=null, rhythmRunning=false, primaryEpoch=0, wtsNeedsStart=false;
  const nativePitches=new Set(), splitPitches=new Map();
  function switchable(){return trackTwoPlayback && !closing && stopped && stopped.binding===binding() && !rhythmRunning &&
    !take.running && !clockTimer && take.state==="idle" && !take.undoQueued && !write;}
  function silencePrimary(){
    take.silence();
    for(const pitch of nativePitches)fm.send([142,pitch,0]);
    nativePitches.clear();
    for(const [pitch,play] of splitPitches)play(pitch,0);
    splitPitches.clear();
  }
  function parkTrackTwo(clock){
    if(!switchable())return false;
    if(!parked){
      silencePrimary(); // Release through the legacy routes before the Bass clock owns the lane.
      primaryEpoch++;serial++;ready=null;readyPending=false;focus=pinned=null;heldSteps.clear();nativeFrame=null;
    }
    parked={clock,started:false,binding:binding()};
    return true;
  }
  function resumeWts(){
    if(!switchable() || !parked)return false;
    parked=null;wtsNeedsStart=true;
    return true;
  }
  function trackTwoRebind(){
    const prior=observedBinding,next=binding();
    if(prior===next)return;
    observedBinding=next;
    // An initial Follow has no old take to retire. Preserve the native kit
    // focus, while still invalidating any queued unbound transport query.
    if(prior||parked||context||ready||cacheKey){detach();parked=null;}
    else sdkEpoch++;
  }
  function splitPrimary(pitch,velocity,play){
    if(!trackTwoPlayback){play(pitch,velocity);return;}
    if(parked)return;
    if(velocity)splitPitches.set(pitch,play);
    else if(!splitPitches.delete(pitch))return;
    play(pitch,velocity);
  }
  function stopClock(){clearInterval(clockTimer);clearTimeout(clockTimeout);clockTimer=0;}
  function runClock(port){
    if(clockTimer)return;nextClock=performance.now();
    const pump=()=>{const now=performance.now();if(nextClock<now-40)nextClock=now;
      while(nextClock<now+55){port.send([248],nextClock);nextClock+=clockInterval;}};
    pump();clockTimer=setInterval(pump,18);
  }
  function transport(start){
    const port=ports().output;if(!port)return;
    clearTimeout(clockTimeout);
    if(start){port.send([250]);runClock(port);}
    else if(clockTimer){port.send([252]);stopClock();}
    else{
      // An internally clocked Rhythm can ignore a lone external Stop. Give it
      // a short clock at its measured tempo, then stop the external transport.
      runClock(port);clockTimeout=setTimeout(()=>{port.send([252]);stopClock();},Math.max(250,clockInterval*16));
    }
  }
  const take=new JacquardTake(paint,m=>fm.send(m),lengthMode);
  const displayedBar=()=>focus?.bar??pinned??Math.floor(take.position/96);
  function paint(force=false){
    if(cacheKey && take.owned)slots?.primaryBars?.(take.phrase.bars);
    if(closing || parked || !selection || (!roll && take.state==="idle") || (!take.owned && take.state==="idle"))return;
    const now=performance.now();if(!force && now-lastPaint<45)return;
    const f=take.frame(displayedBar()),state={armed:1,input:2,record:3,idle:4}[take.state];
    const packet=cbSysex(57,state,Number(take.mode==="replace"),...encode7bit21(f.bar),f.step,f.carry,f.carryTicks,1,...f.pairs);
    const signature=packet.join();if(force||lastFrame!==signature){fm.send(packet);lastFrame=signature;lastPaint=now;}
    const s=focus?.step??127,pitch=focus?.pitch??0;
    const hit=focus && take.pitches(f.bar*16+s).find(n=>n.pitch===pitch);
    const gate=hit?.gate??0;
    const polyId=JSON.stringify([f.segments,s,pitch,gate,hit?.scan]);
    if(force || polyFrame!==polyId || lastBar!==f.bar){
      const parts=Math.max(1,Math.ceil(f.segments.length/32));polySerial=(polySerial+1)&127;
      for(let i=0;i<parts;i++)fm.send(cbSysex(64,polySerial,i,parts,gate?s:127,pitch,Math.min(16383,gate)&127,Math.min(16383,gate)>>7,...f.segments.slice(i*32,i*32+32).flat()));
      if(gate)fm.send(cbSysex(86,1,s,pitch,Number(hit.scan!==undefined),hit.scan??0));
      polyFrame=polyId;lastBar=f.bar;
    }
  }
  function persist(){if(cacheKey && take.owned)localStorage.setItem(cacheKey,JSON.stringify(take.phrase));}
  function detach(){
    sdkEpoch++;take.cancelUndo();
    if(trackTwoPlayback){
      primaryEpoch++;stopped=null;rhythmRunning=wtsNeedsStart=false;
      nativePitches.clear();splitPitches.clear();
      if(parked)take.running=false;
    }
    kitSelected=null;kitFlags=0;kitMode="overdub";
    serial++;ready=null;readyPending=false;context=null;if(!parked){take.finish();persist();}take.owned=false;take.phrase=blankPhrase();selection=roll=false;cacheKey="";
  }
  async function prepare(){
    const {input,output}=ports(),b=binding();if(!input||!output||!b)throw Error("Follow the current Rhythm project first.");
    const scope=sdkScope(),io=scope.io(),key="CircuitBuddy.Jacquard."+b.pack+"."+b.project;
    const ticket=++serial;
    // Keep read-only preflights on the same lock as writes. Otherwise an old
    // 7D reply can satisfy a new project's same-address WTS/Kit request.
    const snapshot=await navigator.locks.request("circuitbuddy-rhythm-files",async()=>{
      for(let attempt=0;;attempt++){
        scope.check();
        try{return await io.nativeNotes();}
        catch(e){
          if(attempt>=4 || ticket!==serial || !scope.current() || !e.message.startsWith("Select WTS"))throw e;
          await new Promise(resolve=>setTimeout(resolve,65));
        }
      }
    });
    const {state,notes}=snapshot;
    if(ticket!==serial || closing || !scope.current())throw Error("WTS selection changed.");
    if(key!==cacheKey || context?.gen!==state.gen){
      take.silence();take.phrase=blankPhrase();take.owned=false;
      const draft=localStorage.getItem(key);
      if(draft){take.phrase=checkedPhrase(JSON.parse(draft));take.owned=true;}
      else take.phrase.notes=notes;
      cacheKey=key;
    }
    context=state;if(state.running && !wtsNeedsStart)take.sync(state.pulse);
    return io;
  }
  function setup(){
    readyPending=true;
    const job=prepare().then(io=>{if(ready===job)readyPending=false;return io;})
      .catch(e=>{if(ready===job){ready=null;readyPending=false;report(e.message);}return null;});
    return ready=job;
  }
  function select(row){
    const synth=row===9;
    kitSelected=row>=1 && row<=8;
    if(synth!==selection){focus=null;pinned=null;heldSteps.clear();}
    selection=synth;
    if(synth){if(!parked){onMode(take.mode);setup();}}
    else{if(kitSelected)onMode(kitMode);roll=false;if(take.state!=="idle")finish().catch(e=>report(e.message));}
  }
  function arm(input){
    take.arm(input);
    if(!input && take.running)take.start();
    paint(true);report(input?"Waiting for the first FM-1 key or selected line input.":take.running?"Recording WTS.":"Armed. Press Play on either instrument.");
  }
  async function finish(){
    if(write || parked)return;
    if(!take.finish()){paint(true);return;}
    persist();paint(true);
    await commitFirstBar(()=>take.phrase.bars+" bar(s) in the bridge draft. Bar 1 is on track 7. Save the full phrase for an SD archive.",
      "Full take kept in the bridge draft. ");
  }
  // Bar 1 of the bridge phrase also lives on the Rhythm's native track 7.
  async function commitFirstBar(done,failed){
    const expected=context,scope=sdkScope();
    if(!expected||!scope.input||!scope.output)return;
    const first=Array.from({length:16},(_,s)=>{const n=take.phrase.notes[s];return n?{...n,gate:Math.min(n.gate,96)}:null;});
    const chords=structuredClone(take.phrase.chords);
    write=navigator.locks.request("circuitbuddy-rhythm-files",()=>{scope.check();return scope.io().commit(first,expected,chords);});
    try{await write;scope.check();report(done());}
    catch(e){report(failed+e.message);}
    finally{write=null;}
  }
  /* FM-1 hold REC (gesture 6, docs/FM1_PANEL_CONTROLS.md#undo-the-last-take): undo the last WTS pass
   * at the next bar line, or at once when stopped. Armed or recording, it finishes the pass like a tap.
   * The undone phrase goes back everywhere the pass went: the bridge draft and bar 1 on track 7. */
  function tell(kind,text){fm.send(bandMessage(kind,text));report(text);}
  async function undo(){
    if(take.state!=="idle"){await finish();return;}
    const epoch=primaryEpoch;
    try{await write;}catch{/* finish() already reported a failed write */}
    if(closing || parked || epoch!==primaryEpoch)return;
    const result=take.requestUndo((applied,reason)=>{
      if(reason==="dropped"){try{fm.send(bandMessage(0,""));}catch{}return;}   // the port may already be gone
      if(!applied){tell(1,"Undo skipped - WTS changed");return;}
      if(take.owned)persist();else if(cacheKey)localStorage.removeItem(cacheKey);   // the pass made the first draft
      if(cacheKey)slots?.primaryBars?.(take.phrase.bars);
      paint(true);tell(1,"Undid last take - WTS");
      commitFirstBar(()=>"Undid last take - WTS. Bar 1 is back on track 7.","Undo kept in the bridge draft. ").catch(e=>report(e.message));
    });
    if(result==="queued")tell(0,"Undo at next bar - WTS");
    else if(!result)tell(1,"Nothing to undo - WTS");
  }
  async function gesture(v,source){
    if(parked){
      if(v===2 && source==="fm")transport(!rhythmRunning);
      return;
    }
    const epoch=primaryEpoch;
    if(v===6){await undo();return;}
    if(v===4||v===5){take.mode=v===5?"replace":"overdub";onMode(take.mode);paint(true);report("WTS "+take.mode);return;}
    if(write)return;
    if(v===2 && source==="fm"){
      if(take.state==="input")return;
      if(take.state==="armed" && take.running){take.start();return;}
      const out=ports().output;if(!out)return;
      stoppedByFM=take.running;transport(!take.running);return;
    }
    if(v===2 && source==="cr" && take.state!=="idle"){await finish();return;}
    if(v===1 && take.state!=="idle"){await finish();return;}
    if(!ready)setup();
    const io=await ready;if(!io || parked || epoch!==primaryEpoch)return;
    if(v===1||v===3){selection=true;arm(v===3);}
  }
  async function kitGesture(v,scope){
    if(!scope.input||!scope.output)return;
    scope.check();const io=scope.io(),state=await io.status();scope.check();
    if(v===7 && (state.running || state.armed || state.safe!==2 || take.running))return;
    if(v===2){transport(!state.running);return;}
    let flags=state.armed&7;
    if(v===1)flags=(flags&4)|((flags&1)?0:1);
    if(v===3)flags=(flags&4)|3;
    const modeChange=v===4||v===5;
    if(modeChange){
      if(!kitSelected)return;
      flags=(flags&3)|(v===5?4:0);
      if(flags===state.armed){setKitMode(flags&4);return;}
    }
    if(v===6)flags&=~2;
    scope.check();await io.kitControl(flags,lastPad,layout,v===7);scope.check();
    if(modeChange)setKitMode(flags&4);
    if(v===6 && !state.running)transport(true);
  }
  // Go CR from the FM-1 or the Rhythm's Note button (#504). Only the latest
  // request runs; Buddy Grid restarts in that slot's Note view.
  let jumpRequest=null;
  function jumpCR(job,confirmed=()=>{}){
    const queued=jumpRequest;jumpRequest={job,confirmed,scope:sdkScope()};if(queued)return kitJob;
    kitJob=kitJob.then(async()=>{
      const next=jumpRequest;jumpRequest=null;if(!next)return;
      const {scope}=next;if(!scope.input||!scope.output)throw Error("Connect the Rhythm for Go CR.");
      scope.check();
      if(take.state!=="idle")throw Error("Finish the WTS take before Go CR.");
      const io=scope.io();
      await navigator.locks.request("circuitbuddy-rhythm-files",()=>{scope.check();return io.view(next.job);});
      scope.check();
      // A restart drops a custom drum layout: restore it when drums are idle.
      restoreLayout=false;next.confirmed();
    }).catch(e=>report(e.message));
    return kitJob;
  }
  function setKitMode(replace){
    kitMode=replace?"replace":"overdub";
    if(kitSelected)onMode(kitMode);
  }
  function queueKit(v){const scope=sdkScope(v===2);kitJob=kitJob.then(()=>navigator.locks.request("circuitbuddy-rhythm-files",()=>kitGesture(v,scope))).catch(e=>{if(kitSelected)onMode(kitMode);report(e.message);});return kitJob;}
  function mode(value){
    const action=value==="replace"?5:4;
    if(kitSelected)return queueKit(action);
    if(selection)return gesture(action,"fm");
  }
  function inputTrigger(){
    if((kitFlags&3)===3){queueKit(6);return;}
    if(parked || take.state!=="input")return;
    if(!take.running){take.clock(250);transport(true);}
    take.start(true);paint(true);
  }
  function receiveFM(d){
    if((d.length===9 || d.length===10) && [...CB_SYSEX_HEADER,85,1].every((v,i)=>d[i]===v)){
      if(!parked && selection && focus?.step===d[6] && focus.pitch===d[7]){
        const hit=take.pitches(focus.bar*16+focus.step).find(n=>n.pitch===focus.pitch);
        if(hit){if(d.length===9)delete hit.scan;else hit.scan=d[8];take.owned=true;persist();paint(true);}
      }
      return true;
    }
    if(d[0]===175 && d[1]===117 && d[2]>10){queueKit(d[2]-10);return true;}
    if(d[0]===175 && d[1]===117){gesture(d[2],"fm").catch(e=>report(e.message));return true;}
    if(d[0]===190 && [22,74,93].includes(d[1])){if(!parked)take.control(d[1],d[2]);return true;}
    if(d[0]===158||d[0]===142){if(d[0]===158&&d[2])inputTrigger();if(!parked)take.key(d[1],d[0]===158?d[2]:0);paint(true);return true;}
    return false;
  }
  function receiveCR(d){
    if(parked && ((d[0]&240)===176 && d[1]===22 ||
       d[0]>=166 && d[0]<=172 || d[0]===173 && (d[1]<32 || d[1]>=100 && d[1]<=107) ||
       d[0]===158 || d[0]===142))return true;
    if((d[0]&240)===176 && d[1]===22 && selection){if(roll && focus)return true;take.control(22,d[2]);}
    if(d[0]>=166 && d[0]<=172){
      if(!selection || write)return true;
      const epoch=primaryEpoch;
      const apply=()=>{
        if(!context || parked || epoch!==primaryEpoch)return;
        const key=d[1],value=d[2],bar=0;
        if(d[0]===170){
          focus=value?heldSteps.select(key,value-1,bar):heldSteps.release(key);
          if(value && take.pitches(value-1).some(n=>n.pitch===key)){roll=true;take.owned=true;}
        }
        else if(d[0]===172){focus=heldSteps.release(key,value-1);}
        else if(d[0]===171){
          const step=bar*16+value-1;
          if(!take.toggle(step,key))report("Four notes already on that step.");
          persist();
        }else if(focus && (key===focus.pitch || key===focus.keyPitch)){
          const voices=take.pitches(bar*16+focus.step),n=voices.find(n=>n.pitch===focus.pitch);
          if(n){const delta=value-64;
            if(d[0]===166){const next=Math.max(29,Math.min(103,n.pitch+delta));if(!voices.some(v=>v!==n&&v.pitch===next)){n.pitch=next;focus.pitch=next;}}
            if(d[0]===167)n.velocity=Math.max(1,Math.min(127,n.velocity+delta));
            if(d[0]===169)n.gate=value;
            if(d[0]===168)n.gate=Math.max(1,Math.min(16383,n.gate+delta));
            take.polyBar=-1;take.owned=true;persist();}
        }
        if(take.owned)paint(true);
      };
      if(context)apply();else (ready||setup()).then(io=>{if(io)apply();});
      return true;
    }
    if(d[0]===207){detach();return false;}
    if(d[0]===175 && d[1]===115){if(d[2]===1||d[2]===2)setKitMode(d[2]===2);return true;}
    // Buddy Grid sends the pad layout on AF 56..66, apart from its AF 80..87 knob turns.
    if(d[0]===175 && d[1]>=56 && d[1]<=66){
      const i=d[1]-56;if(i===0){layoutData=[];layoutIndex=0;}
      if(i===layoutIndex){layoutData.push(d[2]);layoutIndex++;}
      if(i===10 && layoutData.length===11){
        const pads=layoutData.slice(0,8),shape=layoutData[8],edit=layoutData[9];
        if(new Set(pads).size===8 && pads.every(p=>p<32) && shape<5){
          layout={pads,shape};sendLayout(edit);
          if(layoutData[10]===1)localStorage.setItem("CircuitBuddy.drumLayout",JSON.stringify(layout));
        }
      }
      return true;
    }
    if(d[0]===175 && d[1]===112){
      if(d[2]===16 && !take.running && !restoreLayout && localStorage.getItem("CircuitBuddy.drumLayout")){
        restoreLayout=true;queueKit(7);
      }

      kitFlags=d[2]&15;
      if(d[2]&16){if(kitSelected===null)kitSelected=true;setKitMode(kitFlags&4);}
      fm.send(cbSysex(62,kitFlags));return true;}
    if(d[0]===175 && d[1]===116){lastPad=d[2]-1;sendLayout();return false;}
    if(d[0]>=248){
      if(d[0]===248){const now=performance.now(),delta=now-lastClock;lastClock=now;
        if(!clockTimer && delta>=10 && delta<=62.5)clockInterval=clockInterval*.92+delta*.08;}
      if(trackTwoPlayback){
        const code=d[0],previous=rhythmRunning;
        if(code===250 || code===251){rhythmRunning=true;stopped=null;}
        if(code===252){
          rhythmRunning=false;
          if(!stopped || stopped.binding!==binding())stopped={binding:binding()};
        }
        if(parked){
          // Do not begin a new lane at an unknown point in a continued song.
          if(code===250 && !previous)parked.started=true;
          if(parked.started && (code!==250 || !previous))parked.clock(code);
          if(code===252 && clockTimer)stopClock();
          return false; // rack transport, clocks and other tracks still run
        }
        if(code===250 && !previous)wtsNeedsStart=false;
        if(wtsNeedsStart && (code===248 || code===250 || code===251))return false;
      }
      take.clock(d[0]);if(d[0]===252){
        nativePitches.clear();
        if(clockTimer)stopClock();
        fm.send([190,123,0]);
        if(take.state==="record" || stoppedByFM)finish().catch(e=>report(e.message));
        else paint(true);
        stoppedByFM=false;
      }return false;}
    if(d[0]===175 && d[1]===119){select(d[2]);return false;}
    if(d[0]===175 && d[1]===118){if(d[2]===7){if(!(parked?rhythmRunning:take.running))transport(true);return true;}gesture(d[2],"cr").catch(e=>report(e.message));return true;}
    if(d[0]===158||d[0]===142){if(!wtsNeedsStart && !take.owned && take.state!=="record"){
      if(trackTwoPlayback){if(d[0]===158 && d[2])nativePitches.add(d[1]);else nativePitches.delete(d[1]);}
      fm.send(d);
    }return true;}
    if(d[0]===173){
      if(d[1]===107){pinned=d[2]?(pinned??displayedBar()):null;paint(true);return false;}
      if(d[1]===104 || d[1]===105)return false;
      if(d[1]===100){roll=true;nativeFrame=[];}
      if(nativeFrame && d[1]<32 && nativeFrame.length===d[1])nativeFrame.push(d[2]);
      if(d[1]===101 && nativeFrame?.length===32){
        previousNative=nativeFrame;nativeFrame=null;
      }
      if(d[1]===103){roll=false;focus=null;heldSteps.clear();return false;}
      if(take.state!=="idle" || take.owned){paint();return true;}
    }
    return false;
  }
  async function trackTwoSnapshot(){
    const {input,output}=ports();
    if(!switchable() || parked || !selection || !input || !output)return null;
    const scope=binding(), ticket=serial, pending=ready,sdk=sdkScope();
    const current=()=>switchable() && !parked && selection && binding()===scope && serial===ticket;
    try{
      // The Track 2 transition caller already owns the file lock. A preflight
      // queued behind it cannot be awaited here (nor can we acquire it again).
      // Refuse until a fresh attempt finds the WTS read complete.
      if(readyPending)return null;
      const io=pending?await pending:sdk.io();
      if(!io || !current() || !sdk.current())return null;
      const state=await io.status();
      if(!state || !current() || !sdk.current() || state.safe!==1 || state.running || state.armed ||
         !context || state.gen!==context.gen || state.pattern!==context.pattern)return null;
      const key="CircuitBuddy.Jacquard."+scope.pack+"."+scope.project;
      if(cacheKey!==key)return null;
      const primary=slots?.primarySnapshotFor(scope);
      if(!primary)return null;
      // A browser-owned draft is complete, including its locks and chords.
      // Native WTS stays on the Rhythm: the browser's first-bar read isn't
      // a backup of the whole native song and must never replace that song.
      const phrase=take.owned?checkedPhrase(take.phrase):{...blankPhrase(),rackOnly:true};
      return phraseWave({...phrase,engineSlots:[null,primary]});
    }catch{return null;}
  }
  async function archive(access,connectionCurrent=()=>true){
    const b=binding();if(!b || take.state!=="idle")throw Error("Finish recording and link the current project first.");
    const current=()=>!closing && connectionCurrent() && binding()?.pack===b.pack && binding()?.project===b.project;
    await Promise.all([write,slots?.settled()]);
    if(!current() || take.state!=="idle")throw Error("Project or recording changed during save.");
    const stamp=Date.now().toString(36);
    const ownsPrimary=take.owned && cacheKey==="CircuitBuddy.Jacquard."+b.pack+"."+b.project;
    const phrase=ownsPrimary?take.phrase:{...blankPhrase(),rackOnly:true};
    return saveRhythmTake(access,b.pack,"JQ"+(b.project+1)+"-"+stamp,phraseWave({...phrase,engineSlots:slots?.snapshot()}),current);
  }
  async function restore(access){
    const b=binding();if(!b||closing||take.running||take.state!=="idle")throw Error("Stop transport and select the saved project first.");
    // Follow creates a new binding even for the same pack and slot. Those
    // numbers name the archive but can't authorize applying a delayed read.
    const requireCurrent=()=>{
      if(closing || binding()!==b || take.running || take.state!=="idle")
        throw Error("Project changed during restore.");
    };
    const prefix="JQ"+(b.project+1)+"-";
    const rows=(await rhythmDirectory(access,b.pack)).filter(r=>r.name.replace(/^\d+_/,"").toUpperCase().startsWith(prefix));
    requireCurrent();
    rows.sort((a,b)=>b.name.replace(/^\d+_/,"").localeCompare(a.name.replace(/^\d+_/,"")));
    if(!rows.length)throw Error("No WTS archive in this project’s pack.");
    let saved,row,lastError;
    for(const candidate of rows){
      // Only a completed read can distinguish a bad archive from a bad connection.
      const wav=await fetchRhythmSample(access,b.pack,candidate.id,{allowShortFile:true});
      requireCurrent();
      try{saved=decodePhraseWave(wav);}
      catch(e){lastError=e;continue;}
      row=candidate===rows[0]?candidate:{...candidate,recoveredFrom:rows[0].name};break;
    }
    if(!row)throw Error("No complete phrase archive for this project. "+lastError.message);
    const extra=saved.engineSlots;
    await slots?.settled();
    requireCurrent();
    if(saved.rackOnly===true){
      slots?.restore(extra??[]);await slots?.settled();return row;
    }
    if(parked)throw Error("Return Track 2 to WTS before restoring a WTS take.");
    const prepared=await setup();
    requireCurrent();
    if(!prepared)throw Error("Open WTS first.");
    const first=Array.from({length:16},(_,s)=>saved.notes[s]?{...saved.notes[s],gate:Math.min(saved.notes[s].gate,96)}:null);
    const io=await ready,state=context;
    await navigator.locks.request("circuitbuddy-rhythm-files",()=>{
      requireCurrent();
      if(context!==state)throw Error("Project changed during restore.");
      return io.commit(first,state,saved.chords);
    });
    requireCurrent();
    if(context!==state)throw Error("Project changed during restore.");
    slots?.restore(extra??[]);delete saved.engineSlots;
    take.phrase=saved;take.owned=true;take.position=0;take.origin=0;persist();paint(true);await slots?.settled();return row;
  }
  return {receiveFM,receiveCR,transport,archive,restore,inputTrigger,mode,jumpCR,
    parkTrackTwo,resumeWts,trackTwoRebind,trackTwoSnapshot,splitPrimary,switchable,stoppedInterval:()=>switchable()?stopped:null,parked:()=>!!parked,
    stop(){closing=true;take.cancelUndo();stopClock();if(!parked){take.finish();persist();}take.silence();},invalidate(){linkEpoch++;detach();parked=null;}};
}
