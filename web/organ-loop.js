// Positions are sixteenths. Keep an absolute clock for measuring gates across
// the loop boundary, and store phase only when publishing a completed note.
export class OrganLoop {
  #beforePass;
  #undo;
  constructor(length=16){
    this.length=length;
    this.notes=[];
    this.rotor={};
    this.held=new Map();
    this.ends=new Map();
  }
  static load(data){
    if(!data || !Number.isInteger(data.length)||data.length<8||data.length>64||data.length%8)
      throw Error("Invalid Organ loop length");
    const loop=new OrganLoop(data.length);
    const inRange=(v,lo,hi)=>Number.isInteger(v)&&v>=lo&&v<=hi;
    if(!Array.isArray(data.notes)||data.notes.length>128*loop.length||
       !data.rotor||typeof data.rotor!=="object"||Array.isArray(data.rotor))throw Error("Invalid Organ loop");
    const keys=new Set();
    for(const n of data.notes){
      if(!n||!inRange(n.step,0,loop.length-1)||!inRange(n.pitch,0,127)||
         !inRange(n.velocity,1,127)||!inRange(n.gate,1,loop.length))throw Error("Invalid Organ note");
      const key=n.step*128+n.pitch;
      if(keys.has(key))throw Error("Duplicate Organ note");
      keys.add(key);loop.notes.push({...n});
    }
    for(const [step,value] of Object.entries(data.rotor)){
      if(String(Number(step))!==step||!inRange(+step,0,loop.length-1)||!inRange(value,0,127))
        throw Error("Invalid Rotor move");
      loop.rotor[step]=value;
    }
    return loop;
  }
  snapshot(){return {length:this.length,notes:this.notes.map(n=>({...n})),rotor:{...this.rotor}};}
  beginPass(patternLength){
    this.#beforePass=this.snapshot();
    if(!this.notes.length&&!Object.keys(this.rotor).length)this.length=patternLength;
  }
  get canUndo(){return !!this.#undo && !this.#beforePass;}
  undoLastPass(){
    if(!this.canUndo)return false;
    const {length,notes,rotor}=this.#undo;
    this.length=length;this.notes=notes;this.rotor=rotor;
    this.ends.clear();this.#undo=undefined;
    return true;
  }
  attack(key,pitch,velocity,tick){
    this.release(key,tick);this.held.set(key,{pitch,velocity,tick});
  }
  release(key,tick){
    const hit=this.held.get(key);if(!hit)return;
    if(!this.#beforePass)this.#undo=undefined;
    this.held.delete(key);
    const step=hit.tick%this.length;
    this.notes=this.notes.filter(n=>n.step!==step||n.pitch!==hit.pitch);
    this.notes.push({step,pitch:hit.pitch,velocity:hit.velocity,gate:Math.max(1,Math.min(this.length,tick-hit.tick))});
  }
  finish(tick){
    for(const key of this.held.keys())this.release(key,tick);
    const before=this.#beforePass;
    if(!before)return;
    this.#beforePass=undefined;
    if(!this.notes.length&&!Object.keys(this.rotor).length)this.length=before.length;
    if(JSON.stringify(before)!==JSON.stringify(this.snapshot()))this.#undo=before;
  }
  move(tick,value,initial){
    if(!this.#beforePass)this.#undo=undefined;
    if(!Object.keys(this.rotor).length)this.rotor[0]=initial;
    this.rotor[tick%this.length]=value;
  }
  get canMoveRotorPoints(){return !this.#beforePass;}
  moveRotorPoint(from,to){
    if(!this.canMoveRotorPoints)return false;
    const valid=step=>Number.isInteger(step)&&step>=0&&step<this.length;
    if(!valid(from)||!valid(to)||!Object.hasOwn(this.rotor,from)||Object.hasOwn(this.rotor,to))return false;
    this.#undo=undefined; // A deliberate stopped edit is not part of a recorded pass.
    this.rotor[to]=this.rotor[from];
    delete this.rotor[from];
    return true;
  }
  events(tick){
    const step=tick%this.length,events=[];
    for(const [id,end] of this.ends)if(tick>=end){events.push({type:"off",id});this.ends.delete(id);}
    let speed=this.rotor[step];
    // When the first marker is later than step 1, start with the speed
    // carried over from the end, just as the second and later passes do.
    if(tick===0 && speed===undefined)speed=Object.values(this.rotor).at(-1);
    if(speed!==undefined)events.push({type:"rotor",speed});
    for(const n of this.notes)if(n.step===step){
      // High-bit tokens belong to sequenced notes, below them are live keys.
      const id=0x80000000+step*128+n.pitch;
      events.push({type:"on",id,note:n.pitch,velocity:n.velocity});
      this.ends.set(id,tick+n.gate);
    }
    return events;
  }
}
