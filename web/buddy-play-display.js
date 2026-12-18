import {drawMotion} from "./buddy-play-motion.js";
import {controlNames,controlValue,defaultPatch,macroColors} from "./buddy-play-voice.js";
import {macroLight,sizeMacroLight} from "./buddy-play-shapes.js";
// The perforations stay fixed while the colored surfaces behind them respond to pitch.
const screens=new WeakMap();
let nextId=0;
const noteNames=["C","C♯","D","E♭","E","F","F♯","G","A♭","A","B♭","B"];
const noteName=p=>noteNames[p%12]+(Math.floor(p/12)-1);

function ledField(editor=false){
  const id="buddy-field-"+nextId++;
  return `<defs>
      <pattern id="${id}-dots" width="3.8" height="3.8" patternUnits="userSpaceOnUse">
        <circle cx="1.9" cy="1.9" r="1.18" fill="white"/>
      </pattern>
      <mask id="${id}-mask" maskUnits="userSpaceOnUse" x="12" y="70" width="216" height="104">
        <rect x="12" y="70" width="216" height="104" fill="url(#${id}-dots)"/>
      </mask>
      <linearGradient id="${id}-rear" x2="1" y2=".3" gradientUnits="objectBoundingBox">
        <stop stop-color="#bf87f8"/><stop offset=".45" stop-color="#689ce9"/><stop offset="1" stop-color="#d0a5ff"/>
      </linearGradient>
      <linearGradient id="${id}-front" x2="1" y2=".45">
        <stop stop-color="#4295ac"/><stop offset=".49" stop-color="#8affd9"/><stop offset="1" stop-color="#6993db"/>
      </linearGradient>
      ${editor?`<radialGradient id="${id}-mint"><stop stop-color="#86ffe2"/><stop offset="1" stop-color="#86ffe2" stop-opacity="0"/></radialGradient>
      <radialGradient id="${id}-lilac"><stop stop-color="#e8baff"/><stop offset="1" stop-color="#e8baff" stop-opacity="0"/></radialGradient>`:""}
    </defs>
    <style>
      @keyframes buddy-led-drift { from { transform:translate(-6px,3px);opacity:.72 } to { transform:translate(6px,-5px);opacity:1 } }
      @media (prefers-reduced-motion:no-preference) {
        [data-led-field] [data-layer] {transition:transform 180ms ease-out}
        [data-led-wave] {animation:buddy-led-drift 3.4s ease-in-out infinite alternate;animation-play-state:paused}
        [data-layer]:nth-of-type(2) [data-led-wave] {animation-duration:4.2s;animation-delay:-1.8s}
        [data-layer]:nth-of-type(3) [data-led-wave] {animation-duration:2.8s;animation-delay:-.8s}
        [data-led-field][data-sounding] [data-led-wave] {animation-play-state:running}
      }
    </style>
    <g transform="${editor?'translate(0 76) scale(1 .8173) translate(0 -70)':''}" opacity="${editor ? .83 : 1}">
    <g data-led-field="" aria-hidden="true" mask="url(#${id}-mask)">
      <rect x="12" y="67" width="216" height="110" fill="#324050"/>
      <g data-layer=""><path data-led-wave="" fill="url(#${id}-rear)" d="M-20 151Q23 129 37 133T65 118Q86 92 103 111T133 116Q153 114 177 93T211 103Q223 110 235 101H260V212H-20Z"/></g>
      <g data-layer=""><path data-led-wave="" fill="#cc89b7" d="M-20 162Q23 157 38 143T70 142Q92 153 113 129T151 125Q171 141 193 124T235 124H260V212H-20Z"/></g>
      <g data-layer=""><path data-led-wave="" fill="url(#${id}-front)" d="M-20 159Q27 149 46 154T83 147Q103 131 119 142T147 149Q162 141 180 143T213 147Q224 148 235 139H260V212H-20Z"/></g>
      ${!editor?macroColors.map((c,i)=>macroLight(i,c)).join(""):""}
      ${editor?`<g data-led-knobs=""><ellipse data-glow="loopStart" cy="117" rx="33" ry="85" fill="url(#${id}-mint)" opacity=".32"/>
    <ellipse data-glow="loopEnd" cy="117" rx="33" ry="85" fill="url(#${id}-lilac)" opacity=".32"/></g>`:""}
    </g></g>`;
}
function updateLED(root,notes){
  const field=root.querySelector("[data-led-field]"),key=notes.join("/");
  if(field.dataset.ledPitches===key)return;
  field.dataset.ledPitches=key;
  field.toggleAttribute("data-sounding",notes.length>0);
  field.querySelectorAll("[data-layer]").forEach((layer,i)=>{
    const energy=notes.reduce((sum,p)=>sum+1/(1+Math.abs(p-(48+12*i))/8),0);
    layer.style.transform="translateY("+(-Math.min(24,energy*10)).toFixed(1)+"px)";
  });
}
function knobLight(root,which,x){
  const light=root.querySelector('[data-glow="'+which+'"]');
  const previous=light.getAttribute("cx");
  if(previous===String(x))return;
  light.setAttribute("cx",x);
  if(previous!==null&&!matchMedia("(prefers-reduced-motion: reduce)").matches){
    for(const animation of light.getAnimations())animation.cancel();
    light.animate([{opacity:.98},{opacity:.32}],{duration:750,easing:"ease-out"});
  }
}

function build(svg){
  svg.setAttribute("viewBox","0 0 240 240");
  svg.innerHTML=`<g data-buddy-play="" font-family="system-ui,sans-serif">
    <rect width="240" height="240" fill="#10141d"/>
    <rect width="240" height="24" fill="#233539"/>
    <g fill="#a9ebd6" font-size="10" font-weight="700" letter-spacing="1.3">
      <text x="12" y="16">BUDDY PLAY</text><text x="228" y="16" text-anchor="end" data-status=""/>
    </g>
    <text x="12" y="52" fill="#eff7f5" font-weight="650" font-size="23" data-program="">Pressure Bloom</text>
    <rect x="11" y="67" width="218" height="110" rx="4" fill="#090e17" stroke="#34404e"/>
    ${ledField()}
    ${macroColors.map((c,i)=>`<g transform="translate(${25+i*27} 155)"><circle r="10" fill="#302e35" stroke="${c}" stroke-width="1.5"/><path data-needle="" d="M0 -8v4" stroke="#f7f3fc" stroke-width="1.6"/></g>`).join("")}
    <text x="12" y="195" fill="#e2e6ef" font-weight="650" font-size="15" data-control=""/>
    <text x="228" y="195" text-anchor="end" fill="#b9e9df" font-size="13" data-value=""/>
    <text x="12" y="215" fill="#b4c3cf" font-size="11" data-pitches=""/>
    <text x="228" y="215" text-anchor="end" fill="#a9ebd6" font-size="11" font-weight="650" data-rr=""/>
    <g data-steps=""/></g>`;
  const root=svg.firstElementChild,steps=root.querySelector("[data-steps]");
  for(let i=0;i<16;i++){
    const mark=document.createElementNS(svg.namespaceURI,"rect");
    for(const [k,v] of Object.entries({x:12+i*13.6,y:228,width:10.8,height:3,rx:1}))mark.setAttribute(k,v);
    steps.append(mark);
  }
  const screen={root,marks:[...steps.children],label:root.querySelector("[data-pitches]"),rr:root.querySelector("[data-rr]"),status:root.querySelector("[data-status]")};
  screens.set(svg,screen);return screen;
}

const cursors=new WeakMap();
function stopCursor(svg){
  const active=cursors.get(svg);
  if(active?.raf!=null&&typeof cancelAnimationFrame==="function")cancelAnimationFrame(active.raf);
  cursors.delete(svg);
}
export function playbackFrame(e,elapsed){
  if(!e||!Number.isFinite(elapsed)||elapsed<0||!e.frames||!e.samplerate)return null;
  const frame=elapsed*e.samplerate*(e.playback?.rate??1);
  if(e.loop&&e.loopEnd>e.loopStart){
    if(frame<e.loopEnd)return frame;
    return e.loopStart+((frame-e.loopStart)%(e.loopEnd-e.loopStart));
  }
  return frame<=e.frames?frame:null;
}

function drawLoopEditor(svg,e,notes,program){
  let root=svg.querySelector("[data-pad-editor]");
  if(!root){
    svg.setAttribute("viewBox","0 0 240 240");
    svg.innerHTML=`<g data-pad-editor="" font-family="system-ui,sans-serif">
      <rect width="240" height="240" fill="#10141d"/><rect width="240" height="22" fill="#233539"/>
      <g font-size="10" fill="#aeefd9" font-weight="700" letter-spacing="1"><text x="12" y="15">BUDDY PLAY</text><text x="228" y="15" text-anchor="end">EDIT</text></g>
      <text x="12" y="47" fill="#f3f8f8" font-size="20" font-weight="650" data-program="">Pressure Bloom</text>
      <text x="12" y="64" fill="#bad1d6" font-size="10" data-zone=""/>
      <rect x="11" y="75" width="218" height="87" rx="3" stroke="#374c59" fill="#080e15"/>
      <rect data-span="" y="76" height="85" fill="#20383f"/>
      ${ledField(true)}
      <path d="M12 118.5h216" stroke="#41515c"/><path data-wave="" fill="#cfe5ed" fill-opacity=".46" stroke="#d6eff3" stroke-width="1.25" stroke-linejoin="round"/>
      <g data-start="" fill="#80efd1" style="pointer-events:all;cursor:ew-resize;touch-action:none"><rect x="-4" y="76" width="8" height="85" fill="transparent"/><path d="M0 76v85" stroke="#80efd1"/><path d="M0 76h7l-7 8z"/></g>
      <g data-end="" fill="#dcafff" style="pointer-events:all;cursor:ew-resize;touch-action:none"><rect x="-4" y="76" width="8" height="85" fill="transparent"/><path d="M0 76v85" stroke="#dcafff"/><path d="M0 161h-7l7-8z"/></g>
      <line data-cursor="" y1="76" y2="161" stroke="#f5fbff" stroke-width="1.5" visibility="hidden"/>
      <g data-values="" font-size="10" font-weight="650">
        <text x="13" y="184" fill="#80efd1">K1 · START</text><text x="127" y="184" fill="#dcafff">K2 · END</text>
        <g transform="translate(21 200)" stroke="#80efd1"><circle r="8" fill="#182a31"/><path data-ring-start="" d="M0 -3v-4" stroke-width="2"/></g>
        <g transform="translate(135 200)" stroke="#dcafff"><circle r="8" fill="#292334"/><path data-ring-end="" d="M0 -3v-4" stroke-width="2"/></g>
        <text x="37" y="205" font-size="16" fill="#e8f7f3" data-start-time=""/><text x="151" y="205" font-size="16" fill="#f3e8fc" data-end-time=""/>
      </g>
      <text x="12" y="228" font-size="10" fill="#b0c3ce" data-hint=""/></g>`;
    root=svg.firstElementChild;
  }
  root.querySelector("[data-program]").textContent=program;
  const x=frame=>12+216*frame/e.frames;
  root.querySelector("[data-zone]").textContent=(e.midi!=null?e.midi+" · ":"")+"MIDI "+e.noteStart+"–"+e.noteEnd+"   ·   Root "+e.root+"   ·   RR "+(e.rr+1);
  const wave=root.querySelector("[data-wave]");
  if(!e.peaks){wave.removeAttribute("d");delete wave.dataset.take;}
  if(e.peaks&&(wave.dataset.take!==String(e.index)||wave.dataset.program!==program)){
    const edge=(i,amplitude)=>(12+216*i/(e.peaks.length-1)).toFixed(1)+" "+(118.5-amplitude*48).toFixed(1);
    const top=e.peaks.map((p,i)=>edge(i,p[1])),bottom=e.peaks.map((p,i)=>edge(i,p[0])).reverse();
    wave.setAttribute("d","M"+top.concat(bottom).join("L")+"Z");wave.dataset.take=e.index;wave.dataset.program=program;
  }
  const a=x(e.loopStart),b=x(e.loopEnd);
  updateLED(root,notes);
  root.querySelector("[data-led-knobs]").style.display=e.loop?"":"none";
  if(e.loop){knobLight(root,"loopStart",a);knobLight(root,"loopEnd",b);}
  const span=root.querySelector("[data-span]");
  span.setAttribute("x",a);span.setAttribute("width",b-a);
  root.querySelector("[data-start]").setAttribute("transform","translate("+a+" 0)");
  root.querySelector("[data-end]").setAttribute("transform","translate("+b+" 0)");
  for(const name of ["span","start","end","values"])root.querySelector("[data-"+name+"]").style.display=e.loop?"":"none";
  for(const [name,value] of [["start",e.loopStart],["end",e.loopEnd]]){
    root.querySelector("[data-"+name+"-time]").textContent=(value/e.samplerate).toFixed(2)+" s";
    root.querySelector("[data-ring-"+name+"]").setAttribute("transform","rotate("+(-135+270*value/e.frames)+")");
  }
  root.querySelector("[data-hint]").textContent=!e.peaks?"Loading waveform…":e.loop?"CR 2 In · 3 Out · 4 / FM-1 K3 Move":"One-shot · Loop off";
  const cursor=root.querySelector("[data-cursor]");
  const paintCursor=frame=>{
    if(frame===null||!Number.isFinite(frame)){cursor.setAttribute("visibility","hidden");return false;}
    const cx=x(frame).toFixed(2);
    cursor.setAttribute("x1",cx);cursor.setAttribute("x2",cx);
    cursor.setAttribute("visibility","visible");
    return true;
  };
  stopCursor(svg);
  if(e.cursorFrame!=null){
    paintCursor(e.cursorFrame);
  }else if(e.playback){
    const base=e.playback.elapsed??(e.playback.now-e.playback.startedAt);
    const started=typeof performance==="object"?performance.now():0;
    const step=()=>{
      const active=cursors.get(svg);
      if(!active||svg.firstElementChild!==root){stopCursor(svg);return;}
      const now=typeof performance==="object"?performance.now():started;
      const frame=playbackFrame(active.e,active.base+(now-active.started)/1000);
      if(!paintCursor(frame)){stopCursor(svg);return;}
      if(typeof requestAnimationFrame==="function")active.raf=requestAnimationFrame(step);
    };
    const frame=playbackFrame(e,base);
    paintCursor(frame);
    if(typeof requestAnimationFrame==="function"&&(frame!==null||base<0)){
      const entry={e,base,started,raf:null};
      cursors.set(svg,entry);
      entry.raf=requestAnimationFrame(step);
    }
  }else{
    paintCursor(null);
  }
}

export function drawBuddyPlay(svg,state){
  drawPage(svg,state);
  const caption=state.presetNotice||(state.motion?"MOTION · "+state.program:"");
  let banner=svg.querySelector("[data-preset-banner]");
  if(!caption){banner?.remove();return;}
  if(!banner){
    banner=document.createElementNS(svg.namespaceURI,"g");
    banner.setAttribute("data-preset-banner","");
    banner.innerHTML='<rect x="4" y="2" width="230" height="21" rx="2" fill="#253b3e"/><text x="12" y="17" font-family="system-ui,sans-serif" font-size="12" font-weight="650" fill="#ebf1f5"></text>';
    svg.appendChild(banner);
  }
  banner.firstElementChild.setAttribute("width",state.presetNotice?230:164);
  banner.lastElementChild.textContent=caption;
}

function drawPage(svg,{notes,step,status,rr=null,editor,motion,program="Pressure Bloom",factory=false,macros=controlNames,patch=defaultPatch,focus=0}){
  if(motion){stopCursor(svg);drawMotion(svg,motion);return;}
  if(editor){drawLoopEditor(svg,editor,notes,program);return;}
  stopCursor(svg);
  let screen=screens.get(svg);
  if(!screen||screen.root.parentNode!==svg)screen=build(svg);
  screen.root.querySelector("[data-program]").textContent=program;
  screen.status.textContent=status;
  screen.label.textContent=notes.length?notes.slice(0,6).map(noteName).join("   ")+(notes.length>6?"  +"+(notes.length-6):""):"—";
  screen.rr.textContent=rr!=null?"RR "+(rr+1):"";
  updateLED(screen.root,notes);
  screen.root.querySelector("[data-control]").textContent=macros[focus]??controlNames[focus];
  screen.root.querySelector("[data-value]").textContent=controlValue(focus,patch[focus],factory);
  screen.root.querySelectorAll("[data-macro-light]").forEach((light,i)=>{
    sizeMacroLight(light,patch[i],25+i*27,153,27,78);
  });
  screen.root.querySelectorAll("[data-needle]").forEach((needle,i)=>needle.setAttribute("transform","rotate("+(-128+2.56*patch[i])+")"));
  screen.marks.forEach((mark,i)=>mark.setAttribute("fill",i===step?"#a4f3d9":i%4===0?"#718493":"#3a4757"));
}
