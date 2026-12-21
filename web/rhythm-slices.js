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

// Capture uses the output clock so a slow paint or a queued audio buffer does
// not move the cut to a point the listener has not heard yet.
export function liveSliceOffset(ctx,startedAt,eventAt,duration){
 const stamp=ctx.getOutputTimestamp?.();
 const stamped=Number.isFinite(eventAt)&&stamp?.contextTime>0&&stamp?.performanceTime>0&&
   Math.abs(eventAt-stamp.performanceTime)<1000;
 const heard=stamped?stamp.contextTime+(eventAt-stamp.performanceTime)/1000:
   ctx.currentTime-(ctx.outputLatency??0);
 return Math.round((heard-startedAt)/duration*sliceUnits);
}

export function recordLiveSliceMark(marks,index,offset,count){
 if(!sliceCounts.includes(count)||!Number.isInteger(index)||index<0||index>=count||
    !Number.isInteger(offset)||offset<0||offset>=sliceUnits||
    (marks.length?offset<=marks.at(-1).offset:offset!==0)||marks.some(mark=>mark.index===index))return false;
 marks.push({index,offset});
 return true;
}

export function liveSliceTrims(marks){
 if(marks.length<2)return [];
 return marks.map(({index,offset},i)=>[index,[offset,(marks[i+1]?.offset??sliceUnits)-offset]]);
}
