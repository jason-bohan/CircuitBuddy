import {drawOrganNotes} from "./organ-roll.js";
import {moveChord} from "./rings-edits.js";

const plots=new WeakMap();
function plot(svg, roll, compact){
  const key=JSON.stringify([roll.length,roll.notes,roll.selected]);
  let cached=plots.get(svg);
  if(!cached || cached.key!==key){
    const cursor=drawOrganNotes(svg,roll,compact);
    if(!compact)svg.style.minWidth=(roll.length*18)+"px";
    for(const rect of svg.querySelectorAll("[data-start]")){
      if(+rect.dataset.start===roll.selected)rect.setAttribute("fill","#afa0ff");
    }
    cached={key,cursor};plots.set(svg,cached);
  }
  cached.cursor(roll.head);
}

export function drawBuddyRollScreen(svg,roll){
  if(!svg.querySelector("[data-buddy-roll]")){
    svg.setAttribute("viewBox","0 0 240 240");
    svg.innerHTML='<rect width="240" height="240" fill="#101821"/><path d="M0 0H240V26H0" fill="#353250"/><g fill="#eeeafa" font-family="system-ui,sans-serif"><text x="10" y="18" font-size="12">BUDDY PLAY · PIANO ROLL</text><text x="10" y="53" font-size="23" data-program=""></text><text x="10" y="211" font-size="15" data-selected=""></text><text x="10" y="232" font-size="12">K1  Chord     K2  Move</text></g><svg data-buddy-roll="" x="5" y="64" width="230" height="130"></svg>';
  }
  svg.querySelector("[data-program]").textContent=roll.program;
  svg.querySelector("[data-selected]").textContent=roll.selected===null?"No chord":"Chord · step "+(roll.selected+1);
  plot(svg.querySelector("[data-buddy-roll]"),roll,true);
}

export function buddyPlayRoll(root, changed){
  const select=root.querySelector("select"),svg=root.querySelector("svg"),output=root.querySelector("output");
  const buttons=[...root.querySelectorAll("button")];
  let selected=null, starts=[], take, armed, message="";
  function pick(step){selected=step;message="";changed(false);}
  function move(delta){
    if(armed || selected===null || !delta)return;
    const to=Math.min(take.length-1,Math.max(0,selected+delta));
    if(to===selected)return;
    try{
      take.notes=moveChord(take.notes,selected,to,take.length);
      selected=to;message="";changed(true);
    }catch(error){message=error.message;changed(false);}
  }
  select.onchange=()=>pick(Number(select.value));
  svg.onclick=e=>{const rect=e.target.closest("[data-start]");if(rect)pick(+rect.dataset.start);};
  for(const button of buttons)button.onclick=()=>move(+button.dataset.delta);
  return {
    move,
    turn(delta){if(starts.length)pick(starts[Math.max(0,Math.min(starts.length-1,starts.indexOf(selected)+delta))]);},
    reset(){selected=null;message="";},
    show(loop,program,head,recording){
      take=loop;armed=recording;
      root.querySelector("h2").textContent=program+" piano roll";
      const next=[...new Set(loop.notes.map(n=>n.step))].sort((a,b)=>a-b);
      if(String(starts)!==String(next)){
        select.replaceChildren(...next.map(s=>new Option("Step "+(s+1),s)));
        starts=next;
      }
      if(!starts.includes(selected))selected=starts[0]??null;
      select.value=selected??"";
      for(const b of buttons)b.disabled=armed||selected===null||selected+(+b.dataset.delta)<0||selected+(+b.dataset.delta)>=loop.length;
      output.textContent=armed?"Finish recording to move a chord.":message;
      const roll={program,length:loop.length,notes:loop.notes,selected,head};
      plot(svg,roll,false);
      return roll;
    }
  };
}
