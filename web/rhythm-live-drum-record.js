// Observe the scheduler's actual visits. Do not derive a step from global
// BPM: each lane can have its own range, direction, division, and swing.
export class DrumPadStepClock {
  constructor(laneCount=8){
    this.lanes=Array.from({length:laneCount},()=>[]);
  }
  clear(){for(const visits of this.lanes)visits.length=0;}
  visit(lane,column,at,micro,end){
    const visits=this.lanes[lane];
    const visit={column,at,micro,end};
    visits.push(visit);
    if(visits.length>32)visits.shift();
    return visit;
  }
  columnAt(lane,heard){
    return this.lanes[lane].findLast(event=>event.at<=heard)?.column;
  }
}

// Replace only the micro positions covered by the performance, including
// rests. A sounded attack uses the nearest representable position in its
// own step; the lane's scheduler supplies swung and subdivided audio times.
export function repeatWindowEdits(visits,attacks,start,end,readStep){
  const edits=new Map();
  if(end<=start)return edits;
  const epsilon=1e-7;
  let nextAttack=0;
  for(const [index,visit] of visits.entries()){
    const stop=Math.min(visit.end,visits[index+1]?.at??Infinity);
    if(stop<=start||visit.at>end||!visit.micro)continue;
    let covered=0,recorded=0,velocity;
    for(const [slot,at] of visit.micro.entries()){
      if(at>=start-epsilon&&at<end-epsilon)covered|=1<<slot;
    }
    while(nextAttack<attacks.length&&attacks[nextAttack].at<stop-epsilon){
      const hit=attacks[nextAttack++];
      if(hit.at<Math.max(start,visit.at)-epsilon||hit.at>end+epsilon)continue;
      let nearest=0;
      for(let slot=1;slot<visit.micro.length;slot++)
        if(Math.abs(hit.at-visit.micro[slot])+epsilon<Math.abs(hit.at-visit.micro[nearest]))nearest=slot;
      recorded|=1<<nearest;velocity=hit.velocity;
    }
    const previous=edits.get(visit.column)??readStep(visit.column);
    const original=previous.on?(previous.microSteps??legacyMask(previous.repeats)):0;
    const mask=(original&~covered)|recorded;
    if(mask===original&&(!recorded||velocity===previous.velocity))continue;
    const step={...previous,on:mask!==0,repeats:1};
    if(mask)step.microSteps=mask;
    else delete step.microSteps;
    if(recorded)step.velocity=velocity;
    edits.set(visit.column,step);
  }
  return edits;
}

function legacyMask(repeats){
  let mask=0;
  for(let i=0;i<repeats;i++)mask|=1<<Math.round(i*6/repeats);
  return mask;
}
