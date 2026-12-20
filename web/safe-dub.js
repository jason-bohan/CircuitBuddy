const RATE = 48000, SOURCE_MAX = 15;
const allSlots = Array.from({length:8},(_,i)=>i+1);
const $=id=>document.getElementById(id);
const source=$("sourceSlot"),target=$("targetSlot"),file=$("loopFile"),player=$("dubPlayer");
let db,entries=[],draft=null,previewURL=null,generation=0,rendering=false,saving=false;

function openSlots(){
  return new Promise((resolve,reject)=>{
    const request=indexedDB.open("CircuitBuddy.SafeDub",1);
    request.onupgradeneeded=()=>request.result.createObjectStore("slots",{keyPath:"slot"});
    request.onsuccess=()=>resolve(request.result);
    request.onerror=()=>reject(request.error);
  });
}
function readSlots(){
  return new Promise((resolve,reject)=>{
    const req=db.transaction("slots").objectStore("slots").getAll();
    req.onsuccess=()=>resolve(req.result);
    req.onerror=()=>reject(req.error);
  });
}
function addSlot(record){
  // add, never put: another tab winning the slot is an error, not an overwrite.
  return new Promise((resolve,reject)=>{
    const tx=db.transaction("slots","readwrite");
    const req=tx.objectStore("slots").add(record);
    tx.oncomplete=resolve;
    tx.onabort=()=>reject(req.error??tx.error);
  });
}
const message=text=>{$("status").textContent=text;};
function controls(){
  source.disabled=saving||!source.value;
  target.disabled=saving||!target.value;
  file.disabled=saving;
  $("importLoop").disabled=!db||saving||rendering||!file.files.length||!target.value;
  $("auditionDub").disabled=!db||saving||rendering||!source.value||!target.value;
  $("cancelDub").disabled=saving||(!rendering&&!draft);
  $("saveDub").disabled=saving||!draft;
}
function options(select,rows,empty){
  const previous=select.value;
  select.replaceChildren(...(rows.length?rows.map(({slot,name})=>new Option(name,slot)):[new Option(empty,"")]));
  if(rows.some(row=>String(row.slot)===previous))select.value=previous;
}
async function refresh(){
  entries=await readSlots();
  const slots=new Map(entries.map(row=>[row.slot,row]));
  options(source,entries.map(({slot,name})=>({slot,name:slot+" · "+name})),"No source loops");
  options(target,allSlots.filter(slot=>!slots.has(slot)).map(slot=>({slot,name:"Slot "+slot})),"No empty slots");
  $("slotList").replaceChildren(...allSlots.map(slot=>{
    const item=document.createElement("li");
    item.textContent=slots.get(slot)?.name??"Empty";
    return item;
  }));
  controls();
}
function clearDraft(){
  generation++;
  draft=null;
  rendering=false;
  player.pause();
  player.removeAttribute("src");
  player.load();
  player.hidden=true;
  if(previewURL)URL.revokeObjectURL(previewURL);
  previewURL=null;
  controls();
}
async function decode(blob){
  if(!blob.size || blob.size>12*1024*1024)throw Error("Choose an audio file under 12 MiB.");
  const audio=await new OfflineAudioContext(1,1,RATE).decodeAudioData(await blob.arrayBuffer());
  if(audio.numberOfChannels>2 || audio.duration>SOURCE_MAX)throw Error("Choose a mono or stereo loop up to 15 seconds.");
  return audio;
}
async function halfSpeedWav(audio){
  const channels=audio.numberOfChannels;
  const renderer=new OfflineAudioContext(channels,audio.length*2,RATE);
  const voice=renderer.createBufferSource();
  voice.buffer=audio;
  voice.playbackRate.value=.5;
  voice.connect(renderer.destination);
  voice.start();
  const rendered=await renderer.startRendering();
  const frames=rendered.length, bytes=channels*2, wav=new ArrayBuffer(44+frames*bytes);
  const view=new DataView(wav);
  const tag=(offset,text)=>new Uint8Array(wav,offset,text.length).set(new TextEncoder().encode(text));
  const n16=(offset,value)=>view.setUint16(offset,value,true);
  const n32=(offset,value)=>view.setUint32(offset,value,true);
  tag(0,"RIFF");n32(4,wav.byteLength-8);tag(8,"WAVEfmt ");n32(16,16);
  n16(20,1);n16(22,channels);n32(24,RATE);n32(28,RATE*bytes);n16(32,bytes);n16(34,16);
  tag(36,"data");n32(40,frames*bytes);
  const samples=Array.from({length:channels},(_,ch)=>rendered.getChannelData(ch));
  for(let i=0;i<frames;i++)for(let ch=0;ch<channels;ch++){
    const pcm=Math.max(-32768,Math.min(32767,Math.round(samples[ch][i]*32768)));
    view.setInt16(44+i*bytes+ch*2,pcm,true);
  }
  return new Blob([wav],{type:"audio/wav"});
}
async function commit(record,success){
  saving=true;controls();
  try{
    await addSlot(record);
    clearDraft();
    message(success);
  }catch(error){
    clearDraft();
    message(error?.name==="ConstraintError"?"That slot was filled. Nothing was overwritten.":"Could not save to this browser.");
  }finally{
    saving=false;
    try{await refresh();}
    catch{
      db=null;
      controls();
      message($("status").textContent+" Reload to refresh the slot list.");
    }
  }
}
$("importLoop").onclick=async()=>{
  const original=file.files[0],slot=Number(target.value);
  if(!original||!slot||saving||rendering)return;
  clearDraft();saving=true;controls();
  try{await decode(original);}
  catch(error){saving=false;controls();message("Import failed: "+error.message);return;}
  await commit({slot,name:original.name,blob:original},"Imported "+original.name+" into slot "+slot+".");
  file.value="";controls();
};
$("auditionDub").onclick=async()=>{
  const original=entries.find(row=>row.slot===Number(source.value)),slot=Number(target.value);
  if(!original||!slot||saving||rendering)return;
  clearDraft();
  const ticket=generation;
  rendering=true;controls();message("Preparing half-speed audition…");
  try{
    const blob=await halfSpeedWav(await decode(original.blob));
    if(ticket!==generation)return;
    draft={slot,name:original.name.replace(/\.[^.]+$/,"")+" · Half speed.wav",blob};
    previewURL=URL.createObjectURL(blob);
    player.src=previewURL;player.hidden=false;
    message("Preview ready. Press Play to audition, then Save dub to commit.");
  }catch(error){if(ticket===generation)message("Could not dub: "+error.message);}
  finally{if(ticket===generation){rendering=false;controls();}}
};
$("saveDub").onclick=()=>{if(draft&&!saving)void commit(draft,"Saved half-speed dub to slot "+draft.slot+".");};
$("cancelDub").onclick=()=>{clearDraft();message("Dub discarded. Both slots are unchanged.");};
for(const select of [source,target])select.onchange=()=>{clearDraft();message("Choose Prepare half-speed audition to continue.");};
file.onchange=controls;
try{
  db=await openSlots();
  await refresh();
  message(!entries.length?"Choose an empty slot to import your first loop.":
    target.value?"Choose a source and an empty destination.":"All eight browser slots are occupied.");
}catch{message("Browser slots are unavailable. Check storage permissions and reload.");}
