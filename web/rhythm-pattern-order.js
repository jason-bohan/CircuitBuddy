export const rhythmPlayOrders = Object.freeze([
  "Forward", "Reverse", "Ping-pong", "Random",
]);
export const rhythmPlayOrderKeys = Object.freeze(rhythmPlayOrders.map(label=>label.toLowerCase()));

export class RhythmPatternOrder {
  active = "forward";
  phase = 0;
  start = -1;
  end = -1;

  next(tick,start,end,requested,random=Math.random) {
    const width=end-start+1;
    const cycle=order=>order==="ping-pong"?Math.max(1,2*width-2):width;
    if(this.start!==start||this.end!==end){
      this.start=start;this.end=end;
      // On a first mid-cycle request, join the existing forward playhead.
      this.phase=tick%cycle(this.active);
    }
    if(this.phase===0)this.active=requested;
    const phase=this.phase;
    this.phase=(phase+1)%cycle(this.active);
    if(this.active==="reverse")return end-phase;
    if(this.active==="random")return start+Math.floor(random()*width);
    if(this.active==="ping-pong"&&phase>=width)return end-(phase-width+1);
    return start+phase;
  }
}
