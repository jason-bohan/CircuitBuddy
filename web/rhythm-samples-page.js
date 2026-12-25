// USB Bridge page (web/rhythm-samples.html): FM-1 bridge, Rhythm file browser, takes and pack copy.
import {fetchRhythmSample,wavePreview,rhythmDirectory} from "./rhythm-sample.js";
import {copyRhythmSample,copyStem} from "./pack-copy.js";
import {lineInputEdge} from "./jacquard-take.js";
import {filePhraseWave} from "./take-save.js";
import {connectBridge} from "./fm1-bridge.js";
import {bindBridgeSongSearch} from "./bridge-song-inventory.js";
import {drawDisplay} from "./display.js";
import {menus} from "./menus.js";
import {mountDrumKit} from "./drum-panel.js";
const form=document.querySelector("form"), result=document.querySelector("#result");
const status=document.querySelector("#status"), audio=document.querySelector("audio"), save=document.querySelector("#save");
const connectionBadge=document.querySelector("#connectionBadge"), retryConnection=document.querySelector("#retryConnection");
const bridgeSongSearch=bindBridgeSongSearch(document.querySelector("#bridgeSongPanel"));
const bridgeLinkWarning=document.querySelector("#bridgeLinkWarning");
const linkWarnings={
  "fm1-disconnected":"FM-1 disconnected. Reconnect USB. If this message stays up, disconnect and reconnect the bridge.",
  "rhythm-disconnected":"Circuit Rhythm disconnected. Check its USB cable. Samples and Finger Drums need this link.",
  "rhythm-connecting":"Connecting to Circuit Rhythm…",
  "rhythm-unavailable":"Could not open Circuit Rhythm MIDI. Check USB and reconnect the bridge."
};
function showBridgeLink(state){
  const warning=linkWarnings[state]??"";
  bridgeLinkWarning.textContent=warning;
  bridgeLinkWarning.hidden=!warning;
  connectionBadge.hidden=!!warning;
  transportBadge.hidden=!!warning;
}
function updateBridgeLink(state){
  showBridgeLink(state);
  bridgeSongSearch.link(state==="connected");
  if(state!==kitLinkState){
    kitLinkState=state;
    if(state==="connected"){if(kitPanel.open)void loadKitPacks();}
    else {kitChoiceNeedsRefresh=false;resetKitChoices();}
  }
}
const CONNECTION_LABELS={disconnected:"Disconnected",waiting:"Waiting",connected:"Connected","wrong-device":"Wrong device"};
let lastRetryAction=null;
function setConnectionState(state,message,{retryAction=null}={}){
  connectionBadge.dataset.state=state;
  connectionBadge.textContent=CONNECTION_LABELS[state]||"Disconnected";
  status.textContent=message;
  lastRetryAction=retryAction;
  retryConnection.hidden=!retryAction;
}
function describeBridgeWaiting(target){
  return target==="browse"
    ?"Waiting for Circuit Rhythm… Allow Web MIDI access and keep Circuit Rhythm connected by USB."
    :"Waiting for FM-1 bridge… Allow Web MIDI access and keep CircuitBuddy FM-1 connected by USB.";
}
function isStopBlockedError(error){
  const msg=error?.message||String(error||"");
  return error?.code==="RHYTHM_DIRECTORY_BEGIN_REFUSED"||
    /Stop the Rhythm|Stop Rhythm|refused to open the file browser|refreshing packs/i.test(msg);
}
function classifyConnectionError(error,{target="bridge",portNames=[]}={}){
  const msg=error?.message||String(error||"");
  if(error?.name==="NotAllowedError"||/denied|permission/i.test(msg)){
    return {state:"disconnected",message:"MIDI permission blocked · Allow MIDI access in browser site settings, then choose Retry connection.",retryable:true};
  }
  if(!navigator?.requestMIDIAccess||error?.name==="NotSupportedError"||/Edge or Chrome/i.test(msg)){
    return {state:"disconnected",message:"Web MIDI unavailable · Open this page in Edge or Chrome over HTTPS or localhost, then retry.",retryable:false};
  }
  if(isStopBlockedError(error)){
    return {
      state:"waiting",
      stopRequired:true,
      message:"Stop Rhythm to refresh packs · Stop playback on the Circuit Rhythm, then choose Retry connection.",
      retryable:true,
    };
  }
  const seen=portNames.length?` (saw: ${portNames.join(", ")})`:" (no MIDI devices found)";
  if(/Connect an FM-1 running CircuitBuddy/i.test(msg)){
    return {state:"wrong-device",message:`Wrong or missing device · Expected “CircuitBuddy FM-1”${seen}. Check USB cable and firmware, then Retry connection.`,retryable:true};
  }
  if(target==="browse"&&/Connect the Circuit Rhythm by USB/i.test(msg)){
    return {state:"wrong-device",message:`Wrong or missing device · Expected “Circuit Rhythm”${seen}. Connect Circuit Rhythm by USB, then Retry connection.`,retryable:true};
  }
  if(/disconnected|unplugged|closed/i.test(msg)){
    return {state:"disconnected",message:`Disconnected · ${msg}`,retryable:true};
  }
  return {state:"disconnected",message:msg||"Connection failed. Check USB cables and Retry connection.",retryable:true};
}
async function connectedPortNames(){
  if(!navigator?.requestMIDIAccess)return [];
  try{
    const midi=await navigator.requestMIDIAccess({sysex:true});
    return [...new Set([...midi.inputs.values(),...midi.outputs.values()].filter(p=>p.state==="connected").map(p=>p.name).filter(Boolean))];
  }catch{return [];}
}
retryConnection.onclick=()=>{
  if(lastRetryAction==="bridge")bridge.click();
  else if(lastRetryAction==="browse")browse.click();
  else if(lastRetryAction==="files")void files();
  else if(lastRetryAction==="kitPacks")void loadKitPacks();
};
let url;
const bridge=document.querySelector("#bridge"),browse=document.querySelector("#browse");
const midiPanic=document.querySelector("#midiPanic"),bridgeStatusBar=document.querySelector("#bridgeStatusBar"),
      followBadge=document.querySelector("#followBadge"),trackBadge=document.querySelector("#trackBadge"),
      recordBadge=document.querySelector("#recordBadge"),transportBadge=document.querySelector("#transportBadge"),
      projectBar=document.querySelector("#projectBar"),
      clearPatternsBtn=document.querySelector("#clearPatterns"),fullClearBtn=document.querySelector("#fullClearProject"),
      undoClearBtn=document.querySelector("#undoClearProject"),projectClearHint=document.querySelector("#projectClearHint");
function clearTarget(info=kit?.rack?.statusSummary?.()){
  return bridgeLinkWarning.hidden && info?.canClear ? info.binding : null;
}
function syncClearActions(info){
  const scope=clearTarget(info), canUndo=Boolean(scope && info.canUndoClear);
  clearPatternsBtn.disabled=fullClearBtn.disabled=!scope;
  undoClearBtn.hidden=undoClearBtn.disabled=!canUndo;
  const hint=!bridgeLinkWarning.hidden ? "Reconnect the bridge before clearing a Buddy project."
    : info?.following && info.copyingResample ? "Wait for the FM-1 resample to finish copying before clearing or undoing."
    : scope ? "Buddy arrangement only. This does not erase patterns on Circuit Rhythm."
      : "Follow a Rhythm project before clearing its Buddy arrangement.";
  if(projectClearHint.textContent!==hint)projectClearHint.textContent=hint;
}
function syncStatusBar(){
  const info=kit?.rack?.statusSummary?.();
  syncClearActions(info);
  if(!info){bridgeStatusBar.hidden=true;projectBar.hidden=true;midiPanic.hidden=true;return;}
  bridgeStatusBar.hidden=false;projectBar.hidden=false;midiPanic.hidden=false;
  followBadge.dataset.active=String(info.following);
  followBadge.textContent=info.following&&info.binding?`Following Pack ${info.binding.pack+1} · Project ${info.binding.project+1}`:"Not following a project";
  trackBadge.dataset.active=String(info.track!==null);
  trackBadge.textContent=info.track!==null?`Track ${info.track}${info.engine?" · "+info.engine:" · Empty"}`:"No track selected";
  recordBadge.dataset.record=info.recordState||"idle";
  recordBadge.textContent=(info.recordState||"idle").toUpperCase()+(info.mode?" · "+info.mode:"");
  const transport=kit?.transportState?.();
  if(transport?.stopBlocked){
    transportBadge.dataset.state="waiting";
    transportBadge.textContent="Stop Rhythm to refresh packs";
    setConnectionState("waiting",status.textContent||"Stop Rhythm to refresh packs.",{retryAction:kitPanel.open?"kitPacks":null});
  }else if(transport?.playing){
    transportBadge.dataset.state="waiting";
    transportBadge.textContent="Playing · Stop to refresh packs";
    if(connectionBadge.dataset.state==="waiting"&&!lastRetryAction)setConnectionState("connected",status.textContent);
  }else{
    transportBadge.dataset.state="connected";
    transportBadge.textContent="Rhythm stopped";
    if(connectionBadge.dataset.state==="waiting"&&(!lastRetryAction||lastRetryAction==="kitPacks")){
      setConnectionState("connected",status.textContent);
    }
  }
}
const packList=form.querySelector("#pack"),slotList=form.querySelector("#slot");
let access,disconnect;
const arpReturnPanel=document.querySelector("#arpReturnPanel"),arpMessage=document.querySelector("#arpReturnStatus"),
      arpStart=document.querySelector("#arpReturnStart"),arpStop=document.querySelector("#arpReturnStop"),
      arpSlot=document.querySelector("#arpReturnSlot");
let arpReturn,arpArmAttempt=0,arpRouteActive=false;
function showArpRoute(slot){
  arpRouteActive=slot!==null;arpSlot.disabled=arpStart.disabled=arpRouteActive;
  arpMessage.textContent=slot===null?"MIDI return off.":"Rhythm Track 8 → FM-1 slot "+slot;
}
arpStart.onclick=async()=>{
  const attempt=++arpArmAttempt;
  arpStart.disabled=true;arpMessage.textContent="Checking the Rhythm arp and destination…";
  try{
    const enabled=await arpReturn?.enable(Number(arpSlot.value));
    if(!enabled && attempt===arpArmAttempt)arpMessage.textContent="Not armed. Follow a verified engine pack, turn its arp on, and choose an unused FM-1 synth slot.";
  }finally{arpStart.disabled=arpRouteActive;}
};
arpStop.onclick=()=>{arpArmAttempt++;arpReturn?.disable();showArpRoute(null);};
const liveScan=document.querySelector("#liveScan");
const takeForm=document.querySelector("#takeSave"),takePack=document.querySelector("#takePack");
let recorder,offered,lineStream,lineAudio,lineTimer;
function stopLine(){clearInterval(lineTimer);lineStream?.getTracks().forEach(t=>t.stop());lineAudio?.close();lineAudio=lineStream=null;}
const phrasePanel=document.querySelector("#phrasePanel"),source=document.querySelector("#lineSource");
document.querySelector("#recordMode").onchange=e=>recorder?.mode(e.target.value);
document.querySelector("#lineAccess").onclick=async()=>{try{
  const permission=await navigator.mediaDevices.getUserMedia({audio:true});permission.getTracks().forEach(t=>t.stop());
  const devices=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==="audioinput" && d.deviceId!=="default" && d.deviceId!=="communications");
  source.replaceChildren(new Option("Keys only",""),...devices.map(d=>new Option(d.label,d.deviceId)));source.hidden=false;
}catch(e){status.textContent=e.message;}};
source.onchange=async()=>{stopLine();if(!source.value)return;try{
  lineStream=await navigator.mediaDevices.getUserMedia({audio:{deviceId:{exact:source.value},echoCancellation:false,noiseSuppression:false,autoGainControl:false}});
  lineAudio=new AudioContext();await lineAudio.resume();const input=lineAudio.createMediaStreamSource(lineStream),meter=lineAudio.createAnalyser();
  meter.fftSize=512;input.connect(meter);const samples=new Float32Array(512),detect=lineInputEdge(()=>recorder?.inputTrigger());
  lineTimer=setInterval(()=>{meter.getFloatTimeDomainData(samples);detect(samples);},12);
}catch(e){stopLine();status.textContent=e.message;}};
for(const [id,action] of [["archivePhrase","archive"],["restorePhrase","restore"]]){
  document.querySelector("#"+id).onclick=async e=>{const button=e.currentTarget;button.disabled=true;
    try{const row=await recorder[action]();
      status.textContent=row.recoveredFrom?`Loaded ${row.name}. Newer archive ${row.recoveredFrom} did not validate.`:
        (action==="archive"?"Verified on SD: ":"Loaded from SD: ")+row.name;}
    catch(err){status.textContent=err.message;}finally{button.disabled=false;}};
}
let kit;
mountDrumKit(()=>kit);
const kitPanel=document.querySelector("#kitPanel"),kitPack=document.querySelector("#kitPack"),
      kitProject=document.querySelector("#kitProject"),followProjectBtn=document.querySelector("#followProject");
let kitLinkState=null,kitListTicket=0,kitChoiceNeedsRefresh=false,kitListedPack=null;
function resetKitChoices(){
  kitListTicket++;
  kitListedPack=null;
  kitPack.replaceChildren();
  kitProject.replaceChildren();kitProject.disabled=true;followProjectBtn.disabled=true;
}
function chooseKitProject(){
  followProjectBtn.disabled=kitLinkState!=="connected" || kitProject.disabled || !kitProject.value;
}
kitProject.onchange=chooseKitProject;
async function loadKitPacks(){
  resetKitChoices();
  if(!kit||!kitPanel.open||kitLinkState!=="connected" ||
     (kitChoiceNeedsRefresh && kit.transportState().playing))return;
  kitChoiceNeedsRefresh=false;
  const owner=kit,ticket=kitListTicket;
  const current=()=>kit===owner && ticket===kitListTicket && kitPanel.open && kitLinkState==="connected";
  try{
    const packs=await owner.packs();
    if(!current()||!packs.length)return;
    const id=packs[0].id;
    kitListedPack=id;
    const projects=await owner.projects(id);
    if(!current())return;
    options(kitPack,packs);
    options(kitProject,[{id:"",name:projects.length?"Choose current project":"No saved projects"},...projects]);
    const followed=owner.currentProject(id);
    if(followed!==null && projects.some(p=>p.id===followed))kitProject.value=String(followed);
    kitProject.disabled=!projects.length;
    chooseKitProject();
    if(connectionBadge.dataset.state==="waiting"&&lastRetryAction==="kitPacks")setConnectionState("connected",status.textContent);
  }catch(e){
    if(!current())return;
    const info=classifyConnectionError(e,{target:"browse",portNames:await connectedPortNames()});
    if(!current())return;
    if(info.stopRequired)setConnectionState(info.state,info.message,{retryAction:"kitPacks"});
    else status.textContent=e.message;
  }
}
function invalidateProjectChoice(info){
  // An observed Settings reply only invalidates when it disagrees with the
  // listed pack (or an in-flight project listing for that pack).
  if(info && info.packObserved!==undefined){
    const shown=kitListedPack!==null ? kitListedPack : (kitPack.value ? Number(kitPack.value) : null);
    if(shown===null || shown===info.packObserved)return;
  }
  // Revoke both an explicit-but-not-yet-followed choice and any late listing.
  // A program change or pack switch is an observation, never a confirmed project identity.
  kitChoiceNeedsRefresh=true;
  resetKitChoices();
  if(!kit?.transportState().playing && kitPanel.open)void loadKitPacks();
}
function updateKitTransport(){
  if(kitChoiceNeedsRefresh && kitPanel.open && !kit?.transportState().playing)void loadKitPacks();
  syncStatusBar();
}
kitPanel.ontoggle=loadKitPacks;
followProjectBtn.onclick=async()=>{
  if(followProjectBtn.disabled||!kit||!kitPack.value||!kitProject.value)return;
  const owner=kit,ticket=kitListTicket;
  kitProject.disabled=true;chooseKitProject();
  try{await owner.follow(Number(kitPack.value),Number(kitProject.value));}
  catch(e){
    if(owner===kit && (ticket===kitListTicket || e?.packChanged))status.textContent=e.message;
  }
  finally{
    if(owner===kit){
      if(ticket===kitListTicket){kitProject.disabled=false;chooseKitProject();}
      syncStatusBar();
    }
  }
};
document.querySelector("#assignKit").onclick=async()=>{
  if(!kit||!kitPack.value)return;
  const owner=kit,ticket=kitListTicket;
  try{await owner.assign(Number(kitPack.value));}
  catch(e){if(owner===kit && (ticket===kitListTicket || e?.packChanged))status.textContent=e.message;}
  if(owner===kit)syncStatusBar();
};
document.querySelector("#stopKit").onclick=()=>{kit?.forget();status.textContent="Kit follow stopped.";syncStatusBar();};
midiPanic.onclick=()=>{
  if(recorder?.panic)recorder.panic();
  else if(kit?.panic)kit.panic();
  else kit?.rack?.panic?.();
  status.textContent="MIDI Panic: All notes off.";
  syncStatusBar();
};
clearPatternsBtn.onclick=()=>{
  if(!clearTarget())return;
  kit.rack.clearProject({keepEngines:true});
  syncStatusBar();
};
fullClearBtn.onclick=()=>{
  const scope=clearTarget();
  if(!scope)return;
  if(!window.confirm(`Clear the Buddy arrangement for Pack ${scope.pack+1} · Project ${scope.project+1}? It clears Buddy patterns and engine assignments, not the patterns on Circuit Rhythm. You can Undo clear.`))return;
  if(clearTarget()!==scope){syncStatusBar();return;}
  kit.rack.clearProject({keepEngines:false});
  syncStatusBar();
};
undoClearBtn.onclick=()=>{
  const info=kit?.rack?.statusSummary?.();
  if(!clearTarget(info)||!info.canUndoClear)return;
  kit.rack.undoClearProject();
  syncStatusBar();
};
const takeTrack=document.querySelector("#takeTrack"),phraseTrack=document.querySelector("#phraseTrack");
for(let i=0;i<8;i++){
  phraseTrack.add(new Option("Rhythm track "+(i+1),i));
  takeTrack.add(new Option("Replace sound on track "+(i+1),i));
}
const printForm=document.querySelector("#printPhrase");
printForm.onsubmit=async e=>{
  e.preventDefault();
  const file=document.querySelector("#phraseAudio").files[0],dest=Number(phraseTrack.value),pack=kit?.binding()?.pack;
  if(pack==null){status.textContent="Follow the destination project first.";return;}
  for(const el of printForm.elements)el.disabled=true;
  try{
    const row=await kit.printPhrase(pack,dest,file.name.replace(/\.wav$/i,""),()=>filePhraseWave(file));
    status.textContent=printResult(row,dest);
  }catch(err){status.textContent=err.message;}
  finally{for(const el of printForm.elements)el.disabled=false;}
};
function printResult(row,dest){return row.assigned?"Verified "+row.name+" on track "+(dest+1)+". Save the Rhythm project to keep this assignment.":"Verified "+row.name+" on SD. The destination changed before assignment.";}
async function offerTake(take){
  offered=take;takeForm.hidden=false;takePack.replaceChildren();
  try{
    const packs=(await take.packs()).filter(row=>row.id>0);
    if(offered!==take)return;
    takePack.replaceChildren(...packs.map(row=>new Option(row.name,row.id)));
    if(packs.some(row=>row.id===take.pack))takePack.value=take.pack;
    status.textContent=packs.length?"Choose an SD pack and name for this take.":"No SD pack available.";
  }catch(e){if(offered===take)status.textContent=e.message;}
}
takeForm.onsubmit=async e=>{
  e.preventDefault();const take=offered;
  if(!take||!takePack.value)return;
  for(const field of takeForm.elements)field.disabled=true;
  bridge.disabled=true;status.textContent="Saving take and checking the card…";
  try{
    const id=Number(takePack.value),name=document.querySelector("#takeName").value.trim();
    let result;
    if(takeTrack.value===""){const row=await take.save(id,name);result="Verified on SD · "+row.name;}
    else{const dest=Number(takeTrack.value);const row=await kit.printPhrase(id,dest,name,take.readWave,take.isCurrent);result=printResult(row,dest);}
    if(offered===take){status.textContent=result;takeForm.hidden=true;offered=null;}
  }catch(e){if(offered===take)status.textContent=e.message;}
  finally{for(const field of takeForm.elements)field.disabled=false;bridge.disabled=false;}
};
function showScan(scan){
  liveScan.hidden=false;
  drawDisplay(liveScan.querySelector("svg"),{page:"engines",menuIndex:0,scan},menus.engines);
}
bridge.onclick=async()=>{
  if(disconnect){arpArmAttempt++;arpReturnPanel.hidden=true;arpReturn=null;stopLine();phrasePanel.hidden=true;recorder=null;disconnect();disconnect=null;bridgeSongSearch.setApi(null);updateBridgeLink(null);kit=null;kitPanel.hidden=true;kitPanel.open=false;liveScan.hidden=true;takeForm.hidden=true;offered=null;bridge.textContent="Connect FM-1 bridge";browse.disabled=false;setConnectionState("disconnected","Bridge disconnected. Reconnect FM-1 or Circuit Rhythm by USB and choose Connect FM-1 bridge to retry.");syncStatusBar();return;}
  bridge.disabled=true;browse.disabled=true;form.hidden=true;result.hidden=true;audio.pause();
  setConnectionState("waiting",describeBridgeWaiting("bridge"));
  try{disconnect=await connectBridge(s=>{status.textContent=s;syncStatusBar();},showScan,offerTake,k=>{kit=k;kitPanel.hidden=false;syncStatusBar();},r=>{recorder=r;phrasePanel.hidden=false;syncStatusBar();},
    {trackTwoPicker:new URLSearchParams(location.search).get("track-two")!=="off",
      onHostedArpReturn:api=>{arpReturn=api;arpReturnPanel.hidden=false;showArpRoute(null);},
      onHostedArpRoute:showArpRoute,
      onTransport:updateKitTransport,
      onProjectChange:invalidateProjectChoice,
      onSongInventory:api=>bridgeSongSearch.setApi(api),
      onSongInventoryInvalidated:reason=>bridgeSongSearch.invalidate(reason),
      onLink:state=>{updateBridgeLink(state);syncStatusBar();},
      lengthMode:()=>document.querySelector("#takeLength").value,onMode:value=>{document.querySelector("#recordMode").value=value;syncStatusBar();}});bridge.textContent="Disconnect bridge";setConnectionState("connected",status.textContent);syncStatusBar();}
  catch(e){updateBridgeLink(null);const info=classifyConnectionError(e,{target:"bridge",portNames:await connectedPortNames()});setConnectionState(info.state,info.message,{retryAction:info.retryable?"bridge":null});browse.disabled=false;}finally{bridge.disabled=false;}
};
const options=(select,rows)=>select.replaceChildren(...rows.map(r=>new Option(r.name,String(r.id))));
async function files(){
  form.querySelector("button").disabled=true;packList.disabled=true;slotList.replaceChildren();result.hidden=true;audio.pause();
  try{
    const files=await rhythmDirectory(access,Number(packList.value));options(slotList,files);
    form.querySelector("button").disabled=!files.length;
    setConnectionState("connected",files.length+" WAV files.");
  }catch(e){
    const info=classifyConnectionError(e,{target:"browse",portNames:await connectedPortNames()});
    if(info.stopRequired)setConnectionState(info.state,info.message,{retryAction:"files"});
    else status.textContent=e.message;
  }finally{packList.disabled=false;}
}
browse.onclick=async()=>{
  browse.disabled=bridge.disabled=true;
  setConnectionState("waiting",describeBridgeWaiting("browse"));
  try{access=await navigator.requestMIDIAccess({sysex:true});const rows=await rhythmDirectory(access);options(packList,rows);
    form.hidden=!rows.length;if(rows.length){await files();setConnectionState("connected",status.textContent);}else setConnectionState("connected","No packs found.");
  }catch(e){const info=classifyConnectionError(e,{target:"browse",portNames:await connectedPortNames()});setConnectionState(info.state,info.message,{retryAction:info.retryable?"browse":null});}finally{browse.disabled=bridge.disabled=false;}
};
packList.onchange=async()=>{browse.disabled=bridge.disabled=true;try{await files();}finally{browse.disabled=bridge.disabled=false;}};
slotList.onchange=()=>{result.hidden=true;audio.pause();};
const copyForm=document.querySelector("#packCopy"),copyPack=document.querySelector("#copyPack"),copyName=document.querySelector("#copyName");
let copySource=null;
function offerCopy(from,slot,name){
  copySource={from,slot};copyName.value=copyStem(name);
  options(copyPack,[...packList.options].filter(o=>Number(o.value)!==from && Number(o.value)>0).map(o=>({id:Number(o.value),name:o.textContent})));
  copyForm.hidden=!copyPack.options.length;
}
copyForm.onsubmit=async e=>{
  e.preventDefault();
  if(!copySource||!copyPack.value)return;
  const source=copySource;
  for(const field of copyForm.elements)field.disabled=true;
  browse.disabled=bridge.disabled=true;
  status.textContent="Copying to "+copyPack.selectedOptions[0].textContent+"…";
  try{const row=await copyRhythmSample(access,source.from,source.slot,Number(copyPack.value),copyName.value.trim());
    status.textContent="Verified on SD: "+copyPack.selectedOptions[0].textContent+" / "+row.name;}
  catch(err){status.textContent=err.message;}
  finally{for(const field of copyForm.elements)field.disabled=false;browse.disabled=bridge.disabled=false;}
};
form.onsubmit=async event=>{
  event.preventDefault();
  if (form.querySelector("button").disabled) return;
  const pack=Number(packList.value)+1, slot=Number(slotList.value)+1, name=slotList.selectedOptions[0].textContent;
  browse.disabled=bridge.disabled=true;
  for (const field of form.elements) field.disabled=true;
  result.hidden=true; audio.pause(); audio.removeAttribute("src"); audio.load();
  if (url) URL.revokeObjectURL(url);
  status.textContent="Reading pack "+pack+", slot "+slot+"…";
  try {
    if(!navigator.requestMIDIAccess) throw Error("Open this page in Edge or Chrome on the laptop.");
    const wav=await fetchRhythmSample(access,pack-1,slot-1);
    const {rate,count,peaks}=wavePreview(wav);
    const ctx=document.querySelector("canvas").getContext("2d");
    ctx.fillStyle="#0b1016";ctx.fillRect(0,0,240,240);
    ctx.fillStyle="#84e7c2";ctx.font="bold 16px monospace";ctx.fillText("RHYTHM  /  PACK "+pack,12,27);
    ctx.fillStyle="#f2f5f8";ctx.font="bold 17px monospace";ctx.fillText(name,12,59,216);
    ctx.fillStyle="#43555e";ctx.fillRect(12,132,216,1);
    ctx.fillStyle="#84e7c2";
    peaks.forEach(([lo,hi],i)=>ctx.fillRect(20+i*200/peaks.length,132-hi*64/32768,Math.ceil(200/peaks.length),Math.max(1,(hi-lo)*64/32768)));
    ctx.fillStyle="#b7c2cc";ctx.font="16px monospace";ctx.fillText((count/rate).toFixed(3)+" s   "+rate/1000+" kHz",12,220);
    url=URL.createObjectURL(new Blob([wav],{type:"audio/wav"}));
    audio.src=url; save.href=url; save.download=name;
    offerCopy(pack-1,slot-1,name);
    result.hidden=false;status.textContent="Read "+count.toLocaleString()+" frames from the Rhythm.";
  } catch(error) {status.textContent=error.message;}
  finally {for(const field of form.elements) field.disabled=false;browse.disabled=bridge.disabled=false;}
};
