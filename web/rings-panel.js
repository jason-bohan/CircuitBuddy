import {AudioRig} from "./audio.js";
import {loadRings} from "./rings-voice.js";
import {moveChord,setGate} from "./rings-edits.js";
import {OrganLoop} from "./organ-loop.js";
import {drawOrganNotes} from "./organ-roll.js";

const $=id=>document.getElementById(id);
const rig=new AudioRig(), held=new Map(), pending=new Map();
const names=["C","C♯","D","D♯","E","F","F♯","G","G♯","A","A♯","B"];
const codes=["KeyA","KeyW","KeyS","KeyE","KeyD","KeyF","KeyT","KeyG","KeyY","KeyH","KeyU","KeyJ","KeyK"];
const noteName=p=>names[p%12]+(Math.floor(p/12)-1);
let base=60, voice, loading, analyser, samples, ringsGain, drawing=false, lastSignal=0;
let playing=false, transportVersion=0, timer, origin=0, nextStep=0, cursor=-1;
const pattern=[new Set([0,8,10]),new Set([4,12])];
const macros=[64,0,127,64,0,0,127,0];
let stepDuration=15/100, backing=null, revision=null, projectLoading=false;
let take=new OrganLoop(16), armed=false, drawCursor;
const hitEdits=new Map(), recordedAt=new Map(), sequencerTimers=new Set();
const tick=()=>timer?Math.max(0,Math.round((rig.ctx.currentTime-origin)/stepDuration)):0;
let selection=null;
function selectedNote(){
  return selection && take.notes.find(n=>n.step===selection.step && n.pitch===selection.pitch);
}
function updateEditor(){
  const note=selectedNote(), enabled=note&&!armed;
  for(const rect of $("roll").querySelectorAll("[data-pitch]")){
    const {start,pitch,gate}=rect.dataset;
    rect.setAttribute("role","button");
    rect.setAttribute("tabindex",armed?"-1":"0");
    rect.setAttribute("aria-label",noteName(+pitch)+" at step "+(+start+1)+", gate "+gate);
    rect.setAttribute("aria-pressed",Boolean(note && +pitch===note.pitch && +start===note.step));
    rect.classList.toggle("chord-peer",Boolean(note && +start===note.step));
  }
  $("editSelection").textContent=armed?"Finish recording to edit notes.":
    note?noteName(note.pitch)+" · step "+(note.step+1)+" · gate "+note.gate+(note.gate===1?" step":" steps"):
    "Select a note to edit its chord or gate.";
  $("chordLeft").disabled=!enabled||note.step===0;
  $("chordRight").disabled=!enabled||note.step===15;
  $("gateShorter").disabled=!enabled||note.gate===1;
  $("gateLonger").disabled=!enabled||note.gate===16;
}
function selectRect(event){
  const rect=event.target.closest("[data-pitch]");
  if(!rect||armed)return;
  selection={step:+rect.dataset.start,pitch:+rect.dataset.pitch};updateEditor();
}
$("roll").addEventListener("click",selectRect);
$("roll").addEventListener("keydown",event=>{
  if(event.key==="Enter"||event.key===" "){event.preventDefault();selectRect(event);}
});
function editSelection(steps,gateDelta){
  const note=selectedNote();
  if(!note||armed)return;
  try{
    const step=note.step+steps, gate=note.gate+gateDelta;
    const notes=steps?moveChord(take.notes,note.step,step):setGate(take.notes,step,note.pitch,gate);
    // Preserve releases already in flight while retiring the earlier recording undo.
    const edited=new OrganLoop(16);
    edited.notes=notes;edited.ends=take.ends;
    if(gateDelta){
      const id=0x80000000+step*128+note.pitch;
      if(edited.ends.has(id))edited.ends.set(id,edited.ends.get(id)+gateDelta);
    }
    take=edited;selection={step,pitch:note.pitch};
    recordedAt.clear();roll();
  }catch(error){$("editSelection").textContent=error.message;}
}
$("chordLeft").onclick=()=>editSelection(-1,0);
$("chordRight").onclick=()=>editSelection(1,0);
$("gateShorter").onclick=()=>editSelection(0,-1);
$("gateLonger").onclick=()=>editSelection(0,1);
function roll(){
  const notes=new Map(take.notes.map(n=>[n.step*128+n.pitch,n]));
  for(const n of take.held.values()){
    const step=n.tick%16,gate=Math.max(1,Math.min(16,tick()-n.tick));
    notes.set(step*128+n.pitch,{...n,step,gate});
  }
  drawCursor=drawOrganNotes($("roll"),{length:16,notes:[...notes.values()]});
  updateEditor();drawCursor(cursor);$("undo").disabled=!take.canUndo||armed;
}
function recUI(){
  $("record").setAttribute("aria-pressed",armed);
  $("record").textContent=armed?(timer?"● Finish recording":"● Armed · press Play"):"● Record Rings";
  roll();
}
function capture(id,{pitch,velocity}){
  const at=tick();take.attack(id,pitch,velocity,at);
  recordedAt.set((at%16)*128+pitch,at);roll();
}
function finish(){
  if(armed){take.finish(tick());armed=false;}
  recUI();
}
$("record").onclick=()=>{
  if(armed){finish();return;}
  take.beginPass(16);armed=true;
  if(timer)for(const [id,n] of held)capture(id,n);
  recUI();
};
$("undo").onclick=()=>{if(take.undoLastPass()){recordedAt.clear();roll();}};
recUI();

async function audio(){
  await rig.enable();
  if(!ringsGain){
    rig.master(backing?.master??75,backing?.filter??0,true);rig.tempo(15/stepDuration);
    ringsGain=rig.ctx.createGain();
    analyser=rig.ctx.createAnalyser();analyser.fftSize=2048;
    samples=new Float32Array(analyser.fftSize);
    ringsGain.connect(analyser);analyser.connect(rig.filter);
    updateLevel();
  }
  if(!voice){
    if(!loading)loading=loadRings(rig.ctx,ringsGain).then(v=>voice=v).finally(()=>{loading=null;});
    await loading;
  }
  lastSignal=performance.now();
  if(!drawing){drawing=true;requestAnimationFrame(draw);}
}
function updateLevel(){
  if(ringsGain)ringsGain.gain.setTargetAtTime(Number($("level").value)/75,rig.ctx.currentTime,.01);
}
$("level").addEventListener("input",updateLevel);
function error(e){$("status").textContent="Audio unavailable · "+e.message;}

function paintKeys(){
  const pitches=new Set(Array.from(held.values(),v=>v.pitch));
  for(const key of $("keys").children)key.setAttribute("aria-pressed",pitches.has(+key.dataset.pitch));
  $("pitches").textContent=[...pitches].sort((a,b)=>a-b).map(noteName).join(" · ")||"—";
}
async function down(id,pitch,velocity=100){
  if(projectLoading)return;
  if(held.has(id))up(id);
  const token={pitch,velocity};held.set(id,token);pending.set(id,token);paintKeys();
  if(armed&&timer)capture(id,token);
  try{
    await audio();
    if(pending.get(id)!==token)return;
    voice.noteOn(id,pitch,velocity);
    if(!held.has(id))voice.noteOff(id);
  }catch(e){if(pending.get(id)===token){up(id);error(e);}}
  finally{if(pending.get(id)===token)pending.delete(id);}
}
function up(id){
  if(take.held.has(id)){take.release(id,tick());roll();}
  if(held.delete(id)){voice?.noteOff(id);paintKeys();}
}
function releaseAll(){
  for(const id of [...held.keys()])up(id);
  pending.clear();voice?.panic();paintKeys();
}

function keyboard(){
  $("keys").replaceChildren();
  let whites=0;
  for(let i=0;i<codes.length;i++){
    const pitch=base+i, sharp=names[i%12].includes("♯");
    const key=document.createElement("button");key.className=sharp?"black":"white";
    key.dataset.pitch=pitch;key.setAttribute("aria-label",noteName(pitch));key.setAttribute("aria-pressed","false");
    if(sharp)key.style.left=whites*12.5+"%";else whites++;
    const letter=document.createElement("small");letter.textContent=codes[i].slice(3);
    key.append(noteName(pitch),letter);
    key.onpointerdown=e=>{
      if(e.button!==0)return;
      e.preventDefault();key.setPointerCapture(e.pointerId);down("pad"+e.pointerId,pitch);
    };
    key.onlostpointercapture=key.onpointercancel=key.onpointerup=e=>up("pad"+e.pointerId);
    key.onclick=async e=>{if(e.detail===0){const id="click"+pitch;await down(id,pitch);up(id);}};
    $("keys").append(key);
  }
  $("octave").textContent=noteName(base)+"–"+noteName(base+12);
  $("lower").disabled=base===48;$("higher").disabled=base===72;
  paintKeys();
}
function octave(delta){releaseAll();base+=delta;keyboard();}
$("lower").onclick=()=>octave(-12);$("higher").onclick=()=>octave(12);
window.addEventListener("keydown",e=>{
  if(e.metaKey||e.ctrlKey||e.altKey||e.target.closest?.("input,select,textarea"))return;
  const i=codes.indexOf(e.code);
  if(i>=0){e.preventDefault();if(!e.repeat)down(e.code,base+i);}
});
window.addEventListener("keyup",e=>up(e.code));
keyboard();

const cells=[[],[]];
for(let row=0;row<2;row++){
  const name=row?"Snare":"Kick", label=document.createElement("span");label.textContent=name;
  $("sequence").append(label);
  for(let step=0;step<16;step++){
    const cell=document.createElement("button");cell.className=row?"snare":"kick";
    cell.setAttribute("aria-label",name+" step "+(step+1));cell.setAttribute("aria-pressed",pattern[row].has(step));
    cell.onclick=()=>{
      if(pattern[row].has(step))pattern[row].delete(step);else pattern[row].add(step);
      hitEdits.set(row*16+step,[row,step,pattern[row].has(step)]);
      cell.setAttribute("aria-pressed",pattern[row].has(step));
    };
    cells[row].push(cell);$("sequence").append(cell);
  }
}
function showStep(step){
  if(step===cursor)return;
  for(const row of cells){row[cursor]?.classList.remove("cursor");row[step]?.classList.add("cursor");}
  cursor=step;
  if(take.held.size)roll();else drawCursor?.(step);
}
function soundStep(absolute,at){
  const step=absolute%(backing?.patternLength??16);
  for(let row=0;row<(backing?8:2);row++){
    const track=backing?.tracks[row],hit=backing?.steps[row*64+step];
    const on=row<2&&step<16?pattern[row].has(step):hit?.on;
    if(on&&!track?.mute){
      const repeats=hit?.repeats??1;
      for(let i=0;i<repeats;i++)rig.drum(track?.sound??row,hit?.velocity??96,at+i*stepDuration/repeats,track?.macro??macros);
    }
  }
  const handle=setTimeout(()=>{
    sequencerTimers.delete(handle);
    for(const event of take.events(absolute)){
      if(event.type==="off")voice.endGate(event.id);
      else if(event.type==="on" && recordedAt.get((absolute%16)*128+event.note)!==absolute)
        voice.noteOn(event.id,event.note,event.velocity);
    }
  },Math.max(0,1000*(at-rig.ctx.currentTime)));
  sequencerTimers.add(handle);
}
function schedule(){
  const now=rig.ctx.currentTime;
  // Skip elapsed steps after an event-loop stall instead of playing a burst.
  nextStep=Math.max(nextStep,Math.ceil((now-origin)/stepDuration));
  while(origin+nextStep*stepDuration<now+.085){
    soundStep(nextStep,origin+nextStep*stepDuration);
    nextStep++;
  }
}
function stopBeat(){
  finish();
  for(const handle of sequencerTimers)clearTimeout(handle);
  sequencerTimers.clear();
  for(const id of take.ends.keys())voice?.endGate(id);
  take.ends.clear();recordedAt.clear();
  playing=false;transportVersion++;clearInterval(timer);timer=null;rig.stopDrums();showStep(-1);
  $("play").textContent="▶ Play Backbeat";$("play").setAttribute("aria-pressed","false");
  $("status").textContent="Stopped";
}
function stop(){stopBeat();releaseAll();}
$("play").onclick=async()=>{
  if(playing){stopBeat();return;}
  const version=++transportVersion;playing=true;
  $("play").setAttribute("aria-pressed","true");$("play").textContent="■ Stop Backbeat";$("status").textContent="Opening audio…";
  try{
    await audio();if(version!==transportVersion)return;
    origin=rig.ctx.currentTime+.04;nextStep=0;schedule();timer=setInterval(schedule,20);
    if(armed)for(const [id,n] of held)capture(id,n);
    recUI();
    $("status").textContent="Buddy Backbeat looping";
  }catch(e){if(version===transportVersion){stop();error(e);}}
};
$("stop").onclick=stop;
document.addEventListener("visibilitychange",()=>{if(document.hidden)stop();});
window.addEventListener("pagehide",stop);
window.addEventListener("blur",releaseAll);

function draw(){
  const canvas=$("scope"),g=canvas.getContext("2d"),dpr=window.devicePixelRatio||1;
  const w=Math.round(canvas.clientWidth*dpr),h=Math.round(canvas.clientHeight*dpr);
  if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
  g.clearRect(0,0,w,h);g.lineWidth=dpr;g.strokeStyle="#21423b";
  g.beginPath();
  for(let i=1;i<16;i++){const x=w*i/16;g.moveTo(x,0);g.lineTo(x,h);}
  for(let i=1;i<4;i++){const y=h*i/4;g.moveTo(0,y);g.lineTo(w,y);}g.stroke();
  if(analyser){
    analyser.getFloatTimeDomainData(samples);
    if(samples.some(value=>Math.abs(value)>.0001))lastSignal=performance.now();
  }
  g.beginPath();g.strokeStyle="#93edc6";g.lineWidth=1.7*dpr;
  for(let i=0;i<=512;i++){
    const x=w*i/512,y=h*(.5-Math.max(-.46,Math.min(.46,(samples?.[i]||0)*1.6)));
    if(i===0)g.moveTo(x,y);else g.lineTo(x,y);
  }
  g.stroke();
  if(playing&&timer&&rig.ctx.currentTime>=origin)showStep(Math.floor((rig.ctx.currentTime-origin)/stepDuration)%16);
  if(!playing&&performance.now()-lastSignal>250)drawing=false;
  if(drawing)requestAnimationFrame(draw);
}
draw();
window.addEventListener("resize",()=>{if(!drawing)draw();});

let access,port;
function selectInput(){
  if(port){
    port.onmidimessage=null;
    for(const id of pending.keys())if(id.startsWith("midi:"))pending.delete(id);
    for(const id of [...held.keys()])if(id.startsWith("midi:"))up(id);
  }
  port=access.inputs.get($("inputs").value);
  if(!port)return;
  port.onmidimessage=({data:[status,pitch,v]})=>{
    const channel=status&15, op=status&240,id="midi:"+channel+":"+pitch;
    if(op===144&&v)down(id,pitch,v);
    else if(op===128||op===144)up(id);
    else if(op===176&&(pitch===120||pitch===123)){
      for(const key of [...held.keys()])if(String(key).startsWith("midi:"+channel+":"))up(key);
    }
  };
}
function listInputs(){
  const select=$("inputs"),previous=select.value;
  const connected=[...access.inputs.values()].filter(p=>p.state==="connected");
  select.replaceChildren(new Option("Choose MIDI input",""),...connected.map(p=>new Option(p.name,p.id)));
  select.value=connected.some(p=>p.id===previous)?previous:"";
  if(!port || port.id!==select.value || port.state!=="connected")selectInput();
  select.hidden=false;
}
$("inputs").onchange=selectInput;
$("midi").onclick=async()=>{
  try{
    if(!navigator.requestMIDIAccess)throw Error("Web MIDI is unavailable in this browser");
    await audio();access=await navigator.requestMIDIAccess();listInputs();access.onstatechange=listInputs;
    $("midi").hidden=true;
  }catch(e){$("status").textContent="MIDI setup · "+e.message;}
};

const projectPath="/api/simulator/buddy-backbeat/rings";
let saving=false;
async function card(body){
  const options={cache:"no-store",signal:AbortSignal.timeout(8000)};
  if(body)Object.assign(options,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const response=await fetch(projectPath,options);
  if(!response.headers.get("content-type")?.includes("application/json"))throw Error("Open Rings in the local song simulator to use project storage.");
  const data=await response.json();
  if(!response.ok)throw Error(data.error||"Project storage unavailable");
  return data;
}
async function reloadProject(practice=false){
  if(saving||projectLoading)return;
  projectLoading=true;
  const main=document.querySelector("main");main.inert=true;
  try{
    const data=await card(),song=data.pattern,lane=song.rings;
    const usePractice=practice && !lane;
    let notes=lane?.notes??[];
    if(usePractice){
      notes=[[60,64,67],[62,65,69]].flatMap((chord,index)=>
        chord.map(pitch=>({step:index*8,pitch,velocity:96,gate:2})));
    }
    const nextTake=OrganLoop.load({length:16,notes,rotor:{}});
    stop();backing=song;revision=data.revision;stepDuration=15/song.bpm;
    if(rig.ctx){rig.master(song.master,song.filter,true);rig.tempo(song.bpm);}
    $("tempo").textContent=song.bpm+" BPM";
    for(const [row,buttons] of cells.entries()){
      pattern[row].clear();
      buttons.forEach((button,step)=>{
        const on=song.steps[64*row+step].on;
        if(on)pattern[row].add(step);
        button.setAttribute("aria-pressed",on);
      });
    }
    take=nextTake;selection=null;base=lane?.base??60;$("level").value=lane?.level??75;
    hitEdits.clear();keyboard();updateLevel();recUI();
    $("projectMessage").textContent=usePractice?"Two practice chords · unsaved":revision?"Loaded Buddy Backbeat · revision "+revision:"New Buddy Backbeat";
  }catch(e){$("projectMessage").textContent=e.message;}
  finally{main.inert=false;projectLoading=false;$("saveProject").disabled=revision===null;}
}
$("loadProject").onclick=()=>reloadProject();
$("saveProject").onclick=async()=>{
  if(saving||projectLoading||revision===null)return;
  finish();saving=true;
  $("saveProject").disabled=$("loadProject").disabled=true;
  const hits=[...hitEdits.values()];
  try{
    const rings={length:16,notes:take.snapshot().notes,level:Number($("level").value),base};
    const result=await card({revision,rings,hits});
    revision=result.revision;
    for(const hit of hits){
      const key=hit[0]*16+hit[1];
      if(hitEdits.get(key)===hit)hitEdits.delete(key);
    }
    $("projectMessage").textContent="Saved Buddy Backbeat · revision "+revision;
  }catch(e){$("projectMessage").textContent=e.message;}
  finally{saving=false;$("saveProject").disabled=$("loadProject").disabled=false;}
};
reloadProject(new URLSearchParams(location.search).get("take")==="chords");
