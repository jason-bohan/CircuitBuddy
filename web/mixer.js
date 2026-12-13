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
function mount(){
  let mix=createMixer();
  const lanes=document.querySelector("#lanes"),main=document.querySelector("#master");
  const format=v=>v===-60?"−∞ dB":(v>0?"+":"")+String(v).replace("-","−")+" dB";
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
  const strips=mix.channels.map((_,i)=>makeStrip(i,lanes));
  const master=makeStrip("master",main);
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
  function render(){
    strips.forEach((strip,i)=>renderStrip(strip,mix.channels[i],channelStatus(mix,i)));
    renderStrip(master,mix.master,{blocked:mix.master.mute,label:mix.master.mute?"Muted":"Stereo out"});
    const solo=mix.channels.filter(c=>c.solo).length;
    document.querySelector("#mixer-status").textContent=solo?solo+" soloed":"All channels";
  }
  document.querySelector("#reset").onclick=()=>{mix=createMixer();render();};
  render();
}
if(typeof document!=="undefined")mount();
