const beatMatchSteps=Object.freeze([4,8,16,32,64,128]);
// The pads choose the nearest shorter/longer straight division, not a stretch
// effect: the ratio is a pitch adjustment, bounded to an octave either way.
export function beatMatchOptions(seconds,bpm){
 const result={shorter:null,longer:null};
 if(!Number.isFinite(seconds)||seconds<=0||!Number.isFinite(bpm)||bpm<=0)return result;
 for(const steps of beatMatchSteps){
   const rate=seconds/(steps*15/bpm);
   if(rate<.5-1e-9||rate>2+1e-9||Math.abs(rate-1)<1e-9)continue;
   const direction=rate>1?"shorter":"longer";
   if(direction==="shorter"||!result.longer)result[direction]={direction,rate:Math.max(.5,Math.min(2,rate)),steps,bpm};
 }
 return result;
}
export function validBeatMatch(m){
 return m&&typeof m==="object"&&!Array.isArray(m)&&Object.keys(m).length===5&&
   Number.isInteger(m.sound)&&m.sound>=0&&m.sound<8&&beatMatchSteps.includes(m.steps)&&
   Number.isInteger(m.bpm)&&m.bpm>=40&&m.bpm<=240&&Number.isFinite(m.rate)&&
   m.rate>=.5&&m.rate<=2&&
   (m.direction==="shorter"&&m.rate>1||m.direction==="longer"&&m.rate<1);
}
