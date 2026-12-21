// Observe the scheduler's actual visits. Do not derive a step from global
// BPM: each lane can have its own range, direction, division, and swing.
export class DrumPadStepClock {
  constructor(laneCount=8){
    this.lanes=Array.from({length:laneCount},()=>[]);
  }
  clear(){for(const visits of this.lanes)visits.length=0;}
  visit(lane,column,at){
    const visits=this.lanes[lane];
    visits.push({column,at});
    if(visits.length>32)visits.shift();
  }
  columnAt(lane,heard){
    return this.lanes[lane].findLast(event=>event.at<=heard)?.column;
  }
}
