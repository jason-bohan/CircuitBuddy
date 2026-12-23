import {strict as assert} from "node:assert";
import {validStockMacroAutomation,stockMacroAt,applyStockMacroPoint,clearStockMacroPoint,StockMacroClearGesture,StockMacroLiveCapture,writeStockMacroPoints,validStockMixerAutomation,stockMixerAudioPoint,writeStockMixerPoints,clearStockMixerPoint} from "../../web/rhythm-stock-automation.js";

const base=[64,0,127,64,0,0,127,0];
assert(validStockMacroAutomation({"0":100,"1":30,"7":127}));
for(const bad of [null,{},[],{"8":10},{"00":1},{"2":128},{"3":true},{"1":1.5},JSON.parse('{"__proto__":1}')])
  assert(!validStockMacroAutomation(bad));
let active={};
active=applyStockMacroPoint(active,{on:true,stockMacroAutomation:{"0":100}});
assert.equal(stockMacroAt(base,active)[0],100);
active=applyStockMacroPoint(active,{on:false,stockMacroAutomation:{"1":33}});
assert.deepEqual(stockMacroAt(base,active).slice(0,2),[100,33]);
active=applyStockMacroPoint(active,{on:true,stockMacroAutomation:{"0":32}},true);
assert.equal(stockMacroAt(base,active)[0],100);
assert.deepEqual(base,[64,0,127,64,0,0,127,0]);
console.log("Stock macro automation validates bytes, carries points through rests, respects mute and keeps base");

const original={on:true,velocity:91,stockMacroAutomation:{0:100,1:20}};
assert.equal(clearStockMacroPoint(original,7),original);
const cleared=clearStockMacroPoint(original,0);
assert.deepEqual(cleared,{on:true,velocity:91,stockMacroAutomation:{1:20}});
assert.deepEqual(clearStockMacroPoint(cleared,1),{on:true,velocity:91});
assert.deepEqual(original.stockMacroAutomation,{0:100,1:20});
const gesture=new StockMacroClearGesture(127);
assert.equal(gesture.turn(-20),null);
assert.equal(gesture.turn(5),null); // reverse a little without resetting the base knob
assert.equal(gesture.turn(-11),"automation");
assert.equal(gesture.turn(60),null);
const reset=new StockMacroClearGesture(120);
assert.equal(reset.turn(1),"default");
assert.equal(reset.turn(-120),null);
console.log("Clear Macro only deletes the selected point and requires 20% counterclockwise travel");

const recording=new StockMacroLiveCapture(3,1.2);
recording.turn(0,117);
recording.turn(1,13);
const visits=[{column:7,at:1},{column:6,at:1.5},{column:5,at:2},{column:4,at:2.5}];
assert.deepEqual(recording.due(visits,1.9),[6]);
assert.deepEqual(recording.due(visits,2),[5]);
assert.deepEqual(recording.due(visits,2.1),[]);
assert.deepEqual(recording.due(visits,2.4),[]);
assert.deepEqual(recording.due(visits,2.5),[4]);
const rest={on:false,velocity:90,repeats:1,stockMacroAutomation:{7:30}};
assert.deepEqual(writeStockMacroPoints(rest,recording.points),{...rest,stockMacroAutomation:{0:117,1:13,7:30}});
recording.release(0);assert.deepEqual(recording.points,{1:13});
recording.release(1);assert(!recording.active);
console.log("Live record respects reverse lane visits, audible clock, rests and untouched points");

assert(validStockMixerAutomation({volume:127,pan:-100,delay:0,reverb:127}));
for(const bad of [{},{pan:-101},{volume:128},{pan:true},{volume:3.5},{delay:128},{reverb:-1},{delay:true},null,[]])
  assert(!validStockMixerAutomation(bad));
assert.deepEqual(stockMixerAudioPoint({volume:40,pan:-100,delay:0,reverb:127}),{volume:40,pan:-1,delay:0,reverb:127});
const mixRest={on:false,velocity:96,repeats:1,stockMixerAutomation:{pan:27},stockMacroAutomation:{0:80}};
const mixed=writeStockMixerPoints(mixRest,{volume:50});
assert.deepEqual(mixed,{...mixRest,stockMixerAutomation:{volume:50,pan:27}});
assert.equal(writeStockMixerPoints(mixed,{volume:50}),mixed);
assert.deepEqual(mixRest.stockMixerAutomation,{pan:27});
console.log("Mixer points validate independently and preserve sample macro automation");

assert.deepEqual(clearStockMixerPoint(mixed,"pan"),{...mixed,stockMixerAutomation:{volume:50}});
assert.deepEqual(clearStockMixerPoint(mixRest,"pan"),{on:false,velocity:96,repeats:1,stockMacroAutomation:{0:80}});
assert.equal(clearStockMixerPoint(mixRest,"volume"),mixRest);
console.log("Clear removes only the named Mixer parameter, without erasing the step");
