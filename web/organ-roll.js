const svgNS="http://www.w3.org/2000/svg";
const names=["C","D♭","D","E♭","E","F","G♭","G","A♭","A","B♭","B"];
function pitchName(p){return names[p%12]+(Math.floor(p/12)-1);}
function shape(root,name,attrs,text){
  const node=document.createElementNS(svgNS,name);
  for(const [k,v] of Object.entries(attrs))node.setAttribute(k,v);
  if(text!==undefined)node.textContent=text;
  root.append(node);return node;
}
export function drawOrganNotes(svg,take,compact=false){
  const width=compact?240:Math.max(640,take.length*40);
  const pitches=take.notes.map(n=>n.pitch);
  const low=pitches.length?Math.min(...pitches):53,high=pitches.length?Math.max(...pitches):65;
  const rows=high-low+1,top=compact?12:25,margin=compact?26:48;
  const rowH=compact?90/rows:Math.min(25,Math.max(8,195/rows));
  const height=top+rows*rowH,cell=(width-margin)/take.length;
  svg.replaceChildren();svg.setAttribute("viewBox",`0 0 ${width} ${height}`);
  if(!compact)svg.style.minWidth=width+"px";
  for(let pitch=high;pitch>=low;pitch--){
    const y=top+(high-pitch)*rowH;
    shape(svg,"rect",{x:0,y,width,height:rowH,fill:[1,3,6,8,10].includes(pitch%12)?"#16222c":"#1d2b37"});
    if(rowH>=(compact?7:13)||pitch%12===0)
      shape(svg,"text",{x:margin-5,y:y+rowH*.78,"text-anchor":"end",fill:"#c7d6df","font-size":Math.min(compact?9:13,rowH+1)},pitchName(pitch));
  }
  for(let step=0;step<take.length;step++){
    const x=margin+step*cell;
    shape(svg,"line",{x1:x,x2:x,y1:top,y2:height,stroke:step%4?"#30414e":"#637784"});
    if(!compact || step%4===0)
      shape(svg,"text",{x:x+cell/2,y:top-4,"text-anchor":"middle",fill:"#cfdae3","font-size":compact?9:12},step+1);
  }
  for(const n of take.notes){
    const first=Math.min(n.gate,take.length-n.step);
    const spans=[[n.step,first]];
    if(first<n.gate)spans.push([0,n.gate-first]);
    for(const [start,gate] of spans){
      const attack=start===n.step;
      const continues=attack&&first<n.gate;
      const inset=Math.min(1,cell/4);
      const x=margin+start*cell+(attack?inset:0),y=top+(high-n.pitch)*rowH+1;
      const w=Math.max(1,gate*cell-(attack?inset:0)-(continues?0:inset)),h=Math.max(1,rowH-2);
      const note=shape(svg,"rect",{x,y,width:w,height:h,rx:attack&&!continues?(compact?1:2):0,
        fill:"#94dafe","data-pitch":n.pitch,"data-start":n.step,"data-gate":n.gate});
      shape(note,"title",{},`${pitchName(n.pitch)} · step ${n.step+1} · ${n.gate} sixteenths${attack?"":" · held across loop"}`);
      if(attack){
        shape(svg,"rect",{x,y,width:Math.min(compact?2:3,w/2),height:h,fill:"#f4fbff",
          "data-note-attack":n.step,"aria-hidden":"true","pointer-events":"none"});
      }
    }
  }
  if(!take.notes.length)shape(svg,"text",{x:(width+margin)/2,y:(height+top)/2,"text-anchor":"middle",fill:"#aec1cc","font-size":compact?11:16},"No recorded notes");
  const cursor=shape(svg,"rect",{y:top,width:cell,height:height-top,fill:"#fff","fill-opacity":.13,visibility:"hidden","pointer-events":"none"});
  return step=>{
    cursor.setAttribute("x",margin+step*cell);cursor.setAttribute("visibility",step<0?"hidden":"visible");
  };
}

export function organRollEditor(root,onMove){
  const svg=root.querySelector("svg"),lane=root.querySelector(".rotor-steps"),hint=root.querySelector("output");
  let current=null,notes=null,key="",selected=null,editable=true,paintCursor=()=>{};
  function pick(step){
    if(!editable)return;
    if(Object.hasOwn(current.rotor,step))selected=step;
    else if(selected!==null && onMove(selected,step))selected=step;
    showPoints();
  }
  function showPoints(){
    if(!editable||!Object.hasOwn(current.rotor,selected))selected=null;
    for(const b of lane.children){
      const step=Number(b.value),value=current.rotor[step],has=value!==undefined;
      b.textContent=has?String(value):"·";
      b.setAttribute("aria-label",has?`Rotor ${value} at step ${step+1}`:`Move Rotor point to step ${step+1}`);
      b.classList.toggle("point",has);b.setAttribute("aria-pressed",step===selected);
      b.disabled=!editable||(!has&&selected===null);
    }
    hint.textContent=!editable?"Finish recording to move saved Rotor points.":selected!==null?`Rotor ${current.rotor[selected]} on step ${selected+1} · choose an empty step to move it.`:
      Object.keys(current.rotor).length?"Select a Rotor point, then its new step.":"Record a Rotor move to add a point.";
  }
  return (take,step)=>{
    // Notes are replaced by OrganLoop on every edit. Rotor keys can move in place.
    const stamp=JSON.stringify(take.rotor), editabilityChanged=editable!==take.canMoveRotorPoints;
    editable=take.canMoveRotorPoints;
    if(current!==take || key!==stamp || notes!==take.notes){
      if(current!==take)selected=null;
      current=take;key=stamp;notes=take.notes;paintCursor=drawOrganNotes(svg,take);
      lane.style.minWidth=svg.style.minWidth;lane.style.setProperty("--steps",take.length);
      lane.style.paddingLeft=`max(48px, ${4800/parseFloat(svg.style.minWidth)}%)`;
      if(lane.childElementCount!==take.length){
        lane.replaceChildren();
        for(let i=0;i<take.length;i++){
          const b=document.createElement("button");b.type="button";b.value=i;
          b.onclick=()=>pick(i);lane.append(b);
        }
      }
      showPoints();
    }else if(editabilityChanged)showPoints();
    paintCursor(step);
  };
}
