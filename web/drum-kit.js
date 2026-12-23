import {CB_SYSEX_HEADER, cbSysex} from "./sysex.js";
// Sound numbers are stable pattern addresses. Pad order and pack sample IDs are independent.
export const kitHeader = CB_SYSEX_HEADER;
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
     !inRange(k.shape,5) || !list(k.positions,8,v=>inRange(v,32)) || new Set(k.positions).size!==8 ||
     Object.keys(kitShape).some(id=>k[id]!==undefined && !list(k[id],16,v=>inRange(v,128))))
    throw Error("Invalid drum kit");
  if(k.shape!==4 && placePads(k.shape,k.positions[0]).some((p,i)=>p!==k.positions[i]))throw Error("Invalid kit shape");
  return k;
}
// A one-shot command addresses a sample in a pack, never a native track.
// Start 0 and cutoff 127 are the unshaped sample and keep the original nine bytes.
export const kitShape={start:{min:0,max:127,plain:0},cutoff:{min:0,max:127,plain:127},drive:{min:0,max:127,plain:0}};
export function hitPacket(pack,sample,velocity,start=0,cutoff=127,drive=0){
  if(!inRange(pack,32)||!inRange(sample,128)||!inRange(velocity,128)||!velocity||!inRange(start,128)||!inRange(cutoff,128)||!inRange(drive,128))return null;
  if(drive)return cbSysex(88,pack,sample,velocity,start,cutoff,drive);
  if(start===0 && cutoff===127)return cbSysex(88,pack,sample,velocity);
  return cbSysex(88,pack,sample,velocity,start,cutoff);
}

