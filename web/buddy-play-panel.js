import {controlNames,controlValue,macroColors} from "./buddy-play-voice.js";

import {knobGlyph,macroLight,sizeMacroLight} from "./buddy-play-shapes.js";

function landscape(){
  // Original contour illustration, drawn once at the banner's native aspect ratio.
  const paths=[];
  for(let row=0;row<27;row++){
    const z=row/26,pts=[];
    for(let x=0;x<=600;x+=3){
      const edge=Math.abs(x-312)/312;
      const ridge=(.45+.38*Math.sin(x*.038+z*2)+.13*Math.cos(x*.083-z))*edge;
      pts.push(x+","+(67+49*z-77*ridge-8*Math.sin(x*.014+z*3)*edge).toFixed(1));
    }
    paths.push('<path d="M'+pts.join(" L")+' V122H0Z" fill="#292633" stroke="#d7b3be" stroke-width=".65"/>');
  }
  return '<svg viewBox="0 0 600 120" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><rect width="600" height="120" fill="#a98d9c"/><circle cx="314" cy="10" r="38" fill="#985578"/><path d="M278 22h72m-66 11h60" stroke="#c17c91" stroke-width="4"/>'+paths.join("")+'</svg>';
}

export function buddyPlayPanel(host,{change,focus,output,noteOn,noteOff}){
  host.innerHTML='<header class="bp-banner">'+landscape()+'<div><small>BUDDY PLAY</small><h3>Pressure Bloom</h3><span>Polyphonic pad</span></div><button type="button" class="bp-expand"></button></header>'+
    '<div class="bp-face"><div class="bp-macros"></div><div class="bp-inserts"></div><div class="bp-lower"><div class="bp-slides"></div><div class="bp-keys" aria-label="Buddy Play keyboard"></div><div class="bp-pads"></div></div><div class="bp-output"></div></div>';
  const group=cls=>host.querySelector(".bp-"+cls);
  const expand=host.querySelector(".bp-expand");
  function setWide(wide){
    host.closest("section.panel").classList.toggle("bp-wide",wide);
    expand.textContent=wide?"Compact":"Expand";expand.setAttribute("aria-pressed",String(wide));
  }
  setWide(new URLSearchParams(location.search).get("panel")==="buddy-play");
  expand.onclick=()=>setWide(expand.getAttribute("aria-pressed")!=="true");
  const controls=[];
  // One stationary grid of dots. Adjacent macro colors can overlap across the panel.
  group("macros").insertAdjacentHTML("afterbegin",`<svg class="bp-field" viewBox="0 0 800 120" preserveAspectRatio="none" aria-hidden="true">
    <defs><pattern id="bp-perforations" patternUnits="userSpaceOnUse" width="6" height="6"><circle cx="3" cy="3" r="1.7" fill="white"/></pattern>
    <mask id="bp-led-mask"><rect width="800" height="120" fill="url(#bp-perforations)"/></mask></defs>
    <g mask="url(#bp-led-mask)"><rect width="800" height="120" fill="#52515b"/>
    ${macroColors.map((color,i)=>macroLight(i,color)).join("")}</g></svg>`);
  const lights=host.querySelectorAll(".bp-field [data-macro-light]");
  function slider(i,title,parent,dial=false){
    const label=document.createElement("label");label.className=dial?"bp-dial":"bp-slide";
    const color=macroColors[i]??["#c9b2e1","#8bd0dc","#eea6ad"][i-8]??"#9fdac9";
    label.style.setProperty("--accent",color);
    const face=document.createElement("span");face.className="bp-wheel";face.setAttribute("aria-hidden","true");
    if(dial)face.innerHTML=knobGlyph(i);
    const input=document.createElement("input");input.type="range";input.min=0;input.max=100;
    input.setAttribute("aria-label","Buddy Play "+title);
    const name=document.createElement("span");name.className="bp-name";name.textContent=title;
    const read=document.createElement("output");read.className="bp-read";
    label.append(face,input,name,read);parent.append(label);
    if(dial){
      let drag;
      input.onpointerdown=e=>{if(e.button!==0)return;e.preventDefault();input.focus();drag={y:e.clientY,v:+input.value};input.setPointerCapture(e.pointerId);};
      input.onpointermove=e=>{if(drag)change(i,Math.round(Math.max(0,Math.min(100,drag.v+(drag.y-e.clientY)))));};
      input.onlostpointercapture=()=>{drag=null;};
    }
    input.oninput=()=>i===17?output(+input.value):change(i,+input.value);
    input.onfocus=()=>{if(i!==17)focus(i);};
    if(i===11){
      const reset=()=>change(11,50);
      input.onpointerup=input.onpointercancel=input.onblur=reset;
      input.onkeyup=e=>{if(e.key.indexOf("Arrow")===0||["Home","End"].includes(e.key))reset();};
    }
    controls[i]={input,label,read};
  }
  controlNames.slice(0,13).forEach((n,i)=>slider(i,n,group(i<8?"macros":i<11?"inserts":"slides"),i<11));
  slider(17,"Output",group("output"));
  controlNames.slice(13).forEach((name,i)=>{
    const b=document.createElement("button");b.type="button";b.textContent=name;b.style.setProperty("--accent",["#edadae","#e5dd9b","#9edcd7","#a7bceb"][i]);
    b.setAttribute("aria-label","Buddy Play "+name);b.onclick=()=>change(i+13,b.getAttribute("aria-pressed")==="true"?0:100);
    group("pads").append(b);controls[i+13]={button:b};
  });
  let keyboardBase=48;
  const white=[0,2,4,5,7,9,11],keyboard=group("keys"),keys=new Map();
  for(let n=0;n<25;n++){
    const pos=white.indexOf(n%12),oct=Math.floor(n/12);
    const k=document.createElement("button");
    k.type="button";k.setAttribute("aria-label","Pad note "+(48+n));
    k.className=pos<0?"bp-black":"bp-white";
    const left=oct*7+(pos<0?white.indexOf(n%12-1)+.68:pos);
    k.style.left=left/15*100+"%";k.style.width=(pos<0?.62:1)/15*100+"%";
    const id="bp-key-"+n;
    k.onpointerdown=e=>{if(e.button===0){k.setPointerCapture(e.pointerId);noteOn(id,keyboardBase+n);}};
    k.onlostpointercapture=()=>noteOff(id);
    k.onkeydown=e=>{if(["Enter"," "].includes(e.key)){e.preventDefault();if(!e.repeat)noteOn(id,keyboardBase+n);}};
    k.onkeyup=e=>{if(["Enter"," "].includes(e.key))noteOff(id);};
    k.onblur=()=>noteOff(id);keyboard.append(k);keys.set(n,k);
  }
  let previous="";
  return (patch,selected,notes,volume,program)=>{
    const signature=[program.id,...patch,selected,volume,...notes].join("/");
    if(signature===previous)return;previous=signature;
    host.querySelector("h3").textContent=program.name;
    host.querySelector(".bp-banner span").textContent=program.source?program.category+" · "+program.source:"Polyphonic pad";
    controls.forEach(({input,label,button,read},i)=>{
      const v=i===17?volume:patch[i];
      if(button){button.setAttribute("aria-pressed",String(!!v));button.classList.toggle("chosen",i===selected);return;}
      if(i<8){const name=program.macros[i];label.querySelector(".bp-name").textContent=name;input.setAttribute("aria-label","Buddy Play "+name);}
      input.value=v;const valueText=i===17?v+"%":controlValue(i,v,!!program.source);
      read.textContent=valueText;
      if(i<8)sizeMacroLight(lights[i],v,50+i*100,119,100,113);
      input.setAttribute("aria-valuetext",valueText);label.title=program.macros[i]??controlNames[i]??"Output";label.title+=" · "+valueText;
      label.classList.toggle("chosen",i===selected);
      label.style.setProperty("--angle",(-128+256*v/100)+"deg");label.style.setProperty("--strength",(v/100).toFixed(2));
    });
    keyboardBase=program.category==="Kits"?36:48;
    for(const [n,k] of keys){
      k.setAttribute("aria-label","Pad note "+(keyboardBase+n));
      k.classList.toggle("sounding",notes.includes(keyboardBase+n));
    }
    host.classList.toggle("sounding",notes.length>0);
  };
}
