export const pressureBloom = {
  slot:"pressure-bloom", name:"Pressure Bloom", root:60,
  file:new URL("./buddy-pads/Pressure-Bloom-C4.wav",import.meta.url).href,
};

export function sustainBloom(source, offset=0) {
  if(offset>=5)return;
  source.loopStart=2;
  source.loopEnd=5;
  source.loop=true;
}

// Shares the lab's audio clock and master bus with the backing pattern.
export function bloomPlayer() {
  let ready;
  const held=new Map();
  function load(context) {
    ready??=fetch(pressureBloom.file).then(response=>{
      if(!response.ok)throw Error("Pressure Bloom sample unavailable");
      return response.arrayBuffer();
    }).then(bytes=>context.decodeAudioData(bytes)).catch(error=>{ready=null;throw error;});
    return ready;
  }
  function release(id,at) {
    const voice=held.get(id);
    if(!voice)return;
    held.delete(id);
    const now=at??voice.source.context.currentTime;
    voice.gain.gain.setTargetAtTime(0,now,.09);
    voice.source.stop(now+.55);
  }
  function attack(context,output,buffer,id,pitch,velocity,at=context.currentTime) {
    release(id,at);
    const source=context.createBufferSource(),gain=context.createGain();
    source.buffer=buffer;
    source.playbackRate.value=2**((pitch-pressureBloom.root)/12);
    sustainBloom(source);
    gain.gain.value=.45*velocity/127;
    source.connect(gain).connect(output);
    source.onended=()=>{source.disconnect();gain.disconnect();};
    held.set(id,{source,gain});
    source.start(at);
  }
  return {load,attack,release,clear(){for(const id of held.keys())release(id);}};
}
