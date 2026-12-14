// Stock pad positions in the demo pack, not a general-purpose Grid FX rack.
export const LATCH_PAD=16,GATER_PAD=27;

export class GridPerformance {
  latch=false;
  held=false;
  latched=false;
  constructor(publish){
    this.publish=publish;
  }
  get active(){return this.held||this.latched;}
  update(change){
    const previous=this.active;
    change();
    if(previous!==this.active)this.publish(this.active);
  }
  press(){
    this.update(()=>{this.held=true;});
  }
  release(cancelled=false){
    if(!this.held)return;
    this.update(()=>{
      if(this.latch&&!cancelled)this.latched=!this.latched;
      this.held=false;
    });
  }
  toggleLatch(){
    this.update(()=>{
      this.latch=!this.latch;
      if(!this.latch)this.latched=false;
    });
  }
  reset(){
    this.update(()=>{this.held=this.latched=this.latch=false;});
  }
}
