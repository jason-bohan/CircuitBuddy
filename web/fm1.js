import {drawDisplay} from "./display.js";
import {fm1Panel} from "./vendor/fm1panel.js";
import {menus} from "./menus.js";
const embedded=parent!==window, lab=embedded?parent:opener;
document.body.classList.toggle("embedded",embedded);
document.getElementById("midiSetup").onclick=e=>{
 if(!lab||lab.closed)return;
 e.preventDefault();lab.focus();
 const button=lab.document.getElementById("connectHardware");
 button.scrollIntoView({block:"center"});button.focus();
};
const panel=fm1Panel(document.getElementById("panel")), origin=location.origin;
function send(type,data={}){if(lab&&!lab.closed)lab.postMessage({app:"CircuitBuddy",type,...data},origin);}
const lcd=panel.el("svg",{x:306,y:50,width:224,height:224,viewBox:"0 0 240 240","pointer-events":"none",role:"img","aria-label":"FM-1 instrument display"});
lcd.style.width="224px";lcd.style.maxHeight="none";
function displayMessage(message){
 panel.el("text",{x:14,y:124,fill:"white","font-size":27},lcd).textContent=message;
}
displayMessage("Connecting…");
window.addEventListener("message",e=>{
 if(e.origin!==origin||e.source!==lab||e.data?.type!=="state"||e.data.app!=="CircuitBuddy")return;
 const s=e.data;
 if(!s.midi&&!menus[s.page]&&!["arp","trackfx","envelope"].includes(s.page)){lcd.replaceChildren();displayMessage("MIDI offline");}
 else drawDisplay(lcd,s,menus[s.page]);
 panel.buttonsByLabel.PLAY.g.classList.toggle("lit",s.midi&&s.playing);
 panel.buttonsByLabel.REC.g.classList.toggle("lit",!!s.organArmed);
});
function target(g,name,press,release){
 g.setAttribute("role","button");g.setAttribute("tabindex",0);g.setAttribute("aria-label",name);
 let down=false;
 function start(){if(!down){down=true;g.classList.add("lit");press();}}
 function stop(e){if(down){down=false;g.classList.remove("lit");release?.(e);}}
 g.onpointerdown=e=>{if(e.button!==0)return;g.setPointerCapture(e.pointerId);start();};
 g.onpointerup=g.onpointercancel=g.onlostpointercapture=stop;
 g.onkeydown=e=>{if(["Enter"," "].includes(e.key)){e.preventDefault();start();}};
 g.onkeyup=e=>{if(["Enter"," "].includes(e.key)){e.preventDefault();stop(e);}};g.onblur=stop;
 window.addEventListener("blur",stop);
}
let octave=0;
panel.keys.forEach(({g,name},k)=>target(g,name,()=>send("key",{k,note:53+k+12*octave,on:true}),()=>send("key",{k,on:false})));
for(const b of ["PLAY","REC","SAVE","OCT-","OCT+","EDIT","SEQ","SEL","FX","ARP","ENV","LFO","HOME"]){
 target(panel.buttonsByLabel[b].g,b,()=>{if(b.startsWith("OCT"))octave=Math.min(2,Math.max(-2,octave+(b==="OCT+"?1:-1)));else send("button",{b});});
}
let gloTimer=null;
target(panel.buttonsByLabel.GLO.g,"GLO",()=>{
 gloTimer=setTimeout(()=>{gloTimer=null;send("button",{b:"GLO",held:true});},700);
},e=>{
 if(gloTimer===null)return;
 clearTimeout(gloTimer);gloTimer=null;
 if(["pointerup","keyup"].includes(e?.type))send("button",{b:"GLO"});
});
for(const [label,field] of [["KNOB1","velocity"],["KNOB2","repeats"],["KNOB3","insert"],["SELECT","Menu selection"]]){
 const k=panel.knobs[label];let y=null;
 function change(d){k.angle=Math.min(135,Math.max(-135,k.angle+d*6));k.ind.setAttribute("transform",`rotate(${k.angle} ${k.x} ${k.y})`);send(label==="SELECT"?"menuTurn":"delta",{field,d:label==="SELECT"?-d:d});}
 k.g.style.cursor="ns-resize";k.g.setAttribute("tabindex",0);k.g.setAttribute("aria-label",field);
 k.g.onpointerdown=e=>{y=e.clientY;k.g.setPointerCapture(e.pointerId);};k.g.onpointermove=e=>{if(y===null)return;const d=Math.trunc((y-e.clientY)/4);if(d){change(d);y=e.clientY;}};
 k.g.onpointerup=k.g.onpointercancel=k.g.onlostpointercapture=()=>{y=null;};k.g.onkeydown=e=>{if(["ArrowUp","ArrowDown"].includes(e.key)){e.preventDefault();change(e.key==="ArrowUp"?1:-1);}};
}
if(!lab){lcd.replaceChildren();displayMessage("Open lab");document.getElementById("help").innerHTML='<a style="color:white" href="/">Open the CircuitBuddy pattern lab</a> to connect this panel.';}
send("ready");
window.addEventListener("pagehide",()=>send("silence"));
