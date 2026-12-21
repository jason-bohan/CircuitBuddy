import assert from "node:assert/strict";
import {beatMatchOptions,validBeatMatch} from "../../web/rhythm-beat-match.js";

const between=beatMatchOptions(1.5,120);
assert.deepEqual(between.shorter,{direction:"shorter",rate:1.5,steps:8,bpm:120});
assert.deepEqual(between.longer,{direction:"longer",rate:.75,steps:16,bpm:120});
const exact=beatMatchOptions(1,120);
assert.equal(exact.shorter.rate,2);
assert.equal(exact.longer.rate,.5);
assert.equal(beatMatchOptions(.5,120).shorter,null);
assert.equal(beatMatchOptions(16,120).longer,null);
for(const seconds of [undefined,NaN,0,.05,35]){
 assert.deepEqual(beatMatchOptions(seconds,120),{shorter:null,longer:null});
}
const config={...between.shorter,sound:0};
assert.equal(validBeatMatch(config),true);
for(const bad of [{rate:Infinity},{rate:1},{rate:.8},{steps:12},{sound:4.5},{direction:"longer"},{bpm:300},{extra:0}])
 assert.ok(!validBeatMatch({...config,...bad}));
console.log("Beat Match division choices, octave limits, no-match windows and saved-state bounds pass.");
