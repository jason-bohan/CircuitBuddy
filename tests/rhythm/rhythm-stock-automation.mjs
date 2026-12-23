import {strict as assert} from "node:assert";
import {validStockMacroAutomation,stockMacroAt,applyStockMacroPoint} from "../../web/rhythm-stock-automation.js";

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
