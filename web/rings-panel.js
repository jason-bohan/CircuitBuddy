import {AudioRig} from "./audio.js";
import {loadRings} from "./rings-voice.js";

const $=id=>document.getElementById(id);
const rig=new AudioRig(), held=new Map(), pending=new Map();
const names=["C","C♯","D","D♯","E","F","F♯","G","G♯","A","A♯","B"];
const codes=["KeyA","KeyW","KeyS","KeyE","KeyD","KeyF","KeyT","KeyG","KeyY","KeyH","KeyU","KeyJ","KeyK"];
const noteName=p=>names[p%12]+(Math.floor(p/12)-1);
let base=60, voice, loading, analyser, samples, ringsGain, drawing=false, lastSignal=0;
let playing=false, transportVersion=0, timer, origin=0, nextStep=0, cursor=-1;
const pattern=[new Set([0,8,10]),new Set([4,12])];
const macros=[64,0,127,64,0,0,127,0], stepDuration=15/100;

async function audio(){
  await rig.enable();
  if(!ringsGain){
    rig.master(75,0,true);rig.tempo(100);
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
  if(held.has(id))up(id);
  const token={pitch};held.set(id,token);pending.set(id,token);paintKeys();
  try{
    await audio();
    if(pending.get(id)!==token)return;
    voice.noteOn(id,pitch,velocity);
    if(!held.has(id))voice.noteOff(id);
  }catch(e){if(pending.get(id)===token){up(id);error(e);}}
  finally{if(pending.get(id)===token)pending.delete(id);}
}
function up(id){if(held.delete(id)){voice?.noteOff(id);paintKeys();}}
function releaseAll(){pending.clear();held.clear();voice?.panic();paintKeys();}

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
      cell.setAttribute("aria-pressed",pattern[row].has(step));
    };
    cells[row].push(cell);$("sequence").append(cell);
  }
}
function showStep(step){
  if(step===cursor)return;
  for(const row of cells){row[cursor]?.classList.remove("cursor");row[step]?.classList.add("cursor");}
  cursor=step;
}
function schedule(){
  const now=rig.ctx.currentTime;
  // Skip elapsed steps after an event-loop stall instead of playing a burst.
  nextStep=Math.max(nextStep,Math.ceil((now-origin)/stepDuration));
  while(origin+nextStep*stepDuration<now+.085){
    const step=nextStep%16,at=origin+nextStep*stepDuration;
    for(let row=0;row<2;row++)if(pattern[row].has(step))rig.drum(row,96,at,macros);
    nextStep++;
  }
}
function stopBeat(){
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
