const get=id=>document.getElementById(id);
const ids=["drive","wow","flutter","mix"];
const play=get("play"),bypass=get("bypass"),deck=get("deck"),status=get("status");
let audio,worklet,level,demo,source,bypassed=false,starting=false;

// A locally synthesized chord and kick leave enough tail and stereo detail
// to hear modulated timing. No network audio assets or input permissions.
function makeDemo(ctx){
  const rate=ctx.sampleRate,beat=.625,bar=4*beat;
  const samples=Math.round(2*bar*rate),buf=ctx.createBuffer(2,samples,rate);
  const chord=[[130.81,164.81,196,246.94],[110,130.81,164.81,220]];
  for(let c=0;c<2;c++){
    const data=buf.getChannelData(c);
    for(let i=0;i<samples;i++){
      const t=i/rate,b=t%beat,p=t%bar,notes=chord[Number(t>=bar)];
      const kick=.27*Math.sin(2*Math.PI*(53*b+1.65*(1-Math.exp(-32*b))))*Math.exp(-19*b);
      let keys=0;
      for(let v=0;v<notes.length;v++){
        const f=notes[v],pan=(v%2===c?1:.64),phase=2*Math.PI*f*p;
        keys+=pan*(Math.sin(phase)+.22*Math.sin(2*phase))*.105;
      }
      const env=Math.min(1,p/.024,(bar-p)/.045)*Math.exp(-1.55*(p%(beat*2)));
      data[i]=(keys*env+kick*Math.min(1,b/.003))*Math.min(1,(samples-i)/(.015*rate));
    }
  }
  return buf;
}
function render(){
  play.textContent=source?"Stop demo":"Play demo";
  deck.dataset.playing=String(Boolean(source));
  bypass.setAttribute("aria-pressed",String(bypassed));
  status.textContent=(source?"Playing":"Ready")+" · "+(bypassed?"Dry signal":Number(get("mix").value)?"Tape on":"Dry mix");
}
function apply(){
  for(const id of ids){
    const value=Number(get(id).value);
    document.querySelector('output[for="'+id+'"]').value=value+"%";
    if(worklet)worklet.parameters.get(id).setValueAtTime(id==="mix"&&bypassed?0:value/100,audio.currentTime);
  }
  render();
}
for(const id of ids)get(id).addEventListener("input",apply);
bypass.onclick=()=>{bypassed=!bypassed;apply();};
play.onclick=async()=>{
  if(starting)return;
  if(source){
    const old=source,now=audio.currentTime;
    source=null;
    level.gain.setTargetAtTime(0,now,.007);old.stop(now+.04);
    play.disabled=true;old.onended=()=>{old.disconnect();play.disabled=false;};
    render();return;
  }
  starting=true;play.disabled=true;
  try{
    audio??=new AudioContext();
    await audio.resume();
    if(!worklet){
      await audio.audioWorklet.addModule("tape-worklet.js");
      worklet=new AudioWorkletNode(audio,"buddy-tape",{outputChannelCount:[2]});
      level=audio.createGain();level.gain.value=0;
      worklet.connect(level).connect(audio.destination);
      demo=makeDemo(audio);
    }
    apply();source=audio.createBufferSource();source.buffer=demo;source.loop=true;
    source.connect(worklet);
    level.gain.setTargetAtTime(.74,audio.currentTime,.012);
    source.start();render();
  }catch{
    source=null;render();status.textContent="Audio couldn’t start. Reload or try another browser.";
  }finally{starting=false;play.disabled=false;}
};
apply();
