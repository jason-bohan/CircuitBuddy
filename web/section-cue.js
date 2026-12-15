const barTicks=96; // 4/4 at the bridge's 24 PPQN
const defaultPlayers=["Rhythm","FM-1"];

// One shared simulated transport decides. A launch is a single event carrying
// the outgoing and incoming section, so renderers can release the old notes
// before starting the new patterns. This does not implement a live protocol.
export class SectionCue {
  #sections;
  #live;
  #pending=null;
  #running=false;
  #tick=-1;
  #serial=0;
  #players;

  constructor(sections,initial,players=defaultPlayers){
    this.#players=[...players];
    this.#sections=new Set(sections);
    if(!this.#sections.has(initial))throw new RangeError("Unknown initial section");
    this.#live=initial;
  }
  get live(){return this.#live;}
  get pending(){
    const cue=this.#pending;
    if(!cue)return null;
    return {id:cue.id,section:cue.section,at:cue.at,waiting:this.#players.filter(p=>!cue.ready.has(p))};
  }
  start(){
    if(this.#running)return false;
    this.#tick=-1;this.#running=true;return true;
  }
  stop(){this.#running=false;this.#pending=null;}
  queue(section){
    if(!this.#running || !this.#sections.has(section) || section===this.#live)return null;
    if(this.#pending?.section!==section){
      const at=(Math.floor(this.#tick/barTicks)+1)*barTicks;
      this.#pending={id:++this.#serial,section,at,ready:new Set(),withdrawn:new Set()};
    }
    return this.pending;
  }
  cancel(){
    if(!this.#pending)return false;
    this.#pending=null;return true;
  }
  prepare(id,player,ready=true){
    const cue=this.#pending;
    if(!cue || cue.id!==id || !this.#players.includes(player))return false;
    if(ready){
      // A delayed confirmation carries the same ID as the withdrawn one.
      // The player can confirm again once a new cue is queued.
      if(cue.withdrawn.has(player))return false;
      cue.ready.add(player);
    }else if(cue.ready.delete(player)){
      cue.withdrawn.add(player);
    }
    return true;
  }
  tick(position){
    if(!this.#running || !Number.isSafeInteger(position) || position<=this.#tick)return null;
    this.#tick=position;
    const cue=this.#pending;
    if(!cue || position<cue.at)return null;
    this.#pending=null;
    const {id,section,at}=cue;
    if(position>at)return {kind:"skipped",id,section,at,reason:"missed-boundary"};
    const waiting=this.#players.filter(p=>!cue.ready.has(p));
    if(waiting.length)return {kind:"skipped",id,section,at,reason:"not-ready",waiting};
    const from=this.#live;this.#live=section;
    return {kind:"launch",id,section,from,at};
  }
}
