// Sound numbers are stable pattern addresses. Pad order and pack sample IDs are independent.
export const kitHeader = [240,125,67,66];
export const inRange = (n,limit) => Number.isInteger(n) && n>=0 && n<limit;

export function placePads(shape,anchor){
  const width=[4,3,8,2][shape];
  if(!width || !inRange(anchor,32)) throw Error("Invalid kit layout");
  const x=Math.min(anchor%8,8-width), y=Math.min(anchor>>3,4-Math.ceil(8/width));
  return Array.from({length:8},(_,i)=>(y+Math.floor(i/width))*8+x+i%width);
}
export function newKit(refs=[]){
  return {sounds:Array.from({length:16},(_,i)=>refs[i]??null),
    pads:Array.from({length:8},(_,i)=>i),shape:0,positions:placePads(0,20)};
}
export function checkKit(k){
  const list=(a,n,check)=>Array.isArray(a) && a.length===n && Array.from(a).every(check);
  if(!k || !list(k.sounds,16,v=>v===null||inRange(v,128)) || !list(k.pads,8,v=>inRange(v,16)) ||
     !inRange(k.shape,5) || !list(k.positions,8,v=>inRange(v,32)) || new Set(k.positions).size!==8)
    throw Error("Invalid drum kit");
  if(k.shape!==4 && placePads(k.shape,k.positions[0]).some((p,i)=>p!==k.positions[i]))throw Error("Invalid kit shape");
  return k;
}
// A one-shot command addresses a sample in a pack, never a native track.
export function hitPacket(pack,sample,velocity){
  if(!inRange(pack,32)||!inRange(sample,128)||!inRange(velocity,128)||!velocity)return null;
  return [...kitHeader,88,pack,sample,velocity,247];
}

