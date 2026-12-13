import {createDisplayDemo, demoSong} from "./state.mjs";
import {beatScreen} from "./visualizer.mjs";

const rig = createDisplayDemo();
const byId = id => document.getElementById(id);
const shape = (tag, attrs) => "<"+tag+" "+Object.entries(attrs).map(([k,v])=>k+'="'+v+'"').join(" ")+"/>";
const text = (x,y,label,fill="#a8b7c7") =>
  '<text x="'+x+'" y="'+y+'" fill="'+fill+'" font-size="11" font-family="monospace">'+label+'</text>';
const pitches = ["C","C♯","D","D♯","E","F","F♯","G","G♯","A","A♯","B"];
const pitchLabel = n => pitches[n%12]+(Math.floor(n/12)-1);

function drawRoll({monitored, score, step, fresh}) {
  if (!monitored) return text(24,40,"Pinned track unavailable");
  const notes = monitored.notes, hi = Math.max(...notes.map(n=>n[1]))+1, lo = Math.min(...notes.map(n=>n[1]))-1;
  const row = 238/(hi-lo+1), dx = 656/score.steps;
  let art = "";
  for (let i=hi;i>=lo;i--) {
    const y = 30+(hi-i)*row;
    if (i%2) art += shape("rect",{x:48,y,width:656,height:row,fill:"#151f28"});
    art += text(10,y+Math.min(row-2,13),pitchLabel(i));
  }
  for (let i=0;i<=score.steps;i++) {
    const x=48+i*dx;
    art += shape("line",{x1:x,x2:x,y1:30,y2:268,stroke:i%4?"#243341":"#4b6578"});
    if (i%16===0 && i<score.steps) art += text(x+4,20,"BAR "+(1+i/16));
  }
  for (const [start,pitch,gate] of notes) {
    art += shape("rect",{x:49+start*dx,y:32+(hi-pitch)*row,width:gate*dx-2,
      height:Math.max(2,row-4),rx:3,fill:monitored.color});
  }
  const x=48+step*dx;
  return art+shape("line",{x1:x,x2:x,y1:26,y2:272,stroke:fresh?"#ffffff":"#9d8174","stroke-width":2});
}

function localArt(local) {
  if (local.screen==="Visualizer") return beatScreen(local);
  if (local.selected?.id==="kick") {
    let art="";
    for (let i=0;i<56;i++) {
      const h=36*Math.exp(-i/16)*Math.abs(Math.sin(i*1.1)), x=8+i*3.25;
      art += shape("line",{x1:x,x2:x,y1:50-h,y2:50+h,stroke:"#ffac83","stroke-width":2});
    }
    const marker=8+179*(local.trimOut/230);
    art+=shape("line",{x1:marker,x2:marker,y1:12,y2:84,stroke:"#82e4cd","stroke-width":2});
    return art+text(9,92,"IN  0 ms        OUT  "+local.trimOut+" ms");
  }
  return [37,64,47,72,30,52].map((v,i)=>shape("rect",{x:18+i*29,y:88-v,width:15,
    height:v,rx:2,fill:"#c8a6ff"})).join("");
}

function render() {
  const {local,monitor}=rig.view();
  byId("screen-title").textContent=local.screen;
  byId("local-context").textContent=local.screen==="Visualizer"?"Beat / Bar":"Instrument";
  byId("local-transport").textContent=(local.playing?"Playing":"Paused")+" · "+(1+Math.floor(local.step/16))+"."+(1+Math.floor(local.step/4)%4);
  byId("play").textContent=local.playing?"Pause":"Play";
  const viz=local.screen==="Visualizer";
  byId("local-panel").setAttribute("data-mode",viz?"visualizer":"editor");
  byId("local-art").setAttribute("viewBox",viz?"0 0 240 240":"0 0 200 100");
  byId("local-art").setAttribute("aria-label",viz?"Simulated beat and bar":"Simulated FM-1 display");
  byId("local-art").innerHTML=localArt(local);
  byId("trim-control").hidden=viz || local.selected?.id!=="kick";
  byId("trim-out").value=local.trimOut;
  byId("visualizer").setAttribute("aria-pressed",local.screen==="Visualizer");
  byId("visualizer").textContent=local.screen==="Visualizer"?"Back to edit":"Visualizer";
  for (const id of ["kick","organ"]) {
    byId(id).disabled=viz;
    byId(id).setAttribute("aria-pressed",local.selected?.id===id && !viz);
  }
  const showMixer=monitor.surface==="mixer";
  byId("monitor-name").textContent=showMixer?"Mixer":monitor.monitored?.name??"Track unavailable";
  byId("monitor-context").textContent=showMixer
    ?"Pinned · Demo values, no live meters"+(monitor.fresh?"":" · last snapshot")
    :monitor.score.name+" · "+monitor.score.tempo+" BPM · "+(monitor.pin?"Pinned":"Following")+(monitor.fresh?"":" · last snapshot");
  byId("monitor-roll").hidden=showMixer;
  byId("track-pin").hidden=showMixer;
  byId("mixer-frame").hidden=!showMixer;
  byId("mixer-frame").inert=!showMixer||!monitor.fresh;
  for (const name of ["roll","mixer"]) {
    byId("show-"+name).disabled=!monitor.fresh;
    byId("show-"+name).setAttribute("aria-pressed",String(monitor.surface===name));
  }
  const label=monitor.fresh?"Live":monitor.connected?"Waiting for sync":"Offline · frozen";
  if (byId("link").textContent!==label) byId("link").textContent=label;
  byId("link").className="tag "+(monitor.fresh?"live":"stale");
  byId("connection").textContent=monitor.connected?"Disconnect monitor":"Reconnect monitor";
  byId("pin").disabled=!monitor.fresh;
  if (!showMixer) byId("roll").innerHTML=drawRoll(monitor);
}

function action(fn) { fn(); rig.publish(); render(); }
for (const id of ["kick","organ"]) byId(id).onclick=()=>action(()=>rig.edit(id));
byId("trim-out").oninput=e=>action(()=>rig.trimKick(Number(e.target.value)));
byId("visualizer").onclick=()=>action(rig.toggleVisualizer);
byId("play").onclick=()=>action(rig.togglePlay);
for (const name of ["roll","mixer"]) byId("show-"+name).onclick=()=>action(()=>rig.chooseSurface(name));
byId("pin").onchange=e=>action(()=>rig.chooseMonitor(e.target.value||null));
byId("connection").onclick=()=>action(()=>rig.connect(!rig.view().monitor.connected));
setInterval(()=>action(rig.advance),60000/demoSong.tempo/4);
render();
