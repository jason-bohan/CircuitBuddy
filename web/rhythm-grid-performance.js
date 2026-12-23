// Default pack's sixteen performance slots; custom pack editing is separate.
export const LATCH_PAD=16,GATER_PAD=27,BEAT_REPEAT_PAD=19,PHASER_PAD=29,REVERSER_PAD=23,VINYL_PAD=31;
// Tempo divisions of one quarter-note beat (1/4, 1/8, 1/16, 1/32).
export const GATER_DIVISIONS=Object.freeze({25:1,26:2,27:4,28:8});
// Triplets are three/six repeats per quarter beat, rather than 2/4.
export const BEAT_REPEAT_DIVISIONS=Object.freeze({17:1,18:2,19:4,20:8,21:3,22:6});
export const BEAT_REPEAT_LABELS=Object.freeze({17:"1/4",18:"1/8",19:"1/16",20:"1/32",21:"1/8T",22:"1/16T"});
export const REVERSER_DIVISIONS=Object.freeze({23:1,24:4});
export const REVERSER_LABELS=Object.freeze({23:"1/4",24:"1/16"});
export const PHASER_VARIANTS=Object.freeze({29:1,30:2});
export const PHASER_LABELS=Object.freeze({29:"Light",30:"Heavy"});
export const VINYL_VARIANTS=Object.freeze({31:1,32:2});
export const VINYL_LABELS=Object.freeze({31:"Light",32:"Heavy"});

// Persist only stable latched choices (never presses or captured PCM).
const STOCK_FX_FAMILIES=[BEAT_REPEAT_DIVISIONS,REVERSER_DIVISIONS,GATER_DIVISIONS,PHASER_VARIANTS,VINYL_VARIANTS];
export function validStockGridLatch(value){
  if(!value||typeof value!=="object"||Object.keys(value).length!==3||
     !["version","enabled","pads"].every(k=>Object.hasOwn(value,k))||value.version!==1||typeof value.enabled!=="boolean"||!Array.isArray(value.pads)||
     value.pads.length>5||(!value.enabled&&value.pads.length))return false;
  const seen=new Set();
  for(const pad of value.pads){
    const family=Number.isInteger(pad)?STOCK_FX_FAMILIES.findIndex(map=>Object.hasOwn(map,pad)):-1;
    if(family<0||seen.has(family))return false;
    seen.add(family);
  }
  return true;
}

export class GridPerformance {
  latch=false;
  heldPads=[];
  latchedPad=null;
  constructor(publish,divisions=GATER_DIVISIONS,defaultPad=GATER_PAD){
    this.publish=publish;this.divisions=divisions;this.defaultPad=defaultPad;
  }
  get activePad(){return this.heldPads.at(-1)??this.latchedPad;}
  get active(){return this.activePad!==null;}
  get held(){return this.heldPads.length>0;}
  get latched(){return this.latchedPad!==null;}
  isHeld(pad){return this.heldPads.includes(pad);}
  update(change){
    const previous=this.activePad;
    change();
    if(previous!==this.activePad)this.publish(this.active,this.divisions[this.activePad]??4);
  }
  press(pad=this.defaultPad){
    if(!this.divisions[pad]||this.isHeld(pad))return;
    this.update(()=>{this.heldPads.push(pad);});
  }
  release(cancelled=false,pad=this.defaultPad){
    if(!this.isHeld(pad))return;
    this.update(()=>{
      const wasActive=this.activePad===pad;
      this.heldPads=this.heldPads.filter(p=>p!==pad);
      // A superseded release must not replace the active choice. Another
      // held variant resumes first; only an active last release can latch.
      if(this.latch&&!cancelled&&wasActive&&!this.held)
        this.latchedPad=this.latchedPad===pad?null:pad;
    });
  }
  toggleLatch(cancelHeld=false){
    this.update(()=>{
      if(cancelHeld)this.heldPads=[];
      this.latch=!this.latch;
      if(!this.latch)this.latchedPad=null;
    });
  }
  cancelHolds(){this.update(()=>{this.heldPads=[];});}
  restoreLatch(enabled,pad=null){
    this.update(()=>{this.heldPads=[];this.latch=enabled;this.latchedPad=enabled&&this.divisions[pad]?pad:null;});
  }
  reset(){
    this.update(()=>{this.heldPads=[];this.latchedPad=null;this.latch=false;});
  }
}
