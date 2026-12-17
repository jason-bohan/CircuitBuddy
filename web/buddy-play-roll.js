import {drawOrganNotes} from "./organ-roll.js";
import {moveChord,setGate} from "./rings-edits.js";

const pitchName=p=>["C","D♭","D","E♭","E","F","G♭","G","A♭","A","B♭","B"][p%12]+(Math.floor(p/12)-1);

const plots=new WeakMap();
function plot(svg, roll, compact){
  const key=JSON.stringify([roll.length,roll.notes,roll.selected,roll.pitch]);
  let cached=plots.get(svg);
  if(!cached || cached.key!==key){
    const cursor=drawOrganNotes(svg,roll,compact);
    if(!compact)svg.style.minWidth=(roll.length*18)+"px";
    for(const rect of svg.querySelectorAll("[data-start]")){
      if(+rect.dataset.start===roll.selected && (roll.pitch===null || +rect.dataset.pitch===roll.pitch))
        rect.setAttribute("fill","#afa0ff");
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
  svg.querySelector("[data-selected]").textContent=roll.selected===null?"No chord":roll.pitch===null?"Chord · step "+(roll.selected+1):pitchName(roll.pitch)+" · step "+(roll.selected+1)+" · "+roll.gate+"/16 · vel "+roll.velocity;
  svg.querySelector("[data-selected]").nextElementSibling.textContent=roll.pitch===null?"K1 Chord   K2 Move   SELECT Note":"K2 Move note   K3 Gate   K4 Velocity";
  plot(svg.querySelector("[data-buddy-roll]"),roll,true);
}

export function buddyPlayRoll(root, changed, warmNote){
  const select=root.querySelector("select"),svg=root.querySelector("svg"),output=root.querySelector("output");
  const pitchSelect=root.querySelector('[aria-label="Note in chord"]');
  const destination=root.querySelector('[aria-label="Set note pitch"]');
  const velocity=root.querySelector('[aria-label="Note velocity"]');
  const copyStep=root.querySelector("[data-copy-step]");
  const copyButton=root.querySelector("[data-copy-note]");
  const buttons=[...root.querySelectorAll("button[data-delta]")],gates=[...root.querySelectorAll("button[data-gate]")];
  let selected=null, pitch=null, starts=[], pitches=[], take, armed, message="";
  let sampleMap, pitchOptions=[], occupiedKey="", pending=null;
  function pick(step,note=null){selected=step;pitch=note;message="";changed(false);}
  function move(delta){
    if(armed || pending || selected===null || !delta)return;
    const to=Math.min(take.length-1,Math.max(0,selected+delta));
    if(to===selected)return;
    try{
      take.notes=moveChord(take.notes,selected,to,take.length,pitch);
      selected=to;message="";changed(true);
    }catch(error){message=error.message;changed(false);}
  }
  select.onchange=()=>pick(Number(select.value));
  pitchSelect.onchange=()=>pick(selected,pitchSelect.value===""?null:Number(pitchSelect.value));
  svg.onclick=e=>{const rect=e.target.closest("[data-start]");if(rect)pick(+rect.dataset.start,+rect.dataset.pitch);};
  for(const button of buttons)button.onclick=()=>move(+button.dataset.delta);
  function updateCopyButton(){
    copyButton.disabled=copyStep.disabled || !copyStep.value || !copyStep.validity.valid;
  }
  copyStep.oninput=updateCopyButton;
  copyButton.onclick=()=>{
    if(armed || pending || copyButton.disabled)return;
    const source=take.notes.find(n=>n.step===selected && n.pitch===pitch);
    if(!source)return;
    const to=copyStep.valueAsNumber-1;
    if(take.notes.some(n=>n.step===to && n.pitch===pitch)){
      message=pitchName(pitch)+" already starts on step "+(to+1)+".";
      changed(false);
      return;
    }
    take.notes=[...take.notes,{...source,step:to}];
    selected=to;
    copyStep.value="";
    message="";
    changed(true);
  };
  function changeGate(delta){
    if(armed||pending||pitch===null)return;
    const note=take.notes.find(n=>n.step===selected&&n.pitch===pitch);
    if(!note)return;
    const next=Math.max(1,Math.min(take.length,note.gate+delta));
    if(next!==note.gate){take.notes=setGate(take.notes,selected,pitch,next,take.length);message="";changed(true);}
  }
  for(const b of gates)b.onclick=()=>changeGate(+b.dataset.gate);
  function setVelocity(value){
    if(armed||pending||pitch===null||!Number.isInteger(value))return;
    const note=take.notes.find(n=>n.step===selected&&n.pitch===pitch);
    const next=Math.max(1,Math.min(127,value));
    if(!note||next===note.velocity)return;
    take.notes=take.notes.map(n=>n===note?{...n,velocity:next}:n);
    warmNote(pitch,next)?.catch(error=>{message="Could not load velocity layer · "+error.message;changed(false);});
    message="";changed(true);
  }
  velocity.oninput=()=>setVelocity(velocity.valueAsNumber);
  destination.onchange=()=>{
    if(armed||pending||pitch===null||!destination.value)return;
    const next=Number(destination.value), loop=take;
    const source=loop.notes.find(n=>n.step===selected&&n.pitch===pitch);
    if(!source||!pitchOptions.includes(next)||loop.notes.some(n=>n.step===selected&&n.pitch===next))return;
    const apply=()=>{
      if(loop!==take||!loop.notes.includes(source)||loop.notes.some(n=>n.step===source.step&&n.pitch===next))
        throw Error("The source note or destination changed. Select the note again.");
      loop.notes=loop.notes.map(n=>n===source?{...n,pitch:next}:n);
      if(selected===source.step&&pitch===source.pitch)pitch=next;
      message="";changed(true);
    };
    const ready=warmNote(next,source.velocity);
    if(!ready){apply();return;}
    message="Loading "+pitchName(next)+"…";
    const request=ready.then(()=>{if(pending===request)apply();}).catch(error=>{
      if(pending===request){message=error.message;throw error;}
    }).finally(()=>{
      if(pending===request){pending=null;changed(false);}
    });
    pending=request;
    request.catch(()=>{}); // Save also awaits this promise when an edit is in flight.
    changed(false);
  };
  return {
    get pendingPitch(){return pending;},
    move,changeGate,
    turnVelocity(delta){if(!velocity.disabled)setVelocity(velocity.valueAsNumber+delta);},
    turnPitch(delta){
      const choices=[null,...pitches];
      pick(selected,choices[Math.max(0,Math.min(choices.length-1,choices.indexOf(pitch)+delta))]);
    },
    turn(delta){if(starts.length)pick(starts[Math.max(0,Math.min(starts.length-1,starts.indexOf(selected)+delta))]);},
    reset(){selected=pitch=pending=null;copyStep.value="";message="";},
    show(loop,program,head,recording,takes){
      take=loop;armed=recording;
      root.querySelector("h2").textContent=program+" piano roll";
      const next=[...new Set(loop.notes.map(n=>n.step))].sort((a,b)=>a-b);
      if(String(starts)!==String(next)){
        select.replaceChildren(...next.map(s=>new Option("Step "+(s+1),s)));
        starts=next;
      }
      if(!starts.includes(selected)){selected=starts[0]??null;pitch=null;}
      const chord=loop.notes.filter(n=>n.step===selected);
      const keys=chord.map(n=>n.pitch).sort((a,b)=>a-b);
      if(String(keys)!==String(pitches)||!pitchSelect.options.length){
        pitchSelect.replaceChildren(new Option("Whole chord",""),...keys.map(p=>new Option(pitchName(p),p)));
        pitches=keys;
      }
      const note=chord.find(n=>n.pitch===pitch);
      if(!note)pitch=null;
      if(takes!==sampleMap){
        sampleMap=takes;
        occupiedKey="";
        pitchOptions=Array.from({length:128},(_,i)=>i).filter(p=>takes.some(t=>p>=t.noteStart&&p<=t.noteEnd));
        destination.replaceChildren(new Option("—",""),...pitchOptions.map(p=>new Option(pitchName(p),p)));
        destination.options[0].disabled=true;
      }
      const occupancy=keys.join(",")+"/"+pitch;
      if(occupiedKey!==occupancy){
        occupiedKey=occupancy;
        for(const option of destination.options){
          if(option.value!=="")option.disabled=+option.value!==pitch&&keys.includes(+option.value);
        }
      }
      destination.value=pitch??"";
      destination.disabled=armed||!!pending||!note;
      copyStep.max=loop.length;
      copyStep.disabled=destination.disabled;
      updateCopyButton();
      pitchSelect.value=pitch??"";
      select.value=selected??"";
      for(const b of buttons)b.disabled=armed||!!pending||selected===null||selected+(+b.dataset.delta)<0||selected+(+b.dataset.delta)>=loop.length;
      for(const b of gates)b.disabled=armed||!!pending||!note||note.gate+(+b.dataset.gate)<1||note.gate+(+b.dataset.gate)>loop.length;
      velocity.disabled=armed||!!pending||!note;
      velocity.value=note?.velocity??1;
      output.textContent=armed?"Finish recording to edit.":message||(note?pitchName(pitch)+" · gate "+note.gate+"/16 · velocity "+note.velocity:"");
      const roll={program,length:loop.length,notes:loop.notes,selected,pitch,gate:note?.gate,velocity:note?.velocity,head};
      plot(svg,roll,false);
      return roll;
    }
  };
}
