import {createMirror,mrRequest} from "./fm1-mirror.js";
import {jacquardPort} from "./jacquard-record.js";

const $=id=>document.getElementById(id);
const modes=$("mode"),lcd=$("lcd"),ctx=lcd.getContext("2d"),pixels=ctx.createImageData(240,240);
const roll=$("roll").getContext("2d");
const colors=["#30c8a0","#ed769b","#729cf6","#b899ed","#84d990","#ef91cb","#69bcda","#c6b5e1"];
let access,fm,out,rhythm,rhythmOut,mirror,refreshTimer,keepAlive,drawTicket=0,portSerial=0;
let running=null,pulse=null,step=-1,transportVersion=0,lastPad=-1,held=0,layout,phrase,notes=[];
const fallback=[20,21,22,23,28,29,30,31];
function load(key){try{return JSON.parse(localStorage.getItem(key));}catch{return null;}}
function layoutPads(){
  const p=layout?.pads;
  return Array.isArray(p)&&p.length===8&&new Set(p).size===8&&p.every(i=>Number.isInteger(i)&&i>=0&&i<32)?p:fallback;
}
function renderKit(){
  const pads=layoutPads();$("kit").replaceChildren(...pads.map((p,i)=>{
    const el=document.createElement("span");el.textContent=i+1;el.className="pad"+(held&(1<<i)?" active":"")+(lastPad===i?" last":"");
    el.style.gridColumn=String(1+p%8);el.style.gridRow=String(1+(p>>3));el.style.setProperty("--color",colors[i]);return el;
  }));$("event").textContent=lastPad<0?"":("Last pad "+(lastPad+1));
}
function readDraft(){
  const b=load("circuitbuddy.rhythm.followProject");
  phrase=b?load("CircuitBuddy.Jacquard."+b.pack+"."+b.project):null;
  notes=[];for(const [s,n] of Object.entries(phrase?.notes||{})){
    for(const voice of [n,...(phrase.chords?.[s]||[])])notes.push({start:Number(s),...voice});
  }
  layout=load("CircuitBuddy.drumLayout");renderKit();drawRoll();
}
function drawRoll(){
  const w=roll.canvas.width,h=roll.canvas.height,left=43,right=w-12,top=30,bottom=h-15;
  roll.fillStyle="#121e26";roll.fillRect(0,0,w,h);roll.font="14px sans-serif";
  const bars=Math.max(1,phrase?.bars||1),dx=(right-left)/(bars*16);
  for(let i=0;i<bars;i+=Math.max(1,Math.ceil(bars/16))){
    const x=left+i*16*dx;roll.fillStyle="#91a9b6";roll.fillText("Bar "+(i+1),x+4,19);
    roll.fillStyle="#42535f";roll.fillRect(x,top,1,bottom-top);
  }
  if(!notes.length){roll.fillStyle="#bfd0d9";roll.fillText("No saved WTS notes in the linked project.",left+8,(top+bottom)/2);return;}
  let low=127,high=0;for(const n of notes){low=Math.min(low,n.pitch);high=Math.max(high,n.pitch);}
  const dy=(bottom-top)/(high-low+1),labels=["C","C♯","D","D♯","E","F","F♯","G","G♯","A","A♯","B"];
  for(let p=low;p<=high;p++){
    const y=top+(high-p)*dy;
    if(p%12===0||p===high){roll.fillStyle="#273843";roll.fillRect(left,y,right-left,1);roll.fillStyle="#a8bdc9";roll.fillText(labels[p%12]+(Math.floor(p/12)-1),4,y+12);}
  }
  for(const n of notes){const x=left+n.start*dx,y=top+(high-n.pitch+.5)*dy,th=Math.max(2,Math.min(12,dy-1));
    roll.fillStyle="#76c6e9";roll.fillRect(x,y-th/2,Math.max(2,Math.min(right-x,n.gate*dx/6)-1),th);}
}
function showTransport(){
  const next=running&&pulse!==null?Math.floor(pulse/6):-1;
  if(next===step && $("transport").dataset.state===String(running))return;
  step=next;$("transport").dataset.state=String(running);
  $("transport").textContent=running===null?"Waiting for transport":running?(step>=0?"Playing · step "+(step+1)+" / 16":"Playing"):"Stopped";
  const cells=$("playhead").children;for(let i=0;i<cells.length;i++)cells[i].classList.toggle("on",i===step);
}
function onRhythm({data:d}){
  if(d[0]===250||d[0]===251){transportVersion++;running=true;if(d[0]===250)pulse=95;showTransport();}
  else if(d[0]===252){transportVersion++;running=false;pulse=null;showTransport();}
  else if(d[0]===248 && running===true && pulse!==null){pulse=(pulse+1)%96;showTransport();}
  else if(d[0]===175 && d[1]===116 && d[2]>0 && d[2]<=8){lastPad=d[2]-1;renderKit();}
  else if(d[0]===175 && (d[1]===113||d[1]===114)){
    held=d[1]===114?(held&128)|d[2]:(held&127)|((d[2]&1)<<7);renderKit();
  }
}
function syncStatus(){
  if(modes.value==="mirror")$("status").textContent=!fm||!out?"Waiting for CircuitBuddy FM‑1":mirror.stats.fills+mirror.stats.rects?"Live FM‑1 screen · USB MIDI":"Requesting the FM‑1 screen…";
  else $("status").textContent=rhythm?"Rhythm transport · linked project draft":"Waiting for Circuit Rhythm";
}
function drawMirror(){
  drawTicket=0;if(modes.value!=="mirror")return;
  for(let i=0;i<mirror.screen.length;i++){
    const c=mirror.screen[i],j=i*4;
    pixels.data[j]=(c>>11)*255/31;pixels.data[j+1]=((c>>5)&63)*255/63;pixels.data[j+2]=(c&31)*255/31;pixels.data[j+3]=255;
  }
  ctx.putImageData(pixels,0,0);lcd.dataset.frames=String(mirror.stats.fills+mirror.stats.rects);syncStatus();
}
function stopStream(){
  clearInterval(keepAlive);clearTimeout(refreshTimer);refreshTimer=0;
  if(out?.state==="connected" && keepAlive)out.send(mrRequest(0));keepAlive=0;
  cancelAnimationFrame(drawTicket);drawTicket=0;
}
function startStream(){
  stopStream();mirror=createMirror({rect(){if(!drawTicket)drawTicket=requestAnimationFrame(drawMirror);},gap(){
    if(!refreshTimer)refreshTimer=setTimeout(()=>{refreshTimer=0;if(out?.state==="connected"){mirror.resync();out.send(mrRequest(2));}},250);
  }});
  ctx.clearRect(0,0,240,240);lcd.dataset.frames="0";
  if(fm && out && modes.value==="mirror"){out.send(mrRequest(2));keepAlive=setInterval(()=>{if(out?.state==="connected")out.send(mrRequest(mirror.stats.rects+mirror.stats.fills?1:2));},1500);}
  syncStatus();
}
function onFM({data}){if(modes.value==="mirror" && data[0]===240)mirror.feed(data);}
async function ports(){
  const connected=(group,name)=>[...group.values()].find(p=>p.name===name && p.state==="connected");
  const f=connected(access.inputs,"CircuitBuddy FM-1"),o=connected(access.outputs,"CircuitBuddy FM-1");
  const r=connected(access.inputs,"Circuit Rhythm"),ro=connected(access.outputs,"Circuit Rhythm");
  if(f===fm && o===out && r===rhythm && ro===rhythmOut){syncStatus();return;}
  const ticket=++portSerial,changeRhythm=r!==rhythm||ro!==rhythmOut;
  stopStream();fm?.removeEventListener("midimessage",onFM);rhythm?.removeEventListener("midimessage",onRhythm);
  fm=f;out=o;rhythm=r;rhythmOut=ro;
  if(changeRhythm){running=pulse=null;held=0;lastPad=-1;showTransport();renderKit();}
  await Promise.all([f,o,r,ro].filter(Boolean).map(p=>p.open()));if(ticket!==portSerial)return;
  fm?.addEventListener("midimessage",onFM);rhythm?.addEventListener("midimessage",onRhythm);startStream();
  if(r && ro){
    const version=transportVersion;
    try{const state=await jacquardPort(r,ro).status();
      if(ticket===portSerial && version===transportVersion){running=state.running;pulse=state.pulse<96?state.pulse:null;showTransport();}
    }catch{/* Native MIDI Start and Stop still work outside the companion. */}
  }
}
async function connect(){
  try{access=await navigator.requestMIDIAccess({sysex:true});access.onstatechange=()=>ports().catch(fail);await ports();$("connect").hidden=true;}
  catch(e){fail(e);}
}
function fail(error){$("status").textContent=error.message;$("connect").hidden=false;}
function view(){
  const ext=modes.value==="extended";lcd.hidden=ext;$("extended").hidden=!ext;
  const u=new URL(location.href);u.searchParams.set("mode",modes.value);history.replaceState(null,"",u);localStorage.setItem("CircuitBuddy.displayMode",modes.value);
  readDraft();showTransport();startStream();
}
modes.value=(new URL(location.href).searchParams.get("mode")||localStorage.getItem("CircuitBuddy.displayMode"))==="extended"?"extended":"mirror";
modes.onchange=view;$("connect").onclick=connect;
addEventListener("storage",e=>{if(!e.key||e.key==="circuitbuddy.rhythm.followProject"||e.key==="CircuitBuddy.drumLayout"||e.key.startsWith("CircuitBuddy.Jacquard."))readDraft();});
addEventListener("pagehide",()=>{stopStream();});addEventListener("pageshow",e=>{if(e.persisted)startStream();});
view();connect();
