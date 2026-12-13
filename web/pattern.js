"use strict";
const $ = id => document.getElementById(id);
const names = ["Kick","Snare","Hat","Perc"];
const colours = ["#ffa977","#80d3ff","#8ce5a6","#e1b2ff"];
const seed = [[0,4],[4],[0,2,4,6],[3,7]];
const key = "circuitbuddy.pattern.v1";
let steps = Array.from({length:32}, (_,i) => ({on:seed[i>>3].includes(i%8),velocity:96,repeats:1}));
let selected = 0, cursor = -1, clock = null, audio, nextTime, nextCol, generation=0;
const timers = new Set(), sounding = new Set(), pads = [], gestures = new Map();
const heading = document.createElement("span"); $("grid").append(heading);
for(let i=1;i<=8;i++){const el=document.createElement("span");el.className="stepno";el.textContent=i;$("grid").append(el);}
function dirty(){ $("status").textContent="Unsaved changes · Browser storage"; }
function render(){
  pads.forEach((p,i)=>{p.classList.toggle("on", steps[i].on);p.classList.toggle("head", i%8===cursor);p.setAttribute("aria-pressed",steps[i].on);});
  $("track").textContent="TRACK 0"+((selected>>3)+1)+" / "+names[selected>>3].toUpperCase();
  $("step").textContent="STEP 0"+(selected%8+1);$("velocity").value=$("vel").value=steps[selected].velocity;
  $("repeats").value=$("rep").value=steps[selected].repeats;
}
function press(i){
  if(gestures.has(i))return;
  const g={held:false,since:performance.now()}; gestures.set(i,g);
  g.timer=setTimeout(()=>{g.held=true;selected=i;render();},350);
  pads[i].classList.add("held");
}
function release(i,cancel=false){
  const g=gestures.get(i);if(!g)return;
  clearTimeout(g.timer);gestures.delete(i);pads[i].classList.remove("held");
  if(!cancel){if(g.held||performance.now()-g.since>=350)selected=i;
    else {steps[i].on=!steps[i].on;dirty();}}
  render();
}
for(let i=0;i<32;i++){
  if(i%8===0){const label=document.createElement("span");label.className="track";label.textContent=names[i>>3];$("grid").append(label);}
  const p=document.createElement("button");p.className="pad";p.style.setProperty("--ink",colours[i>>3]);p.setAttribute("aria-label",names[i>>3]+" step "+(i%8+1));
  p.onpointerdown=e=>{if(e.button!==0)return;p.setPointerCapture(e.pointerId);press(i);};
  p.onpointerup=()=>release(i);p.onpointercancel=p.onlostpointercapture=()=>release(i,true);
  p.oncontextmenu=e=>e.preventDefault();p.onkeydown=e=>{if(e.code==="Space"||e.code==="Enter"){e.preventDefault();if(!e.repeat)press(i);}};
  p.onkeyup=e=>{if(e.code==="Space"||e.code==="Enter"){e.preventDefault();release(i);}};
  p.onblur=()=>release(i,true);pads.push(p);$("grid").append(p);
}
for(const field of ["velocity","repeats"]) $(field).oninput=()=>{steps[selected][field]=Number($(field).value);dirty();render();};
function hit(row,velocity,at){
  const osc=audio.createOscillator(),gain=audio.createGain(),dur=[.13,.08,.035,.09][row];
  const freq=[145,240,5200,670][row];osc.type=["sine","triangle","square","triangle"][row];
  osc.frequency.setValueAtTime(freq,at);osc.frequency.exponentialRampToValueAtTime(freq*(row===0?.28:.65),at+dur);
  gain.gain.setValueAtTime(velocity/127*(row===2?.035:.14),at);gain.gain.exponentialRampToValueAtTime(.0001,at+dur);
  osc.connect(gain);gain.connect(audio.destination);sounding.add(osc);osc.onended=()=>{sounding.delete(osc);osc.disconnect();gain.disconnect();};
  osc.start(at);osc.stop(at+dur);
}
function schedule(){
  while(nextTime<audio.currentTime+.08){
    const col=nextCol,at=Math.max(audio.currentTime,nextTime),beat=15/Math.max(40,Math.min(240,Number($("tempo").value)||112));
    for(let row=0;row<4;row++){const s=steps[row*8+col];if(s.on)for(let r=0;r<s.repeats;r++)hit(row,s.velocity,at+r*beat/s.repeats);}
    const id=setTimeout(()=>{timers.delete(id);cursor=col;render();},Math.max(0,(at-audio.currentTime)*1000));timers.add(id);
    nextTime=at+beat;nextCol=(col+1)%8;
  }
}
function stop(){
  ++generation;clearInterval(clock);clock=null;for(const t of timers)clearTimeout(t);timers.clear();
  for(const osc of sounding)osc.stop();cursor=-1;$("play").textContent="▶ Play";render();
}
$("play").onclick=async()=>{
  if(clock!==null){stop();return;}const session=++generation;
  try{audio??=new AudioContext();await audio.resume();if(session!==generation)return;
    nextTime=audio.currentTime+.025;nextCol=0;clock=setInterval(schedule,20);schedule();$("play").textContent="■ Stop";
  }catch{stop();$("status").textContent="Audio unavailable. Check browser audio permissions.";}
};
$("tempo").oninput=()=>{if(Number($("tempo").value)<40||Number($("tempo").value)>240)$("tempo").setCustomValidity("40 to 240 BPM");else $("tempo").setCustomValidity("");};
$("tempo").onchange=()=>{$("tempo").value=Math.min(240,Math.max(40,Math.round(Number($("tempo").value)||112)));dirty();};
$("save").onclick=()=>{try{localStorage.setItem(key,JSON.stringify({version:1,bpm:Number($("tempo").value),steps}));$("status").textContent="Saved in this browser";}catch{$("status").textContent="Browser storage unavailable";}};
$("load").onclick=()=>{try{
  const raw=localStorage.getItem(key);if(!raw){$("status").textContent="No saved pattern in this browser";return;}
  const p=JSON.parse(raw);
  if(p.version!==1||!Number.isInteger(p.bpm)||p.bpm<40||p.bpm>240||!Array.isArray(p.steps)||p.steps.length!==32||
    !p.steps.every(s=>s&&typeof s.on==="boolean"&&Number.isInteger(s.velocity)&&s.velocity>=1&&s.velocity<=127&&
      Number.isInteger(s.repeats)&&s.repeats>=1&&s.repeats<=4))throw Error();
  stop();for(const i of gestures.keys())release(i,true);steps=p.steps;$("tempo").value=p.bpm;render();$("status").textContent="Reloaded from this browser";
}catch{$("status").textContent="Could not read saved pattern";}};
document.addEventListener("visibilitychange",()=>{if(document.hidden){stop();for(const i of gestures.keys())release(i,true);}});
render();
