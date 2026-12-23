import assert from "node:assert/strict";
import {stockPreviewMacroPoints,stockPreviewMixerPoints} from "../../web/rhythm-stock-automation.js";
const steps=[
 {stockMacroAutomation:{0:90}},{stockMacroAutomation:{1:14}},
 {stockMacroAutomation:{0:0,2:32}},{stockMacroAutomation:{1:0}},
 {},{stockMacroAutomation:{0:127,3:45}},{}
];
const read=i=>steps[i],bounds={start:2,end:5};
assert.deepEqual(stockPreviewMacroPoints(read,3,bounds,"forward"),{0:0,1:0,2:32});
assert.deepEqual(stockPreviewMacroPoints(read,3,bounds,"reverse"),{0:127,1:0,3:45});
assert.deepEqual(stockPreviewMacroPoints(read,3,bounds,"pingpong"),{0:0,1:0,2:32});
assert.deepEqual(stockPreviewMacroPoints(read,3,bounds,"random"),{1:0});
assert.deepEqual(stockPreviewMacroPoints(read,0,bounds,"reverse"),{0:90});
assert.deepEqual(stockPreviewMacroPoints(read,6,bounds,"forward"),{});
console.log("Manual preview follows the bounded first-pass order, without inventing random history.");

const mixer=[{stockMixerAutomation:{volume:10}}, {stockMixerAutomation:{pan:30}}, {stockMixerAutomation:{volume:100,delay:55}}];
assert.deepEqual(stockPreviewMixerPoints(i=>mixer[i],1,{start:0,end:2},"reverse"),{volume:100,delay:55,pan:30});
assert.deepEqual(stockPreviewMixerPoints(i=>mixer[i],1,{start:0,end:2},"random"),{pan:30});
