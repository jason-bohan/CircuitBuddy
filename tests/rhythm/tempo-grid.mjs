import assert from 'node:assert/strict';
import {tempoGrid} from '../../web/rhythm-tempo-grid.js';
const seen=new Set();
for(let bpm=40;bpm<=240;bpm++){
  const cells=tempoGrid(bpm);
  assert.equal(cells.length,32);
  assert(cells.every(c=>["blue","white","off"].includes(c)));
  seen.add(cells.join(","));
  if(bpm<100)for(let row=0;row<4;row++)assert.deepEqual(cells.slice(row*8,row*8+2),["off","off"]);
}
assert.equal(seen.size,201);
for(const x of [39,241,120.5,"120",null])assert.throws(()=>tempoGrid(x),RangeError);
console.log("All 201 BPM values have distinct valid read-only LED glyphs.");
