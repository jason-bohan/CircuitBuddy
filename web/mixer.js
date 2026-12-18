import {MIXER_CHANNEL} from "./mixer-feed.js";
import {liveMixer,liveChannelStatus,UNAVAILABLE} from "./mixer-live.js";
const demo=[
  ["Kick","Drum",-4,6],["Snare","Drum",-9,28],["Hats","Drum",-15,12],["Perc","Drum",-12,18],
  ["Bass","FM-1",-8,0],["WTS","FM-1",-14,20],["Organ","FM-1",-11,32],["FM","FM-1",-16,14],
];
const clamp=(x,min,max)=>Math.max(min,Math.min(max,Math.round(x)));
export function createMixer(){
  return {channels:demo.map(([name,source,level,send])=>({name,source,level,send,solo:false,mute:false})),
    master:{name:"Main",source:"Rhythm stereo",level:-3,mute:false}};
}
export function editMixer(mix,index,key,value){
  const master=index==="master";
  if(!master && (!Number.isInteger(index)||!mix.channels[index]))return mix;
  const channel=master?mix.master:mix.channels[index];
  let next;
  if(key==="level"&&Number.isFinite(value))next=clamp(value,-60,6);
  else if(key==="send"&&!master&&Number.isFinite(value))next=clamp(value,0,100);
  else if(key==="mute"||key==="solo"&&!master)next=!channel[key];
  else return mix;
  if(next===channel[key])return mix;
  const edit={...channel,[key]:next};
  if(master)return {...mix,master:edit};
  return {...mix,channels:mix.channels.map((item,i)=>i===index?edit:item)};
}
export function channelStatus(mix,i){
  const ch=mix.channels[i];
  if(ch.mute)return {blocked:true,label:"Muted"};
  if(mix.master.mute)return {blocked:true,label:"Master muted"};
  if(!ch.solo&&mix.channels.some(c=>c.solo))return {blocked:true,label:"Out of solo"};
  return {blocked:false,label:ch.solo?"Solo":"In mix"};
}
const LIVE_TIMEOUT=2500;
// Keep demo values out of a console that was showing the rig. On a lost feed
// retain the read-only layout, but do not retain any previous device readings.
function offlineMixer(){
  const mix=liveMixer({connected:false,mixerOpen:false,
    slots:Array.from({length:8},()=>({type:0,level:null}))});
  for(const channel of mix.channels){
    channel.name="—";channel.source="";channel.note="Waiting for bridge";
  }
  mix.master.hint="";mix.master.note="Waiting for bridge";
  mix.status="Bridge disconnected · waiting for live mixer data";
  return mix;
}
export function mixerSource({now=()=>Date.now(),timeout=LIVE_TIMEOUT}={}){
  let feed=null,at=-Infinity,hasConnected=false;
  return {
    receive(data){
      if(data?.kind!=="buddy-mixer")return false;
      if(data.connected)hasConnected=true;
      feed=data.connected?data:null;at=now();return true;
    },
    live(){
      if(feed && now()-at<=timeout)return liveMixer(feed);
      feed=null;
      return hasConnected?offlineMixer():null;
    },
  };
}
function mount(){
  let mix=createMixer(),mode="";
  const source=mixerSource();
  const lanes=document.querySelector("#lanes"),main=document.querySelector("#master");
  let channel=null;
  const sends=document.querySelector("#rhythm-sends");
  const sendStatus=document.querySelector("#rhythm-send-status");
  const sendBody=sends.querySelector("tbody");
  const sendRows=Array.from({length:8},(_,i)=>{
    const row=sendBody.insertRow();
    const name=document.createElement("th");name.scope="row";name.textContent="Rhythm "+(i+1);
    row.append(name);
    return {delay:row.insertCell(),reverb:row.insertCell()};
  });
  const lineInBox=document.querySelector("#line-in");
  const lineInSource=document.querySelector("#line-in-source");
  const lineInMeter=document.querySelector("#line-in-meter");
  const lineInLevel=document.querySelector("#line-in-level");
  const lineInLevelOut=document.querySelector("#line-in-level-out");
  const lineInMonitor=document.querySelector("#line-in-monitor");
  const lineInDryWet=document.querySelector("#line-in-drywet");
  const lineInDryWetOut=document.querySelector("#line-in-drywet-out");
  const lineInStatus=document.querySelector("#line-in-status");
  if(lineInMeter){
    for(const row of lineInMeter.querySelectorAll("i"))row.innerHTML="<b></b>".repeat(11);
    lineInLevel?.addEventListener("input",()=>{
      const v=Number(lineInLevel.value);
      setText(lineInLevelOut,v+"%");
      channel?.postMessage({kind:"buddy-mixer-line-in",level:v});
    });
    lineInMonitor?.addEventListener("click",()=>{
      const next=lineInMonitor.getAttribute("aria-pressed")!=="true";
      channel?.postMessage({kind:"buddy-mixer-line-in",monitor:next});
    });
    lineInDryWet?.addEventListener("input",()=>{
      const v=Number(lineInDryWet.value);
      setText(lineInDryWetOut,v+"%");
      channel?.postMessage({kind:"buddy-mixer-line-in",dryWet:v});
    });
  }
  const setText=(node,text)=>{if(node.textContent!==text)node.textContent=text;};
  function renderLineIn(li,isLive){
    if(!lineInBox)return;
    lineInBox.hidden=!isLive || !li;
    if(!isLive || !li)return;
    setText(lineInSource,li.source);
    const hasLevel=li.level!==null;
    lineInLevel.disabled=!li.controls.level;
    if(hasLevel)lineInLevel.value=li.level;
    setText(lineInLevelOut,hasLevel?li.level+"%":"—");
    lineInMonitor.disabled=!li.controls.monitor;
    lineInMonitor.setAttribute("aria-pressed",String(li.monitor===true));
    setText(lineInMonitor,li.monitor===true?"Monitor ON":li.monitor===false?"Monitor OFF":"Monitor");
    const hasDryWet=li.dryWet!==null;
    lineInDryWet.disabled=!li.controls.dryWet;
    if(hasDryWet)lineInDryWet.value=li.dryWet;
    setText(lineInDryWetOut,hasDryWet?li.dryWet+"%":"—");
    for(const row of lineInMeter.querySelectorAll("i")){
      const lit=li.meter?li.meter[row.dataset.ch]:0;
      row.querySelectorAll("b").forEach((cell,n)=>{cell.className=n<lit?(n===10?"peak":n>=8?"hot":"on"):"";});
    }
    lineInMeter.dataset.blank=String(!li.meter);
    lineInMeter.setAttribute("aria-label",li.meter?"Line-in L/R peak":li.meterNote);
    setText(lineInStatus,li.available?`${li.note} · ${li.meterNote}`:li.note);
  }
  function renderSends(snapshot,connected){
    sends.hidden=!snapshot;
    if(!snapshot)return;
    setText(sendStatus,!connected?"Bridge disconnected. Sends stay blank until observed again.":snapshot.active
      ?"Physical Rhythm tracks · last observed values (0–127). — means unread."
      :"No Rhythm project followed. Sends stay blank until observed.");
    snapshot.tracks.forEach(({track,delay,reverb})=>{
      const cells=sendRows[track-1];
      setText(cells.delay,String(delay??"—"));
      setText(cells.reverb,String(reverb??"—"));
    });
  }
  const format=v=>v===-60?"−∞ dB":(v>0?"+":"")+String(v).replace("-","−")+" dB";
  const percent=v=>v===null?"—":v+"%";
  const makeStrip=(index,container)=>{
    const master=index==="master",state=master?mix.master:mix.channels[index];
    const strip=document.createElement("section");
    strip.className="strip";strip.setAttribute("aria-label",state.name+" channel");
    strip.dataset.source=state.source==="Drum"?"drum":master?"master":"synth";
    strip.innerHTML='<header><p></p><h2></h2><small></small></header><div class="fader">'+
      '<div class="guide" aria-hidden="true"><span>+6</span><span>0</span><span>−12</span><span>−∞</span></div>'+
      '<input data-key="level" type="range" min="-60" max="6" value="0"></div><output class="level"></output>'+
      '<div class="actions"><button data-key="mute" type="button">Mute</button>'+
      (master?'':'<button data-key="solo" type="button">Solo</button>')+'</div>'+
      (master?'<p class="meter">No meter feed</p>':'<label class="send"><span>FX send <output></output></span><input data-key="send" type="range" min="0" max="100"></label>')+
      '<p class="readout"></p>';
    strip.querySelector("header p").textContent=master?"STEREO OUT":"CH "+String(index+1).padStart(2,"0");
    strip.querySelector("h2").textContent=state.name;
    strip.querySelector("header small").textContent=state.source;
    for(const node of strip.querySelectorAll("[data-key]")){
      const key=node.dataset.key;
      node.setAttribute("aria-label",state.name+" "+(key==="send"?"FX send":key));
      node.addEventListener(node.tagName==="INPUT"?"input":"click",()=>{
        mix=editMixer(mix,index,key,Number(node.value));render();
      });
    }
    container.append(strip);return strip;
  };
  // Supported slot trims are editable while Buddy Mixer is open and their level is known;
  // every control the rig lacks stays disabled. Blank meters stay blank.
  const makeLiveStrip=(index,container)=>{
    const master=index==="master";
    const strip=document.createElement("section");
    strip.className="strip live";
    strip.innerHTML='<header><p></p><h2></h2><small></small></header>'+
      '<div class="fader"><div class="guide" aria-hidden="true"><span>100</span><span>50</span><span>0</span></div>'+
      '<div class="trim" role="img"><span></span></div>'+
      (master?'':'<input data-key="level" type="range" min="0" max="100" hidden disabled>')+
      '</div><output class="level"></output>'+
      '<div class="actions"><button data-key="mute" type="button" disabled>Mute</button>'+
      (master?'':'<button data-key="solo" type="button" disabled>Solo</button>')+'</div>'+
      (master?'':'<p class="send unavailable">FX send<br><small></small></p>')+
      '<div class="cells" aria-label="'+(master?'FM-1 output L/R peak':'No meter')+'">'+
      (master?'<i data-ch="0"></i><i data-ch="1"></i>':'')+'</div>'+
      '<p class="readout"></p><p class="hint"></p>';
    for(const b of strip.querySelectorAll("button"))b.title=UNAVAILABLE;
    if(!master){
      strip.querySelector(".send small").textContent=UNAVAILABLE;
      const slider=strip.querySelector('[data-key="level"]');
      slider.addEventListener("input",()=>{
        const v=Number(slider.value);
        slider.setAttribute("aria-valuetext",percent(v));
        strip.querySelector(".level").value=percent(v);
        channel?.postMessage({kind:"buddy-mixer-trim",slot:index,level:v});
      });
    }
    for(const row of strip.querySelectorAll(".cells i"))row.innerHTML="<b></b>".repeat(11);
    container.append(strip);return strip;
  };
  let strips=[],master,badgeConnected;
  function build(next){
    mode=next;badgeConnected=undefined;lanes.replaceChildren();main.replaceChildren();
    const make=mode==="live"?makeLiveStrip:makeStrip;
    strips=mix.channels.map((_,i)=>make(i,lanes));
    master=make("master",main);
    const live=mode==="live";
    document.querySelector(".full-label").textContent=live?"LIVE · RIG SYNC":"SIMULATED · NOT CONNECTED";
    document.querySelector(".embed-label").textContent=live?"LIVE · RIG":"DEMO CONTROLS";
    document.querySelector(".badge").dataset.live=String(live);
    document.querySelector("#reset").hidden=live;
    document.querySelector(".subtitle").textContent=live?"Eight Buddy slots and the FM-1 output.":"Eight channels and a stereo master.";
    const footer=document.querySelector("footer");
    if(footer)footer.textContent=live
      ?"Levels as the FM-1 reports them. Edit supported trims here while Buddy Mixer is open, or use K1, K2 and Rhythm knobs 1–8. Buddy slots have no mute, solo, sends or individual meters. Line-in and Rhythm sends are shown separately."
      :"Demo controls only. Fader values are settings, not live meters. The FM-1 editor and audio routing are unchanged.";
  }
  function renderStrip(strip,ch,status){
    strip.dataset.blocked=String(status.blocked);
    strip.querySelector('[data-key="level"]').value=ch.level;
    strip.querySelector('[data-key="level"]').setAttribute("aria-valuetext",format(ch.level));
    strip.querySelector(".level").value=format(ch.level);
    strip.querySelector('[data-key="mute"]').setAttribute("aria-pressed",String(ch.mute));
    if(ch.send!==undefined){
      strip.querySelector('[data-key="solo"]').setAttribute("aria-pressed",String(ch.solo));
      strip.querySelector('[data-key="send"]').value=ch.send;
      strip.querySelector(".send output").value=ch.send+"%";
    }
    strip.querySelector(".readout").textContent=status.label;
  }
  function renderLive(strip,ch,status,index){
    const master=index==="master";
    strip.dataset.source=master?"master":ch.kind;
    strip.dataset.blocked=String(status.blocked);
    strip.dataset.selected=String(!!ch.selected);
    strip.setAttribute("aria-label",ch.name+(master?" output":" slot "+(index+1)));
    strip.querySelector("header p").textContent=master?"STEREO OUT":"SLOT "+(index+1);
    strip.querySelector("h2").textContent=ch.name;
    strip.querySelector("header small").textContent=ch.source;
    const hasFader=ch.fader==="fm1" || ch.fader==="native";
    const canEdit=!master && !!ch.controls?.level;
    const trim=strip.querySelector(".trim");
    const slider=strip.querySelector('[data-key="level"]');
    trim.dataset.known=String(ch.level!==null);
    trim.hidden=!hasFader || canEdit;
    strip.querySelector(".guide").hidden=!hasFader;
    trim.querySelector("span").style.height=(ch.level??0)+"%";
    trim.setAttribute("aria-label",ch.name+" level "+(hasFader?percent(ch.level):"not on this page"));
    if(slider){
      slider.hidden=!canEdit;slider.disabled=!canEdit;
      if(canEdit){
        slider.value=ch.level;
        slider.setAttribute("aria-label",ch.name+" trim");
        slider.setAttribute("aria-valuetext",percent(ch.level));
      }
    }
    strip.querySelector(".level").value=hasFader?percent(ch.level):"—";
    for(const row of strip.querySelectorAll(".cells i")){
      const lit=ch.meter?ch.meter[row.dataset.ch]:0;
      row.querySelectorAll("b").forEach((cell,n)=>{cell.className=n<lit?(n===10?"peak":n>=8?"hot":"on"):"";});
    }
    strip.querySelector(".cells").dataset.blank=String(!ch.meter);
    strip.querySelector(".readout").textContent=status.label;
    strip.querySelector(".hint").textContent=ch.hint;
  }
  function render(){
    const live=source.live();
    renderSends(live?.rhythmSends,live?.connected);
    renderLineIn(live?.lineIn,!!live);
    if((live?"live":"demo")!==mode)build(live?"live":"demo");
    if(live){
      if(badgeConnected!==live.connected){
        badgeConnected=live.connected;
        document.querySelector(".full-label").textContent=live.connected?"LIVE · RIG SYNC":"OFFLINE · READ-ONLY";
        document.querySelector(".embed-label").textContent=live.connected?"LIVE · RIG":"OFFLINE";
        document.querySelector(".badge").dataset.live=String(live.connected);
      }
      live.channels.forEach((ch,i)=>renderLive(strips[i],ch,liveChannelStatus(live,i),i));
      renderLive(master,live.master,{blocked:false,label:live.master.note},"master");
      document.querySelector("#mixer-status").textContent=live.status;
      return;
    }
    strips.forEach((strip,i)=>renderStrip(strip,mix.channels[i],channelStatus(mix,i)));
    renderStrip(master,mix.master,{blocked:mix.master.mute,label:mix.master.mute?"Muted":"Stereo out"});
    const solo=mix.channels.filter(c=>c.solo).length;
    document.querySelector("#mixer-status").textContent=solo?solo+" soloed":"All channels";
  }
  document.querySelector("#reset").onclick=()=>{mix=createMixer();render();};
  if(typeof BroadcastChannel!=="undefined"){
    channel=new BroadcastChannel(MIXER_CHANNEL);
    channel.onmessage=({data})=>{if(source.receive(data))render();};
    const hello=()=>{channel.postMessage({kind:"buddy-mixer-hello"});render();};
    setInterval(hello,1000);hello();
  }else render();
}
if(typeof document!=="undefined")mount();
