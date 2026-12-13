import {chorusModulation} from "./chorus.js";

const registrations = [[0,8,0,0,0],[4,8,5,0,0],[6,8,6,4,1],[6,8,7,6,5]];
const stops = ["16′","8′","4′","2⅔′","2′"];
const stopColors = ["#f5bd74","#7fe6ee","#ede1b0","#f5bd74","#ede1b0"];
const whites = [48,50,52,53,55,57,59,60,62,64,65,67,69,71,72];
const blacks = [[0,49],[1,51],[3,54],[4,56],[5,58],[7,61],[8,63],[10,66],[11,68],[12,70]];
const toneNames = ["C","C♯","D","D♯","E","F","F♯","G","G♯","A","A♯","B"];
const pitchName = pitch => toneNames[pitch % 12]+(Math.floor(pitch/12)-1);

export function applyOrganNotes(voices, events) {
  for (const e of events) {
    if (e.type==="on") voices.set(e.id,e.note);
    else if (e.type==="off") voices.delete(e.id);
  }
}

export function drawbarDisplay(index) {
  return registrations[index].map((level,i)=>{
    const x=35+i*89;
    const rails=Array.from({length:9},(_,k)=>`<path d="M${x+11} ${240-k*11}h43"/>`).join("");
    return `<g><text x="${x+34}" y="129" fill="${stopColors[i]}" text-anchor="middle" font-size="15">${stops[i]}</text>
      <rect x="${x}" y="142" width="70" height="108" rx="3" fill="#171624" stroke="#39354c"/>
      <g stroke="#3e394e">${rails}</g><path d="M${x+34} 152v88" stroke="#69617b" opacity=".7"/>
      <g data-drawbar-cap style="transform:translateY(${-level*11}px)"><rect x="${x+7}" y="235" width="56" height="10" rx="2" fill="${stopColors[i]}"/>
      <path d="M${x+18} 239h34" stroke="#221b2f" opacity=".57"/></g>
      <text data-drawbar-level x="${x+34}" y="280" fill="#bfbdd0" text-anchor="middle" font-size="13">${level}/8</text></g>`;
  }).join("");
}

export function updateDrawbarDisplay(bank,index) {
  const caps=bank.querySelectorAll("[data-drawbar-cap]");
  if(!caps.length){bank.innerHTML=drawbarDisplay(index);return;}
  const labels=bank.querySelectorAll("[data-drawbar-level]");
  registrations[index].forEach((level,i)=>{
    caps[i].style.transform=`translateY(${-level*11}px)`;
    labels[i].textContent=level+"/8";
  });
}

export function keyboardDisplay(notes) {
  const pitches=[...new Set(notes)].sort((a,b)=>a-b);
  const active=new Set(pitches);
  const key=(pitch,x,width,height,color)=>`<rect data-pitch="${pitch}" x="${x}" y="339" width="${width}" height="${height}" rx="2" fill="${active.has(pitch)?"#c9e595":color}"/>`;
  const svg=whites.map((pitch,i)=>key(pitch,145+41*i,38,55,"#ede6cf")).join("")+
    blacks.map(([i,pitch])=>key(pitch,172+41*i,23,32,"#252239")).join("");
  const shown=pitches.slice(0,3).map(pitchName).join(" ");
  return {svg, label:pitches.length>3?`${shown} +${pitches.length-3}`:shown||"NO KEYS"};
}

export function chorusSweep(mode,on) {
  const seconds=mode===2?1:3;
  const {rate,depth}=chorusModulation[mode];
  const amplitude=on?depth/.001845*42:0;
  const paths=[1,-1].map(side=>Array.from({length:201},(_,i)=>{
    const phase=(i/200*rate*seconds)%1;
    const triangle=1-4*Math.abs(phase-.5);
    return (i?"L":"M")+(49+700*i/200).toFixed(2)+" "+(176+side*amplitude*triangle).toFixed(2);
  }).join(""));
  return {seconds, paths};
}
