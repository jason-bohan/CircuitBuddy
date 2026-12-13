// Live audition arpeggiator. It does not rewrite the playing sequence.
export const arpModes = ["Off", "Up", "Down", "Up/Down"];
export function arpIndex(mode, n, step) {
  if (mode===0 || n<1) return -1;
  if (mode===2) return n-1-step%n;
  if (mode===3 && n>1) {
    const period=2*n-2, position=step%period;
    return position<n?position:period-position;
  }
  return step%n;
}
export function createArp({attack,release,tempo,later=setTimeout,cancel=clearTimeout}) {
  const held=new Map();
  const key="fm1-arp";
  let mode=0,step=0,tick=null,gate=null,sounding=false;
  const noteOff=()=>{if(sounding){sounding=false;release(key);}};
  function stop() {
    if(tick!==null)cancel(tick);
    if(gate!==null)cancel(gate);
    tick=gate=null;step=0;noteOff();
  }
  function play() {
    tick=null;
    if(!mode||!held.size)return;
    const notes=[...new Set(held.values())].sort((a,b)=>a-b);
    const duration=15000/tempo();
    noteOff();sounding=true;attack(key,notes[arpIndex(mode,notes.length,step++)]);
    gate=later(()=>{gate=null;noteOff();},duration*.72);
    tick=later(play,duration);
  }
  function clear() {
    if(!mode)for(const id of held.keys())release(id);
    held.clear();stop();
  }
  return {
    setMode(value) {
      if(!Number.isInteger(value)||!arpModes[value]||value===mode)return;
      clear();mode=value;
    },
    press(id,note) {
      if(held.has(id))return;
      held.set(id,note);
      if(!mode)attack(id,note);
      else if(tick===null)play();
    },
    lift(id) {
      if(!held.delete(id))return;
      if(!mode)release(id);
      if(!held.size)stop();
    },
    clear,
  };
}
