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
  reset(){
    this.update(()=>{this.heldPads=[];this.latchedPad=null;this.latch=false;});
  }
}
