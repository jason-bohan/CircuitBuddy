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
    this.cycleStart=this.phase===0;
    if(this.cycleStart)this.active=requested;
    const phase=this.phase;
    this.phase=(phase+1)%cycle(this.active);
    if(this.active==="reverse")return end-phase;
    if(this.active==="random")return start+Math.floor(random()*width);
    if(this.active==="ping-pong"&&phase>=width)return end-(phase-width+1);
    return start+phase;
  }
}

// Six integer units per sixteenth note represent all straight and triplet rates.
export const rhythmSyncLabels = Object.freeze(["1/4","1/4T","1/8","1/8T","1/16","1/16T","1/32","1/32T"]);
export const rhythmSyncUnits = Object.freeze([24,16,12,8,6,4,3,2]);
export const rhythmDefaultSyncRate = 4;
export const rhythmUnitsPerStep = 6;

// Map positions on the unswung grid to seconds within the current swing pair.
export function rhythmTimeAt(units,stepSeconds,stretch){
  const steps=Math.floor(units/rhythmUnitsPerStep);
  const fraction=units/rhythmUnitsPerStep-steps;
  return steps*stepSeconds+(steps%2?stretch:0)+fraction*(stepSeconds+(steps%2?-stretch:stretch));
}
