// Locate a tap against scheduled visits, including each lane's real swing,
// speed and play order. A late snapped tap can wait for an unscheduled visit.
export function drumRecordPosition(visits,heard,quantised){
  const i=visits.findLastIndex(visit=>visit.at<=heard);
  if(i<0){
    const first=visits[0];
    if(quantised&&first?.end>first.at&&heard>=first.at-(first.end-first.at)/2)
      return {column:first.column,slot:0};
    return;
  }
  const current=visits[i],next=visits[i+1];
  if(quantised){
    const boundary=next?.at??current.end;
    if(boundary>current.at&&heard>=(current.at+boundary)/2)
      return next?{column:next.column,slot:0}:{column:current.column,slot:0,awaitAfter:current.at};
    return {column:current.column,slot:0};
  }
  let slot=0;
  for(let j=1;j<(current.micro?.length??0);j++)
    if(Math.abs(current.micro[j]-heard)<Math.abs(current.micro[slot]-heard))slot=j;
  return {column:current.column,slot};
}

export function writeDrumRecordTap(hit,velocity,slot){
  const bit=1<<slot;
  if(!hit.on)return {on:true,velocity,repeats:1,...(slot?{microSteps:bit}:{}),
    ...(hit.stockMacroAutomation?{stockMacroAutomation:hit.stockMacroAutomation}:{}),
    ...(hit.stockMixerAutomation?{stockMixerAutomation:hit.stockMixerAutomation}:{})};
  let mask=hit.microSteps;
  if(mask===undefined&&slot){
    mask=0;
    for(let i=0;i<hit.repeats;i++)mask|=1<<Math.round(i*6/hit.repeats);
    if(mask&bit)mask=undefined; // No conversion needed if the timing is already present.
  }
  if(mask!==undefined)mask|=bit;
  if(hit.velocity===velocity&&mask===hit.microSteps)return hit;
  return {...hit,velocity,...(mask===undefined?{}:{microSteps:mask})};
}

// One assigned sample per step (all micro hits use that sample). Recording a
// sample replaces the note probability/pitch/slice, not existing macro automation.
export function writeSampleFlipRecordTap(hit,velocity,slot,sound){
  const tap=writeDrumRecordTap(hit,velocity,slot);
  const next={...hit,...tap,sampleFlip:sound};
  delete next.probability;delete next.samplePitch;delete next.sampleSlice;
  if(!hit.on){
    if(tap.microSteps===undefined)delete next.microSteps;
    delete next.muted;
  }
  return next;
}


// A chromatic key auditions the track's current sample, so a newly recorded
// note replaces old sample overrides but preserves its step automation.
export function writeKeyboardRecordTap(hit,velocity,slot,pitch){
  const next={...writeDrumRecordTap(hit,velocity,slot),samplePitch:pitch};
  delete next.sampleFlip;delete next.sampleSlice;
  return next;
}
