import assert from "node:assert/strict";
import {
  liveSliceOffset,liveSliceTrims,recordLiveSliceMark,sliceFrameRange,sliceUnits,validSliceTrims
} from "../../web/rhythm-slices.js";

const ctx={currentTime:11.25,outputLatency:.10,
  getOutputTimestamp:()=>({contextTime:10.75,performanceTime:5000})};
assert.equal(liveSliceOffset(ctx,10,5250,2),2048,"use the audio the listener heard at the event");
const fallback={...ctx,getOutputTimestamp:()=>({contextTime:0,performanceTime:0})};
assert.equal(liveSliceOffset(fallback,10,5250,2),2355,"subtract device latency when no timestamp is available");

const marks=[];
assert.equal(recordLiveSliceMark(marks,0,1,4),false,"opening marker must be at source start");
assert.equal(recordLiveSliceMark(marks,2,0,4),true);
assert.deepEqual(liveSliceTrims(marks),[],"no additional point means no edit");
assert.equal(recordLiveSliceMark(marks,2,800,4),false,"a repeat press cannot replace a marker");
assert.equal(recordLiveSliceMark(marks,4,800,4),false,"only selected division pads are available");
assert.equal(recordLiveSliceMark(marks,0,800,4),true);
assert.equal(recordLiveSliceMark(marks,1,800,4),false,"no overlapping instants or zero-length slices");
assert.equal(recordLiveSliceMark(marks,1,sliceUnits,4),false,"can't cut after the file ends");
assert.equal(recordLiveSliceMark(marks,1,2400,4),true);
const edits=liveSliceTrims(marks);
assert.deepEqual(edits,[[2,[0,800]],[0,[800,1600]],[1,[2400,1696]]]);
assert.equal(validSliceTrims(Object.fromEntries(edits.map(([index,trim])=>["0:4:"+index,trim]))),true);
assert.deepEqual(edits.map(([index,trim])=>sliceFrameRange(8192,{index,count:4,trim})),[[0,1600],[1600,4800],[4800,8192]]);
console.log("Live slice clock, non-sequential pads, refusal, and covered frame ranges passed");
