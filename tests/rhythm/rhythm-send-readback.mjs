import assert from "node:assert/strict";
import {rhythmSendReadback} from "../../web/rhythm-send-readback.js";
const posts=[],obs=rhythmSendReadback(s=>posts.push(s));
const a={pack:7,project:3},map=[9,1,2,3,4,5,6,7];
assert.equal(obs.receive([185,31,1]),false);
obs.bind(a,map);
assert.equal(obs.snapshot().active,true);
assert.equal(obs.snapshot().tracks[0].reverb,null);
for(const invalid of [[185,31],[185,31,1,0],[185,31,128],[185,"31",1],[185,31,1.2],[175,31,1],[191,31,1],[176,31,1],[185,91,1]])assert.equal(obs.receive(invalid),false);
assert.equal(obs.receive([185,31,0]),true);
assert.equal(obs.receive(Uint8Array.of(183,32,127)),true);
assert.deepEqual(obs.snapshot().tracks[0],{track:1,delay:null,reverb:0});
assert.deepEqual(obs.snapshot().tracks[7],{track:8,delay:127,reverb:null});
const n=posts.length;
obs.receive([185,31,0]);obs.bind(a,map.slice());
assert.equal(posts.length,n);
const exposed=obs.snapshot();exposed.tracks[0].reverb=80;
assert.equal(obs.snapshot().tracks[0].reverb,0);
obs.bind(a,[0,1,2,3,4,5,6,7]); // same project, changed mapping
assert.equal(obs.snapshot().tracks[7].delay,null);
obs.receive([176,31,2]);
obs.bind({...a},[0,1,2,3,4,5,6,7]); // same project ID, different binding session
assert.equal(obs.snapshot().tracks[0].reverb,null);
for(const badMap of [[0,1,2,3,4,5,6,6],[0,1,2,3,4,5,6,15],[0,1,2,3,4,5,6,-1],[0,1,2,3,4,5,6,NaN],[0,1]]){
  obs.bind(a,badMap);
  assert.equal(obs.snapshot().active,false);
  assert.equal(obs.receive([176,31,10]),false);
}
// Arrhythmia lock and restore may look like ordinary CCs, not saved settings.
obs.bind(a,[0,10,2,3,4,5,6,7]); // Native track 2 is MIDI channel 11.
obs.receive([186,32,57]);
for(const value of [74,20,74]){
  assert.equal(obs.receive([186,31,value]),true);
  assert.deepEqual(obs.snapshot().tracks[1],{track:2,delay:57,reverb:value});
  assert.equal(obs.snapshot().tracks[0].reverb,null);
}
obs.bind(null,null);
assert.equal(obs.snapshot().active,false);
console.log("Rhythm send input: validated CCs, authoritative channels, and fresh connection state.");
