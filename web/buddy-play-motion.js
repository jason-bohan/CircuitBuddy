import {macroColors,controlNames} from "./buddy-play-voice.js";
import {motionKnobs} from "./pressure-bloom.js";

export const motionNames=[...Object.keys(motionKnobs),"slides"];
export const laneLabel=name=>name==="slides"?"Loop slide":controlNames[motionKnobs[name]];
const clamp=(n,hi)=>Math.max(0,Math.min(hi,n));

export function motionPoint(lanes,name){
  const points=Object.keys(lanes[name]??{}).map(Number);
  const from=points.reduce((best,n)=>best<0||lanes[name][n]>lanes[name][best]?n:best,-1);
  return {name,from,to:from};
}

export function editMotion(selection,lanes,length,control,d){
  const {name,from,to}=selection;
  if(control==="lane")return motionPoint(lanes,motionNames[clamp(motionNames.indexOf(name)+d,motionNames.length-1)]);
  if(from<0)return selection;
  if(control==="to")return {...selection,to:clamp(to+d,length-1)};
  const points=Object.keys(lanes[name]??{}).map(Number);
  if(!points.length)return selection;
  const point=d>0?(points.find(n=>n>from)??points.at(-1)):(points.filter(n=>n<from).at(-1)??points[0]);
  return {...selection,from:point,to:point};
}

// Keep the other recorded value when the chosen step is occupied.
export function placePoint(lanes,{name,from,to}){
  const lane=lanes[name];
  if(!lane||!Object.hasOwn(lane,from)||from===to||to<0)return false;
  if(name==="slides" && from===0 && !Object.hasOwn(lane,to))return false;
  const value=lane[from];
  if(Object.hasOwn(lane,to))lane[from]=lane[to];else delete lane[from];
  lane[to]=value;return true;
}

export function drawMotion(svg,m){
  const {length,lanes,selection:{name,from,to},chords,head}=m;
  let root=svg.querySelector('[data-pad-motion]');
  const signature=JSON.stringify([length,lanes,name,from,to,chords,m.armed,m.takeLabel,m.travel,m.rate]);
  const x=n=>13+(n+.5)*214/length;
  if(!root||root.dataset.signature!==signature){
    const grid=Array.from({length},(_,i)=>i%4===0?`<path d="M${x(i)} 44V169" stroke="#35414b"/>`:"").join("");
    const keys=lanes.slides||name==="slides"?motionNames:motionNames.slice(0,3);
    const height=132/keys.length;
    const rows=keys.map((key,i)=>{
      const slide=key==="slides",c=slide?"#8cbdf5":macroColors[motionKnobs[key]],lane=lanes[key]??{},points=Object.keys(lane).map(Number);
      const top=36+i*height,y=v=>top+height-4-Math.min(1,v/(slide?Math.max(1,m.travel):100))*(height-16);
      let line="";
      if(points.length){
        line="M13 "+y(lane[0]??lane[points.at(-1)]);
        for(const n of points)line+=" H"+x(n)+" V"+y(lane[n]);
        line+=" H227";
      }
      const dots=points.map(n=>`<circle cx="${x(n)}" cy="${y(lane[n])}" r="${key===name&&n===from?3.4:1.65}" fill="${c}" stroke="${key===name&&n===from?'white':c}"/>`).join("");
      return `<g data-motion-lane="${key}"><text x="13" y="${top+10}" font-size="10" fill="${c}" font-weight="650">${laneLabel(key)}${slide?" · "+m.takeLabel:""}</text><path d="${line}" fill="none" stroke="${c}" stroke-width="1.6"/>${dots}</g>`;
    }).join("");
    const value=lanes[name]?.[from],action=Object.hasOwn(lanes[name]??{},to)?"swap":"move";
    svg.setAttribute("viewBox","0 0 240 240");
    svg.innerHTML=`<g data-pad-motion="" font-family="system-ui,sans-serif" fill="#ebf1f5"><rect width="240" height="240" fill="#111820"/><rect width="240" height="25" fill="#253b3e"/><text x="12" y="17" font-size="12" font-weight="700">BUDDY PLAY · MOTION</text><text x="228" y="17" text-anchor="end" font-size="10">${length} STEPS</text>
      <rect x="8" y="29" width="224" height="142" rx="4" fill="#19252d"/>${grid}
      ${chords.map(n=>`<path d="M${x(n)-2.5} 30h5l-2.5 4z" fill="#d3dce1"/>`).join("")}${rows}
      <line data-head="" y1="32" y2="168" stroke="white" opacity=".65"/>
      ${from!==to?`<line x1="${x(to)}" x2="${x(to)}" y1="33" y2="168" stroke="#e9ce9d" stroke-dasharray="2 2"/>`:""}
      <text data-position="" x="12" y="188" font-size="15" font-weight="650">${value===undefined?(from<0?"No recorded points":`Step ${from+1} · empty`):`${from+1} → ${to+1} · ${name==="slides"?(value/m.rate).toFixed(2)+" s":value+"%"}`}</text>
      <text x="12" y="205" font-size="11">${m.armed?"Disarm Record to move":value===undefined?"Turn a value knob to add a point":name==="slides"&&from===0&&from!==to&&action==="move"?"Step 1 sets the starting position":from!==to?"SEL to "+action+" · or Rhythm Gate":"SELECT lane · K1 point"}</text>
      <text x="12" y="228" font-size="11" fill="#b0c5cf">K2 destination · LFO back</text></g>`;
    root=svg.firstElementChild;root.dataset.signature=signature;
  }
  const line=root.querySelector('[data-head]');line.setAttribute('visibility',head<0?'hidden':'visible');
  line.setAttribute('x1',x(head));line.setAttribute('x2',x(head));
}
