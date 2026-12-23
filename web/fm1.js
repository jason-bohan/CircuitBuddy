import {tapeKnobBanks} from "./wts-tape.js";
import {drawDisplay} from "./display.js";
import {fm1Panel} from "./vendor/fm1panel.js";
import {controlNames} from "./buddy-play-voice.js";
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
let nativeWtsScan=null,buddyKeys=false,wasPlaying=false,padEditor=null,dragMarker=null,emptyKeys=false;
lcd.addEventListener("pointerdown",e=>{
 const handle=e.target.closest("[data-start],[data-end]");
 if(!handle||!padEditor?.editor.loop||e.button!==0)return;
 dragMarker={id:e.pointerId,which:handle.hasAttribute("data-start")?"loopStart":"loopEnd",
            index:padEditor.editor.index,program:padEditor.program};
 e.preventDefault();lcd.setPointerCapture(e.pointerId);
});
lcd.addEventListener("pointermove",e=>{
 if(dragMarker?.id!==e.pointerId)return;
 const local=new DOMPoint(e.clientX,e.clientY).matrixTransform(lcd.getScreenCTM().inverse());
 send("padMarker",{...dragMarker,position:(local.x-12)/216});
});
lcd.addEventListener("lostpointercapture",()=>{dragMarker=null;});
const releaseLatched=new Set();
window.addEventListener("message",e=>{
 if(e.origin!==origin||e.source!==lab||e.data?.type!=="state"||e.data.app!=="CircuitBuddy")return;
 const s=e.data;
 nativeWtsScan=s.nativeWtsScan??null;
 const wasEmpty=emptyKeys;
 emptyKeys=Boolean(s.emptySlot);
 if(emptyKeys&&!wasEmpty)noteSources.forEach((sources,k)=>{
   for(const source of [...sources])playKey(k,source,false);
 });
 for(const {g} of panel.keys){
   if(emptyKeys)g.setAttribute("aria-disabled","true");else g.removeAttribute("aria-disabled");
 }
 padEditor=s.buddyPlay?.editor?s.buddyPlay:null;buddyKeys=!!s.buddyPlay;
 if(!buddyKeys || (wasPlaying&&!s.playing))for(const release of releaseLatched)release();
 wasPlaying=s.playing;
 const bp=s.buddyPlay, ed=bp?.editor, name=bp?.macros?.[bp.focus]??controlNames[bp?.focus];
 const insertName=s.page==="inserts"?menus.inserts.items[s.menuIndex]?.[0]:null;
 const engineName=s.page==="engines"?menus.engines.items[s.menuIndex]?.[0]:null;
 const tape=insertName==="Tape FX"?s.tape:null;
 const k3=panel.knobs.KNOB3;
 const k4=panel.knobs.KNOB4;
 const setDisabled=(k,off)=>off?k.g.setAttribute("aria-disabled","true"):k.g.removeAttribute("aria-disabled");
 k4.g.setAttribute("aria-label",bp?.roll?"Note velocity":"Knob 4 (unavailable)");
 k4.g.setAttribute("aria-disabled",String(!bp?.roll||bp.roll.pitch===null||s.organArmed));
 if(bp?.roll){
   k4.angle=-135+270*((bp.roll.velocity??1)-1)/126;
   k4.ind.setAttribute("transform",`rotate(${k4.angle} ${k4.x} ${k4.y})`);
 }
 panel.knobs.SELECT.g.setAttribute("aria-label",bp?.roll?"Select note in chord":"Menu selection");
 if(nativeWtsScan){
   k3.g.setAttribute("aria-label","K3 Scan lock");setDisabled(k3,false);
   k3.angle=-135+270*nativeWtsScan.scan/127;
   k3.ind.setAttribute("transform",`rotate(${k3.angle} ${k3.x} ${k3.y})`);
 }else if(bp?.roll){
   k3.g.setAttribute("aria-label","Note gate");
   k3.g.setAttribute("aria-disabled",String(bp.roll.pitch===null||s.organArmed));
   k3.angle=-135+270*((bp.roll.gate??1)-1)/Math.max(1,bp.roll.length-1);
   k3.ind.setAttribute("transform",`rotate(${k3.angle} ${k3.x} ${k3.y})`);
 }else if(tape){
   k3.g.setAttribute("aria-label","Tape bypass");setDisabled(k3,false);
 }else if(ed){
   const travel=ed.frames-(ed.loopEnd-ed.loopStart);
   k3.g.setAttribute("aria-label","Move loop");
   k3.g.setAttribute("aria-disabled",String(!ed.loop||travel===0));
   k3.angle=-135+270*(travel?ed.loopStart/travel:0);
   k3.ind.setAttribute("transform",`rotate(${k3.angle} ${k3.x} ${k3.y})`);
 }else if(s.page==="trackfx"){
   k3.g.setAttribute("aria-label","K3 Low-pass");setDisabled(k3,false);
 }else if(insertName==="Juno chorus"){
   k3.g.setAttribute("aria-label","K3 Insert");setDisabled(k3,false);
 }else{
   k3.g.setAttribute("aria-label","Knob 3 (unavailable)");setDisabled(k3,true);
 }
 panel.knobs.PRESETS.g.setAttribute("aria-label",bp?"Presets":"Presets (unavailable)");
 panel.knobs.PRESETS.g.setAttribute("aria-disabled",String(!bp));
 for(const [i,key] of ["KNOB1","KNOB2"].entries()){
   const k=panel.knobs[key], motion=bp?.motion;
   const tapeKnob=tapeKnobBanks[s.tapeBank??0][i];
   let label=null, disabled=false;
   if(tape)label="Tape "+tapeKnob.label.toLowerCase();
   else if(motion)label=i?"Motion destination":"Motion point";
   else if(ed){label=i?"Loop end":"Loop start";disabled=!ed.loop;}
   else if(name)label=name+(i?" fine":" coarse");
   else if(s.page==="arp"){label=i?"Knob 2 (unavailable)":"K1 Mode";disabled=i===1;}
   else if(s.page==="envelope"){label=i?"Knob 2 (unavailable)":"K1 Slope";disabled=i===1;}
   else if(s.page==="trackfx")label=i?"K2 High-pass":"K1 Drive";
   else if(s.page==="fxrack")label=i?"K2 Mix":"K1 FX";
   else if(s.page==="inserts"){
     if(insertName==="Juno chorus")label=i?"K2 Tone":"K1 Mode";
     else{label=`Knob ${i+1} (unavailable)`;disabled=true;}
   }else if(s.page==="engines"){
     if(engineName==="WTS"){label=i?"K2 Scan":"Knob 1 (unavailable)";disabled=i===0;}
     else if(engineName==="Organ")label=i?"K2 Rotor":"K1 Stops";
     else{label=`Knob ${i+1} (unavailable)`;disabled=true;}
   }else if(s.page==="effects"||s.page==="trackTwoPicker"||s.page==="nativeEmpty"){
     label=`Knob ${i+1} (unavailable)`;disabled=true;
   }else{
     const base=i?"repeats":"velocity";
     disabled=!s.midi;
     label=disabled?base+" (unavailable)":base;
   }
   k.g.setAttribute("aria-label",label);
   setDisabled(k,disabled);
   const fraction=tape?tape[tapeKnob.key]/100:motion?Math.max(0,i?motion.selection.to:motion.selection.from)/(motion.length-1):ed?(i?ed.loopEnd:ed.loopStart)/ed.frames:name?bp.patch[bp.focus]/100:null;
   if(fraction!==null){
     k.angle=-135+270*fraction;
     k.ind.setAttribute("transform",`rotate(${k.angle} ${k.x} ${k.y})`);
   }
   if(bp?.roll){
     const moveLabel=bp.roll.pitch==null?"Move chord":"Move note";
     k.g.setAttribute("aria-label",i?moveLabel:"Select chord");
     setDisabled(k,false);
     k.angle=-135+270*Math.max(0,bp.roll.selected??0)/Math.max(1,bp.roll.length-1);
     k.ind.setAttribute("transform",`rotate(${k.angle} ${k.x} ${k.y})`);
   }
   if(typeof s.bassCutoff==="number"){
     if(i===0){
       k.g.setAttribute("aria-label","K1 Cutoff");
       setDisabled(k,false);
       k.angle=-135+270*s.bassCutoff/127;
       k.ind.setAttribute("transform",`rotate(${k.angle} ${k.x} ${k.y})`);
     }else if(typeof s.bassResonance==="number"){
       k.g.setAttribute("aria-label","K2 Resonance");
       setDisabled(k,false);
       k.angle=-135+270*s.bassResonance/127;
       k.ind.setAttribute("transform",`rotate(${k.angle} ${k.x} ${k.y})`);
     }else{
       k.g.setAttribute("aria-label","Knob 2 (unavailable)");
       setDisabled(k,true);
     }
   }
 }
 if(s.panelHeading){
   let controls;
   if(s.page==="trackfx")controls=[["Drive",s.slots[4],127],["High-pass",s.slots[5],127],["Low-pass",s.slots[6],127]];
   if(s.page==="inserts"&&menus.inserts.items[s.menuIndex]?.[0]==="Juno chorus")
     controls=[["Mode",s.chorus.mode,2],["Tone",s.chorus.tone,127],["Insert",Number(s.chorus.on),1]];
   controls?.forEach(([label,value,max],i)=>{
     const k=panel.knobs["KNOB"+(i+1)];
     k.g.setAttribute("aria-label",`K${i+1} ${label}`);
     setDisabled(k,false);
     k.angle=-135+270*value/max;
     k.ind.setAttribute("transform",`rotate(${k.angle} ${k.x} ${k.y})`);
   });
 }
 if(!bp&&!s.midi&&!menus[s.page]&&!["arp","trackfx","envelope","fxrack"].includes(s.page)){lcd.replaceChildren();displayMessage("MIDI offline");}
 else drawDisplay(lcd,s,menus[s.page]);
 panel.buttonsByLabel.PLAY.g.classList.toggle("lit",s.midi&&s.playing);
 panel.buttonsByLabel.REC.g.classList.toggle("lit",!!s.organArmed);
});
function target(g,name,press,release,isKey=false){
 g.setAttribute("role","button");g.setAttribute("tabindex",0);g.setAttribute("aria-label",name);
 let down=false,pointer=null;
 function start(){if(!down&&!(isKey&&emptyKeys)){down=true;g.classList.add("lit");press();}}
 function stop(e){pointer=null;releaseLatched.delete(stop);if(down){down=false;g.classList.remove("lit");release?.(e);}}
 g.onpointerdown=e=>{
   if(e.button!==0)return;
   if(releaseLatched.has(stop)){stop(e);return;}
   if(isKey&&buddyKeys&&e.shiftKey){releaseLatched.add(stop);start();return;}
   g.setPointerCapture(e.pointerId);pointer=e.pointerId;start();
 };
 g.onpointerup=g.onlostpointercapture=e=>{if(!releaseLatched.has(stop))stop(e);};
 g.onpointercancel=stop;
 g.onkeydown=e=>{if(["Enter"," "].includes(e.key)){e.preventDefault();start();}};
 g.onkeyup=e=>{if(["Enter"," "].includes(e.key)){e.preventDefault();stop(e);}};
 g.onblur=e=>{if(!releaseLatched.has(stop)&&!(isKey&&pointer!==null&&g.hasPointerCapture(pointer)))stop(e);};
 window.addEventListener("blur",e=>{if(!releaseLatched.has(stop))stop(e);});
}
document.addEventListener("visibilitychange",()=>{if(document.hidden)for(const release of releaseLatched)release();});
let octave=0;
const noteSources=panel.keys.map(()=>new Set());
function playKey(k,source,on){
 if(on&&emptyKeys)return;
 const sources=noteSources[k],wasOn=sources.size>0;
 if(on)sources.add(source);else sources.delete(source);
 const nowOn=sources.size>0;
 panel.keys[k].g.classList.toggle("lit",nowOn);
 if(nowOn!==wasOn)send("key",nowOn?{k,note:53+k+12*octave,on:true}:{k,on:false});
}
panel.keys.forEach(({g,name},k)=>target(g,name,()=>playKey(k,"panel",true),()=>playKey(k,"panel",false),true));

// Use the Buddy Play typing layout (A = C4) in either copy of the panel.
const noteCodes=["KeyA","KeyW","KeyS","KeyE","KeyD","KeyF","KeyT","KeyG","KeyY","KeyH","KeyU","KeyJ","KeyK"];
const heldTyping=new Set();
function stopTyping(code){
 if(heldTyping.delete(code))playKey(7+noteCodes.indexOf(code),"typing",false);
}
function releaseTyping(){for(const code of heldTyping)stopTyping(code);}
window.addEventListener("keydown",e=>{
 const index=noteCodes.indexOf(e.code);
 if(index<0||!lab||lab.closed||e.isComposing||e.ctrlKey||e.altKey||e.metaKey||
    e.target.isContentEditable||e.target.closest?.("input,textarea,select,dialog"))return;
 e.preventDefault();
 if(!e.repeat&&!heldTyping.has(e.code)){heldTyping.add(e.code);playKey(7+index,"typing",true);}
});
window.addEventListener("keyup",e=>{
 if(heldTyping.has(e.code)){e.preventDefault();stopTyping(e.code);}
});
window.addEventListener("blur",releaseTyping);
window.addEventListener("pagehide",releaseTyping);
document.addEventListener("visibilitychange",()=>{if(document.hidden)releaseTyping();});
for(const b of ["PLAY","REC","SAVE","OCT-","OCT+","EDIT","SEQ","SEL","FX","ARP","ENV","LFO","HOME"]){
 target(panel.buttonsByLabel[b].g,b,()=>{if(b.startsWith("OCT"))octave=Math.min(2,Math.max(-2,octave+(b==="OCT+"?1:-1)));else if(b==="SEL"&&nativeWtsScan?.locked)send("nativeWtsScan",{token:nativeWtsScan.token,clear:true});else send("button",{b});});
}
let gloTimer=null;
target(panel.buttonsByLabel.GLO.g,"GLO",()=>{
 gloTimer=setTimeout(()=>{gloTimer=null;send("button",{b:"GLO",held:true});},700);
},e=>{
 if(gloTimer===null)return;
 clearTimeout(gloTimer);gloTimer=null;
 if(["pointerup","keyup"].includes(e?.type))send("button",{b:"GLO"});
});
for(const [label,field] of [["KNOB1","velocity"],["KNOB2","repeats"],["KNOB3","insert"],["KNOB4","noteVelocity"],["SELECT","Menu selection"],["ALGORITHM","ALGO · Engine"],["PRESETS","Presets"]]){
 const k=panel.knobs[label];let y=null;
 function change(d){if(k.g.getAttribute("aria-disabled")==="true")return;k.angle=Math.min(135,Math.max(-135,k.angle+d*6));k.ind.setAttribute("transform",`rotate(${k.angle} ${k.x} ${k.y})`);if(label==="KNOB3"&&nativeWtsScan){send("nativeWtsScan",{token:nativeWtsScan.token,d});return;}send(label==="ALGORITHM"?"engineTurn":label==="PRESETS"?"presetTurn":label==="SELECT"?"menuTurn":"delta",{field,d:label==="SELECT"?-d:d});}
 k.g.style.cursor="ns-resize";k.g.setAttribute("tabindex",0);k.g.setAttribute("aria-label",field);
 k.g.onpointerdown=e=>{y=e.clientY;k.g.setPointerCapture(e.pointerId);};k.g.onpointermove=e=>{if(y===null)return;const d=Math.trunc((y-e.clientY)/4);if(d){change(d);y=e.clientY;}};
 k.g.onpointerup=k.g.onpointercancel=k.g.onlostpointercapture=()=>{y=null;};k.g.onkeydown=e=>{if(["ArrowUp","ArrowDown"].includes(e.key)){e.preventDefault();change(e.key==="ArrowUp"?1:-1);}};
}
if(!lab||lab.closed){
 lcd.replaceChildren();displayMessage("Panel not connected");
 document.getElementById("midiSetup").closest("p").hidden=true;
 document.getElementById("typingHelp").hidden=true;
 const help=document.getElementById("help"), link=document.createElement("a");
 link.href="./";link.textContent="Open the CircuitBuddy pattern lab";link.style.color="white";
 help.replaceChildren("To use these controls, ",link," and choose Pop out FM-1. Keep the lab tab open.");
}
send("ready");
window.addEventListener("pagehide",()=>send("silence"));
