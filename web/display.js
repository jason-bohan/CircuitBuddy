import {arpIndex,arpModes} from "./fm1-arp.js";
import {tapeKnobBanks} from "./wts-tape.js";
import {shapes} from "./vendor/loom-shapes.js";
import {defaultOrgan, registrations} from "./organ.js";
import {drawOrganNotes} from "./organ-roll.js";
import {framePosition} from "./jacquard.js";
import {drawBuddyPlay} from "./buddy-play-display.js";
import {drawBuddyRollScreen} from "./buddy-play-roll.js";
// All coordinates use the same 240-square display, including the dock's enlarged view.
const ns="http://www.w3.org/2000/svg";
const black="#0b1016",ink="#f2f5f8",dim="#b7c2cc",edge="#73818e";
const blue="#82d0ff",green="#84e7c2";
export function trackTwoChoices(current="WTS",staged=null){
  return ["WTS","Bass","Organ","Rings"].map((name,i)=>
    [name,name===current?"Current":name===staged?"Staged":i<2?"Available":"Unavailable"]);
}
export const sectionColors={
  engines:{accent:blue,band:"#183344"},
  trackTwoPicker:{accent:blue,band:"#183344"},
  inserts:{accent:"#d2b8ff",band:"#342842"},
  fxrack:{accent:"#d2b8ff",band:"#342842"},
  effects:{accent:green,band:"#173a33"},
  step:{accent:"#becdeb",band:"#283449"},
  sample:{accent:"#a5dedf",band:"#21393f"},
  arp:{accent:blue,band:"#183344"},
  trackfx:{accent:"#d2b8ff",band:"#342842"},
  envelope:{accent:green,band:"#173a33"},
};
function element(parent,tag,attributes){
  const node=document.createElementNS(ns,tag);
  for(const [key,value] of Object.entries(attributes))node.setAttribute(key,value);
  parent.append(node);return node;
}
export function drawDisplay(svg,state,menu){
  if(!state.emptySlot&&state.buddyPlay?.roll){drawBuddyRollScreen(svg,state.buddyPlay.roll);return;}
  if(!state.emptySlot&&state.buddyPlay){drawBuddyPlay(svg,state.buddyPlay);return;}
  svg.replaceChildren();
  svg.setAttribute("viewBox","0 0 240 240");
  const entry=menu?.items[state.menuIndex];
  const rack=state.page==="fxrack"?state.fxRack:null;
  const name=rack?.label??entry?.[0]??(state.page==="sample"?state.name:"Step "+String(state.step).padStart(2,"0"));
  const tape=["Beat Repeat","Reverser","Juno chorus","Tape FX"].includes(name);
  const {accent,band}=sectionColors[state.page]??sectionColors.step;
  const group=element(svg,"g",{fill:"none","stroke-width":1.4,"stroke-linecap":"round","stroke-linejoin":"round"});
  const path=(d,stroke=ink,fill="none")=>element(group,"path",{d,stroke,fill});
  const rect=(x,y,width,height,rx,stroke,fill="none")=>element(group,"rect",{x,y,width,height,rx,stroke,fill});
  const circle=(cx,cy,r,stroke,fill="none")=>element(group,"circle",{cx,cy,r,stroke,fill});
  function label(x,y,value,size,color=ink,align="start"){
    const t=element(group,"text",{x,y,fill:color,"text-anchor":align,"font-family":"'Barlow Semi Condensed','Arial Narrow',sans-serif","font-size":size,"font-weight":600});
    t.textContent=value;
  }
  function curve(x,y,width,amp,cycles,color,phase=0){
    const points=[];
    for(let i=0;i<=72;i++){const t=i/72;points.push([x+t*width,y-amp*Math.sin(t*cycles*2*Math.PI+phase)]);}
    path("M"+points.map(([a,b])=>a.toFixed(2)+" "+b.toFixed(2)).join(" L"),color);
  }
  function disc(x,y,r){
    const platter=element(group,"g",{transform:`translate(${x} ${y}) scale(1 .7)`});
    for(const [radius,stroke,fill] of [[r,ink,black],[r*.8,dim,"none"],[r*.64,dim,"none"],[r*.32,accent,accent],[2,black,black]]){
      element(platter,"circle",{cx:0,cy:0,r:radius,stroke,fill});
    }
  }
  function spool(x,y){
    circle(x,y,24,ink);circle(x,y,5,accent);
    for(let i=0;i<3;i++){const a=i*Math.PI*2/3;circle(x+13*Math.cos(a),y+13*Math.sin(a),4,dim);}
  }
  function chassis(x,y,w,h,depth){
    const dx=depth,dy=-depth*.65;
    path(`M${x} ${y} l${dx} ${dy} h${w} l-${dx} ${-dy} z`,dim,tape?"#586c71":"#4e5763");
    path(`M${x+w} ${y} l${dx} ${dy} v${h} l-${dx} ${-dy} z`,dim,"#171d25");
    rect(x,y,w,h,2,dim,tape?"#232f33":"#262b34");
    for(const xx of [x+4,x+w-4])for(const yy of [y+4,y+h-4])circle(xx,yy,1.3,dim,black);
  }
  rect(0,0,240,240,0,"none",black);
  if(state.emptySlot){
    rect(0,0,240,22,0,"none",band);label(8,15,"BUDDY GRID · SLOT "+state.emptySlot,12,accent);
    label(120,102,"EMPTY SLOT "+state.emptySlot,25,ink,"middle");
    label(120,134,"No assigned engine",16,dim,"middle");
    label(120,158,"Choose another Buddy slot",14,dim,"middle");
    return;
  }
  if(state.nativeWtsScan){
    const hit=state.nativeWtsScan;
    rect(0,0,240,22,0,"none",band);label(8,15,"WTS · TRACK 2 · HELD NOTE",12,accent);
    const names=["C","C#","D","D#","E","F","F#","G","G#","A","A#","B"];
    label(12,57,"STEP "+(hit.step+1)+" · "+names[hit.pitch%12]+(Math.floor(hit.pitch/12)-1),24);
    label(12,95,hit.locked?"SCAN LOCK":"SCAN · BASE",20,hit.locked?"#d2b8ff":dim);
    label(12,150,String(hit.scan),48,ink);
    label(12,186,"K3  Lock Scan",17,accent);
    label(12,220,hit.locked?"SEL  Clear lock":"Release to leave held note",14,dim);
    return;
  }
  if(state.page==="trackTwoPicker"){
    rect(0,0,240,22,0,"none",band);label(8,15,"PICK ENGINE · TRACK 2",12,accent);
    label(8,49,"Track 2 engine",24);
    const {current,staged,loading}=state.trackTwoPicker??{};
    trackTwoChoices(current,staged).forEach(([name,status],i)=>{
      const y=60+36*i;
      const picked=status==="Current"||status==="Staged";
      rect(8,y,224,30,4,picked?accent:edge,picked?band:black);
      label(16,y+20,name,16,picked?ink:dim);
      label(224,y+20,status,12,picked?accent:dim,"end");
    });
    label(8,225,"SEQ Back",12,accent);
    label(232,225,loading?"Loading…":staged?"SEL Apply":"Live keys",11,dim,"end");
    return;
  }
  if(typeof state.bassCutoff==="number"){
    const amount=state.bassCutoff/127, res=typeof state.bassResonance==="number"?state.bassResonance:38, knee=26+amount*178;
    const peak=Math.round(res*14/100);
    rect(0,0,240,18,0,"none",band);
    label(8,13,"ENGINE · BASS",11,accent);label(232,13,"TRACK 2",11,ink,"end");
    label(8,43,"Bass",25);
    rect(183,25,49,18,2,"none",band);label(208,38,"MONO",11,accent,"middle");

    // A control diagram of the low-pass filter. K1 moves the knee horizontally; K2 shapes the peak.
    rect(8,51,224,95,0,"none","#0a1117");
    for(let x=20;x<232;x+=28)path(`M${x} 58V140`,"#20303b");
    const base=89, top=base-peak, rolloff=Math.min(231,knee+51), floor=base+(rolloff-knee);
    const response=`M9 ${base}H${knee-12}L${knee} ${top}L${rolloff} ${floor}H231`;
    path(response+"V141H9Z","none","#152d3b");
    path(response,accent).setAttribute("stroke-width",2);
    path(`M${knee} 60V${top-5}`,edge);
    const marker=circle(knee,top,2.5,accent,ink);
    marker.setAttribute("data-bass-knee","");

    const knob=(cx,title,value)=>{
      const ring=circle(cx,177,12,edge);
      ring.setAttribute("pathLength","360");
      ring.setAttribute("stroke-dasharray","270 90");
      ring.setAttribute("transform",`rotate(135 ${cx} 177)`);
      const angle=(135+270*value/127)*Math.PI/180;
      path(`M${cx} 177l${8*Math.cos(angle)} ${8*Math.sin(angle)}`,accent).setAttribute("stroke-width",2.5);
      label(cx+21,169,title,13,accent);label(cx+21,196,value,26);
    };
    knob(24,"K1 Cutoff",state.bassCutoff);
    knob(132,"K2 Resonance",res);
    path("M8 208H232","#27363d");
    rect(8,216,41,16,2,edge);label(28,228,"HOLD 2",10,ink,"middle");label(55,229,"Engine",12,dim);
    rect(143,216,32,16,2,edge);label(159,228,"SAVE",10,ink,"middle");label(181,229,"Project",12,dim);
    return;
  }
  if(state.page==="arp"){
    const mode=Math.max(0,arpModes.indexOf(state.arpName));
    rect(0,0,240,22,0,"none",band);label(8,15,state.panelHeading??"FM-1 · LOCAL ARP",12,accent);
    label(8,49,"Arpeggiator",24);
    rect(8,58,224,98,5,"#314652","#101c25");
    label(17,76,"ORDER PREVIEW",11,dim);
    label(223,76,arpModes[mode],17,mode?accent:dim,"end");
    for(const y of [91,107,123,139])path("M16 "+y+" H224","#263d4c");
    if(mode){
      // Example with four held pitches; this isn't a live playhead.
      const order=Array.from({length:8},(_,i)=>arpIndex(mode,4,i));
      const points=order.map((pitch,i)=>[22+28*i,139-16*pitch]);
      const chart=element(group,"g",{"data-arp-preview":order.join(",")});
      element(chart,"path",{d:"M"+points.map(point=>point.join(" ")).join(" L"),stroke:accent});
      for(const [cx,cy] of points)element(chart,"circle",{cx,cy,r:3,fill:accent,stroke:black});
    }else{
      element(group,"path",{d:"M22 115 H218",stroke:dim,"stroke-dasharray":"4 6","data-arp-preview":"off"});
    }
    // Keep these read-only labels aligned with the browser scheduler in fm1-arp.js.
    label(11,175,"RATE",11,dim);label(75,175,"1/16 FIXED",14,ink);
    label(155,175,"GATE",11,dim);label(228,175,"72%",14,ink,"end");
    for(const [i,text] of arpModes.entries()){
      const x=8+57*i,selected=i===mode;
      rect(x,185,53,25,3,selected?accent:"#314652",selected?band:black);
      label(x+26.5,202,text.toUpperCase(),10,selected?accent:dim,"middle");
    }
    label(8,230,"K1 Mode",12,accent);label(97,230,"K2–K4 N/A",10,dim,"middle");label(232,230,"Hold keys to play",12,dim,"end");
    return;
  }
  if (["trackfx","envelope"].includes(state.page)) {
    const isEnv=state.page==="envelope";
    rect(0,0,240,22,0,"none",band);label(8,15,state.panelHeading??((isEnv?"ENV":"FX")+" · TRACK "+state.track),12,accent);
    label(8,53,state.name,25);
    const controls=isEnv?[["K1 Slope",state.slots[3]]]:
      [["K1 Drive",state.slots[4]],["K2 High-pass",state.slots[5]],["K3 Low-pass",state.slots[6]]];
    controls.forEach(([key,value],i)=>{
      const y=85+37*i;
      label(10,y,key,14,accent);label(228,y,value,16,ink,"end");path("M10 "+(y+10)+"H230","#314652");
    });
    label(8,224,state.panelHeading?"Selected kit sound":"Selected track only",13,dim);
    return;
  }
  const remote=state.page==="effects";
  // Header band y 0-17: domain colour, "SECTION · PAGE" left, position right.
  rect(0,0,240,18,0,"none",band);rect(0,17,240,1,0,"none",accent+"88");
  const section=rack?"FX RACK":menu?(remote?"RHYTHM":state.page==="inserts"?"INSERT":"ENGINE"):(state.page==="sample"?"SAMPLE":"STEP");
  const page=rack?"FM-1":menu?(remote?"GRID FX":state.page==="inserts"?"FM-1":"FM-1"):"TRACK "+state.track;
  if(state.panelHeading)label(8,13,state.panelHeading,12,accent);
  else{label(8,13,section,11,accent);label(14+section.length*6.2,13,"·  "+page,11,ink);}
  if(rack)label(232,13,rack.status,11,rack.isDry?dim:accent,"end");
  else if(menu)label(232,13,(state.menuIndex+1)+" / "+menu.items.length,11,ink,"end");
  const ringsPatch=()=>{
    const raw=state.rings??{};
    const modeVal=raw.mode??state.ringsMode??"modal";
    const sympathetic=modeVal===1||String(modeVal).toLowerCase()==="sympathetic";
    const damping=Math.max(0,Math.min(127,Number(raw.damping??state.ringsDamping??48)||0));
    return {mode:sympathetic?"sympathetic":"modal",sympathetic,damping};
  };
  // Title y 21-45.
  label(8,40,state.ringsRoll?"Rings piano roll":state.organRoll?"Organ piano roll":name,23,ink);
  if(name==="Rings"&&!state.ringsRoll){
    const patch=ringsPatch();
    rect(154,25,78,18,2,"none",band);
    label(193,38,patch.sympathetic?"SYMPATHETIC":"MODAL",11,accent,"middle");
  }
  // Stage y 50-151: each page's picture, drawn in its original coordinates and fitted here.
  rect(8,50,224,102,4,"none","#0a1117");
  const art=element(svg,"g",{transform:"translate(120 50) scale(.81) translate(-120 -62)"});
  const outer=group;
  {const group=art;group.setAttribute("fill","none");group.setAttribute("stroke-width",1.6);group.setAttribute("stroke-linecap","round");group.setAttribute("stroke-linejoin","round");
  const path=(d,stroke=ink,fill="none")=>element(group,"path",{d,stroke,fill});
  const rect=(x,y,width,height,rx,stroke,fill="none")=>element(group,"rect",{x,y,width,height,rx,stroke,fill});
  const circle=(cx,cy,r,stroke,fill="none")=>element(group,"circle",{cx,cy,r,stroke,fill});
  function label(x,y,value,size,color=ink,align="start"){
    const t=element(group,"text",{x,y,fill:color,"text-anchor":align,"font-family":"'Barlow Semi Condensed','Arial Narrow',sans-serif","font-size":size,"font-weight":600});
    t.textContent=value;
  }
  function curve(x,y,width,amp,cycles,color,phase=0){
    const points=[];
    for(let i=0;i<=72;i++){const t=i/72;points.push([x+t*width,y-amp*Math.sin(t*cycles*2*Math.PI+phase)]);}
    path("M"+points.map(([a,b])=>a.toFixed(2)+" "+b.toFixed(2)).join(" L"),color);
  }
  function disc(x,y,r){
    const platter=element(group,"g",{transform:`translate(${x} ${y}) scale(1 .7)`});
    for(const [radius,stroke,fill] of [[r,ink,black],[r*.8,dim,"none"],[r*.64,dim,"none"],[r*.32,accent,accent],[2,black,black]]){
      element(platter,"circle",{cx:0,cy:0,r:radius,stroke,fill});
    }
  }
  function spool(x,y){
    circle(x,y,24,ink);circle(x,y,5,accent);
    for(let i=0;i<3;i++){const a=i*Math.PI*2/3;circle(x+13*Math.cos(a),y+13*Math.sin(a),4,dim);}
  }
  function chassis(x,y,w,h,depth){
    const dx=depth,dy=-depth*.65;
    path(`M${x} ${y} l${dx} ${dy} h${w} l-${dx} ${-dy} z`,dim,tape?"#586c71":"#4e5763");
    path(`M${x+w} ${y} l${dx} ${dy} v${h} l-${dx} ${-dy} z`,dim,"#171d25");
    rect(x,y,w,h,2,dim,tape?"#232f33":"#262b34");
    for(const xx of [x+4,x+w-4])for(const yy of [y+4,y+h-4])circle(xx,yy,1.3,dim,black);
  }
  switch(name){
    case "WTS":{
      const position=framePosition(state.scan);
      rect(9,66,222,114,3,dim,"#212a33");rect(14,71,212,104,1,"#465565",black);
      function trace(pos,colour){
        const left=Math.floor(pos),right=Math.min(left+1,shapes.length-1),mix=pos-left;
        const points=[];
        for(let j=0;j<128;j++){
          const t=j/127,sample=shapes[left][j]*(1-mix)+shapes[right][j]*mix;
          points.push((19+pos*6+t*153).toFixed(1)+" "+(148-pos*6-t*10-sample*.15).toFixed(1));
        }
        path("M"+points.join(" L"),colour);
      }
      for(let i=shapes.length-1;i>=0;i--)trace(i,"#708394");
      trace(position,blue);
      break;
    }
    case "Rayon":
      path("M49 151 Q65 144 70 119 Q75 87 95 87 Q116 87 121 120 Q125 144 141 151 Z");
      circle(96,157,6,accent,accent);path("M90 86 v-7 h10 v7",blue);
      path("M139 117 Q152 126 139 135 M150 108 Q173 126 150 144 M162 99 Q194 126 162 153",green);break;
    case "Knit":
      for(let i=0;i<4;i++){const y=166-i*12,x=24+i*5;path(`M${x} ${y} l43 -45 v45 l43 -45 v45 l43 -45 v45 h18`,i===1?accent:i===2?blue:ink);}break;
    case "Rings":{
      if(state.ringsRoll){
        const inset=element(art,"svg",{x:0,y:66,width:240,height:112});
        drawOrganNotes(inset,state.ringsRoll,true)(state.ringsCursor??-1);
        break;
      }
      const patch=ringsPatch(),damp=patch.damping/127,decayRate=.8+damp*4.2;
      const stage=element(group,"g",{"data-rings-mode":patch.mode,"data-rings-damping":patch.damping});
      const stagePath=(d,stroke,attrs={})=>element(stage,"path",{d,stroke,fill:"none",...attrs});
      if(!patch.sympathetic){
        // Modal: flowing harmonic resonator ring + smooth exponentially damped tail.
        const cx=66,cy=124;
        const ringPoints=(radius,modA,modB,phase)=>{
          const pts=[];
          for(let i=0;i<=48;i++){
            const a=i/48*Math.PI*2;
            const r=radius+modA*Math.sin(a*3+phase)+modB*Math.cos(a*2-phase);
            pts.push(`${(cx+r*Math.cos(a)).toFixed(1)} ${(cy+r*Math.sin(a)).toFixed(1)}`);
          }
          return "M"+pts.join(" L")+" Z";
        };
        stagePath(ringPoints(38,4.2,2.6,0),blue,{"data-rings-shape":"modal-ring"});
        stagePath(ringPoints(25,2.8,1.8,1.1),ink);
        element(stage,"circle",{cx,cy,r:11,stroke:green,fill:"none"});
        const envTop=[],envBot=[],wave=[];
        for(let i=0;i<=40;i++){
          const t=i/40,x=108+t*114,env=34*Math.exp(-t*decayRate);
          envTop.push(`${x.toFixed(1)} ${(cy-env).toFixed(1)}`);
          envBot.push(`${x.toFixed(1)} ${(cy+env).toFixed(1)}`);
          wave.push(`${x.toFixed(1)} ${(cy-env*Math.sin(t*Math.PI*5)).toFixed(1)}`);
        }
        stagePath("M"+envTop.join(" L")+" M"+envBot.join(" L"),dim,{"stroke-dasharray":"3 3","data-rings-envelope":"modal"});
        stagePath("M"+wave.join(" L"),accent,{"data-rings-tail":"modal"});
      }else{
        // Sympathetic: angular interlocking weave + distinct coupled second response with damped tail.
        const cx=64,cy=124;
        const weaveA="M24 124 L44 90 L64 124 L84 90 L104 124 L84 158 L64 124 L44 158 Z";
        const weaveB="M32 104 L64 84 L96 104 L76 124 L96 144 L64 164 L32 144 L52 124 Z";
        stagePath(weaveA,blue,{"data-rings-shape":"sympathetic-weave"});
        stagePath(weaveB,ink);
        stagePath("M44 124 L64 106 L84 124 L64 142 Z",green);
        const primary=[],second=[];
        for(let i=0;i<=16;i++){
          const t=i/16,x=110+t*112,env=28*Math.exp(-t*decayRate);
          const sign=i===0||i===16?0:(i%2?1:-1);
          primary.push(`${x.toFixed(1)} ${(104-sign*env).toFixed(1)}`);
          const t2=Math.max(0,(t-.18)/.82),env2=t<.18?0:24*Math.exp(-t2*decayRate);
          const sign2=t<.18||i===16?0:(i%2?-1:1);
          second.push(`${x.toFixed(1)} ${(146-sign2*env2).toFixed(1)}`);
        }
        stagePath("M"+primary.join(" L"),accent,{"data-rings-tail":"sympathetic"});
        stagePath("M110 146 L130 146 L"+second.slice(3).join(" L"),green,{"data-rings-second-response":"sympathetic","data-rings-tail":"sympathetic-second"});
      }
      break;
    }
    case "Organ":{
      if(state.organRoll){
        const inset=element(art,"svg",{x:0,y:66,width:240,height:112});
        drawOrganNotes(inset,state.organRoll,true)(state.organCursor);
        break;
      }
      const patch=state.organ??defaultOrgan;
      const stops=[[0,8,0,0,0],[4,8,5,0,0],[6,8,6,4,1],[6,8,7,6,5]][patch.stops];
      chassis(18,79,198,89,6);
      stops.forEach((value,i)=>{
        const x=33+i*25,y=95+value*5;
        path(`M${x} 95 v48`,dim);
        rect(x-7,y,14,7,2,i===1?green:blue,i===1?green:blue);
        label(x,160,["16′","8′","4′","2⅔′","2′"][i],10,ink,"middle");
      });
      const angle=(-130+260*patch.speed/127)*Math.PI/180;
      circle(177,119,19,dim,black);
      path(`M177 119 l${13*Math.sin(angle)} ${-13*Math.cos(angle)}`,green);
      label(177,159,"ROTOR",10,green,"middle");break;
    }
    case "Tape FX":{
      if(!rack&&state.tape){
        chassis(24,81,184,87,7);spool(69,118);spool(163,118);
        path("M47 129 L61 148 H171 L185 129",state.tape.on?accent:dim);
        label(116,162,state.tape.on?"WTS  ·  TAPE":"WTS  ·  BYPASS",10,state.tape.on?accent:dim,"middle");
        break;
      }
    }
    case "Beat Repeat":case "Reverser":
      chassis(32,85,169,80,9);spool(70,114);spool(162,114);path("M48 125 L63 151 H168 L184 125",ink);
      if(name==="Reverser")path("M138 174 H97 l9 -6 M97 174 l9 6",blue);
      else if(name==="Beat Repeat")path("M97 174 h34 l-5 -5 M137 168 v11",accent);
      else path("M70 114 H162",rack&&!rack.isDry?accent:dim);break;
    case "Gater":
      path("M24 156 H216",dim);
      for(let i=0;i<5;i++){const x=27+38*i;path(`M${x} 153 v-47 h18 v47`,i===2?accent:ink);}
      path("M27 91 h18 M27 87 v8 M45 87 v8",blue);break;
    case "Auto Filter":
      path("M32 90 v72 h176",dim);path("M35 111 H112 C130 111 126 87 137 89 S148 139 200 154",green);
      path("M137 101 v59",blue);circle(137,90,4,green,black);break;
    case "Digitiser":
      curve(25,131,180,30,1,dim);
      path("M25 131 h15 v-13 h16 v-13 h32 v13 h16 v13 h31 v14 h16 v14 h31 v-14 h15 v-14 h9",accent);break;
    case "Phaser":
      chassis(26,83,180,83,5);
      for(let i=0;i<3;i++)curve(34,115+i*7,162,18,1.4,[ink,dim,accent][i],i*.7);break;
    case "Juno chorus":{
      const chorus=rack?{...rack.chorus,on:!rack.isDry}:state.chorus;
      chassis(16,78,201,94,7);
      rect(23,85,187,15,0,"none","#b4c3cb");label(29,96,"STEREO   /   CHORUS",11,black);
      ["I","II","I+II"].forEach((value,i)=>{
        const x=29+i*38,active=i===chorus.mode;
        rect(x,118,29,23,2,active?accent:dim,active?accent:black);
        label(x+15,134,value,12,active?black:ink,"middle");
      });
      const angle=(-135+270*chorus.tone/127)*Math.PI/180;
      circle(172,130,15,dim,black);path(`M172 130 l${11*Math.sin(angle)} ${-11*Math.cos(angle)}`,ink);
      label(29,160,"MODE",11,dim);label(172,160,"TONE",11,dim,"middle");
      circle(201,108,3,dim,chorus.on?accent:black);
      break;
    }
    case "Vinyl":
      chassis(26,87,174,84,10);
      disc(96,127,49);
      circle(178,93,8,ink);path("M177 101 l-9 35 -31 13",ink);
      path("M139 144 l-9 5 3 6 10 -6 z",green,green);break;
    case "Rackverb":
      chassis(15,83,199,91,8);
      for(let x=27;x<203;x+=5)path(`M${x} 94 l2 -5`,"#526170");
      rect(26,104,99,34,2,dim,black);label(36,128,"ROOM",20,accent);
      for(let y=148;y<165;y+=3)path(`M26 ${y} h96`,"#738491");
      circle(148,122,10,dim,black);circle(185,122,10,dim,black);
      path("M148 122 l-4 -7 M185 122 l5 -6",ink);
      label(147,152,"DECAY",11,dim,"middle");label(185,152,"MIX",11,dim,"middle");break;
    case "Bypass":case "Dry":
      circle(36,130,7,ink);circle(204,130,7,ink);path("M44 130 H196",green);break;
    default:
      if(state.page==="sample"){
        const x=i=>18+204*i;
        const outline=state.peaks.map((p,i)=>[x(i/100),131-p[1]*40]);
        outline.push(...state.peaks.map((p,i)=>[x(i/100),131-p[0]*40]).reverse());
        if(outline.length)path("M"+outline.map(p=>p.join(" ")).join(" L")+" Z","none","#86dcd3");
        // Trim brackets: same blue, same shape as the instrument.
        path(`M${x(state.start)+7} 82 h-7 v92`,blue);path(`M${x(state.end)-7} 82 h7 v92`,blue);
      }else{
        const width=180/state.repeats,height=state.velocity/127*70;
        path("M29 167 H211",dim);
        for(let i=0;i<state.repeats;i++){const x=30+i*width;path(`M${x} 165 v-${height} q${width*.12} 0 ${width*.24} ${height*.57} t${width*.68} ${height*.43}`,i===0?blue:accent);}
      }
  }
  }
  const group2=outer;
  function ring(x,y,value,colour){
    const r=7,cx=x+r,cy=y+r,a0=135*Math.PI/180,a1=(135+270*Math.max(0,Math.min(127,value))/127)*Math.PI/180;
    element(group2,"circle",{cx,cy,r,stroke:"#273a44","stroke-width":2,fill:"none"});
    const large=a1-a0>Math.PI?1:0;
    element(group2,"path",{d:`M${cx+r*Math.cos(a0)} ${cy+r*Math.sin(a0)} A${r} ${r} 0 ${large} 1 ${cx+r*Math.cos(a1)} ${cy+r*Math.sin(a1)}`,stroke:colour,"stroke-width":2,fill:"none"});
    element(group2,"circle",{cx:cx+(r-3.5)*Math.cos(a1),cy:cy+(r-3.5)*Math.sin(a1),r:1.3,fill:ink,stroke:"none"});
  }
  function knob(col,tag,value,text,colour){
    const x=col?124:8;
    if(value!=null)ring(x,160,value,colour);
    label(x+(value!=null?20:0),169,tag,11,colour);
    label(x+(value!=null?20:0),192,String(text),21,ink);
  }
  function keycaps(caps){
    let x=8;
    for(const [key,verb,hot] of caps){
      const w=key.length*6+8;
      rect(x,214,w,15,2,hot??"#55636d",(hot??"#55636d")+"40");
      label(x+4,225,key,9,ink);x+=w+4;
      label(x,226,verb,11,hot??dim);x+=verb.length*5.6+10;
    }
  }
  if(state.page==="sample"){
    knob(0,"K1 In",Math.round(state.start*127),Math.round(state.start*100)+" %",blue);
    knob(1,"K2 Out",Math.round(state.end*127),Math.round(state.end*100)+" %",blue);
    keycaps([["SEL","Loop"],["PLAY","Fine"],["SAVE","To pad",green]]);
  }else if(rack){
    knob(0,"K1 "+rack.controlLabel,rack.controlNorm,rack.controlValue,accent);
    knob(1,"K2 Mix",Math.round(rack.mix*127/100),rack.mix+"%",rack.isDry?dim:accent);
    keycaps([["SEL","Effect"],["FX",rack.bypass?"Bypassed":"Active",rack.bypass?undefined:accent]]);
  }else if(!menu){
    knob(0,"K1 Velocity",state.velocity,state.velocity,blue);
    knob(1,"K2 Repeats",Math.min(127,state.repeats*16),state.repeats,accent);
    keycaps([["HOLD","Step"],["PLAY","Transport"]]);
  }else if(name==="Tape FX"){
    const bank=state.tapeBank??0;
    tapeKnobBanks[bank].forEach(({key,label},i)=>{
      const value=state.tape[key];
      knob(i,`K${i+1} ${label}`,value*1.27,value+" %",i?blue:accent);
    });
    keycaps([["EDIT",bank?"Main 1/2":"Motion 2/2"],["K3",state.tape.on?"Tape on":"Bypass",state.tape.on?accent:undefined]]);
  }else if(name==="Juno chorus"){
    const ch=state.chorus;
    knob(0,"K1 Mode",ch.mode*42,["I","II","I+II"][ch.mode],accent);
    knob(1,"K2 Tone",ch.tone,ch.tone,accent);
    keycaps([["HOME","Engine"],["K3",ch.on?"Insert on":"Bypassed",ch.on?accent:undefined]]);
  }else if(name==="Rings"){
    if(state.ringsRoll){
      knob(0,"Sound",null,"Str pluck",blue);
      knob(1,"Loop",null,"16 steps",green);
    }else{
      const patch=ringsPatch();
      knob(0,"K1 Mode",patch.sympathetic?127:0,patch.sympathetic?"Sympath":"Modal",blue);
      knob(1,"K2 Damping",patch.damping,Math.round(patch.damping/127*100)+"%",green);
    }
    keycaps([["REC","Overdub"],["PLAY","Transport"]]);
  }else if(name==="Organ"){
    const patch=state.organ??defaultOrgan;
    knob(0,"K1 Stops",patch.stops*127/3,registrations[patch.stops],blue);
    knob(1,"K2 Rotor",patch.speed,(.7+6*patch.speed/127).toFixed(1)+" Hz",green);
    keycaps([["SEL","Engine"],["FX","Chorus"]]);
  }else if(name==="WTS"){
    knob(0,"Shapes",null,String(shapes.length),accent);
    knob(1,"K2 Scan",state.scan,state.scan,accent);
    keycaps([["SEL","Engine"],["FX","Chorus"],["EDIT","Files"]]);
  }else{
    const unavailable=!remote&&["Rayon","Knit","Rackverb"].includes(name);
    label(8,186,unavailable?entry[1]+" · Unavailable":entry[1],15,ink);
    label(8,226,remote?(state.midi?"RHYTHM MASTER":"MIDI OFF"):unavailable?"UNAVAILABLE · PREVIEW ONLY":"DESIGN PREVIEW",11,dim);
  }
}
