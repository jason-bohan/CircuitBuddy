// Default pack's Gater slots; other performance families remain unavailable.
export const LATCH_PAD=16,GATER_PAD=27;
// Tempo divisions of one quarter-note beat (1/4, 1/8, 1/16, 1/32).
export const GATER_DIVISIONS=Object.freeze({25:1,26:2,27:4,28:8});

export class GridPerformance {
  latch=false;
  heldPads=[];
  latchedPad=null;
  constructor(publish){
    this.publish=publish;
  }
  get activePad(){return this.heldPads.at(-1)??this.latchedPad;}
  get active(){return this.activePad!==null;}
  get held(){return this.heldPads.length>0;}
  get latched(){return this.latchedPad!==null;}
  isHeld(pad){return this.heldPads.includes(pad);}
  update(change){
    const previous=this.activePad;
    change();
    if(previous!==this.activePad)this.publish(this.active,GATER_DIVISIONS[this.activePad]??4);
  }
  press(pad=GATER_PAD){
    if(!GATER_DIVISIONS[pad]||this.isHeld(pad))return;
    this.update(()=>{this.heldPads.push(pad);});
  }
  release(cancelled=false,pad=GATER_PAD){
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
