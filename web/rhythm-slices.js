// Store relative coordinates, not WAV-specific frames. A source slot and its
// division count identify a trim independently of the currently selected pad.
export const sliceUnits=4096;
export const sliceCounts=Object.freeze([4,8,16]);
export const sliceTrimKey=(sound,count,index)=>sound+":"+count+":"+index;
export const defaultSliceTrim=(count,index)=>[index*sliceUnits/count,sliceUnits/count];
export const validSliceTrim=trim=>Array.isArray(trim)&&trim.length===2&&
 trim.every(Number.isInteger)&&trim[0]>=0&&trim[1]>0&&trim[0]+trim[1]<=sliceUnits;
export function validSliceTrims(map){
 if(!map||typeof map!=="object"||Array.isArray(map))return false;
 return Object.entries(map).every(([key,trim])=>{
   const match=/^[0-7]:(4|8|16):([0-9]|1[0-5])$/.exec(key);
   return match&&Number(match[2])<Number(match[1])&&validSliceTrim(trim);
 });
}
export function sliceFrameRange(frames,{index,count,trim}){
 if(validSliceTrim(trim)){
   const from=Math.min(frames-1,Math.floor(trim[0]*frames/sliceUnits));
   const to=Math.min(frames,Math.max(from+1,Math.floor((trim[0]+trim[1])*frames/sliceUnits)));
   return [from,to];
 }
 return [Math.floor(index*frames/count),Math.floor((index+1)*frames/count)];
}
