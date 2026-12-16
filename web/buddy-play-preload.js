import {bloomPlayer} from "./pressure-bloom.js";

// Players own voices, edits and RR counters. Only decoded takes and unfinished
// sample requests can be shared between a silent warmup and the live player.
export class BuddyPresetCache {
  banks=new Map();
  queue=[];
  generation=0;
  busy=false;

  player(program){
    let bank=this.banks.get(program.id);
    if(!bank){bank={data:[],pending:new Map()};this.banks.set(program.id,bank);}
    return bloomPlayer(program.takes,bank);
  }

  warm(active,neighbors,notes,report){
    const generation=++this.generation;
    const keep=new Set([active,...neighbors].map(p=>p.id));
    for(const id of this.banks.keys())if(!keep.has(id))this.banks.delete(id);
    this.queue=[active,...neighbors].map(program=>({generation,program,notes,report}));
    report("");
    this.drain();
  }

  async drain(){
    if(this.busy)return;
    this.busy=true;
    try{
      while(this.queue.length){
        const {generation,program,notes,report}=this.queue.shift();
        report("Preparing "+program.name+"…");
        try{
          this.decoder??=new OfflineAudioContext(2,1,48000);
          const player=this.player(program);
          const ready=await player.preload(this.decoder,notes,()=>generation===this.generation);
          if(generation===this.generation)report(program.name+(ready?" ready":" · phrase outside range"));
        }catch{
          if(generation===this.generation)report(program.name+" · load on selection");
        }
      }
    }finally{this.busy=false;}
  }
}
