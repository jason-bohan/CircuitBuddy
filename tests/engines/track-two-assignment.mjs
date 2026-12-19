import assert from "node:assert/strict";
import { blankPhrase } from "../../web/jacquard-take.js";
import { decodePhraseWave, phraseWave } from "../../web/jacquard-live.js";
import { encodeTrackTwoAssignment, decodeTrackTwoAssignment } from "../../web/track-two-assignment.js";

const scope={pack:7,project:5};
const pitch=(pitch,velocity,gate)=>({pitch,velocity,gate});
const wts={...blankPhrase(),bars:3,notes:{15:{...pitch(67,110,23),scan:55}},automation:{24:{22:78}}};
wts.engineSlots=[null,{type:2,patch:[93,1,41],arp:3},null,null,null,null,null,
    {type:7,patch:[2,88],phrase:{...blankPhrase(),notes:{4:pitch(72,91,12)}}}];
const legacy=phraseWave(wts);
const assignment={kind:"bass",patch:[40,38,0,0,80,52,96,24,0,64],
    phrase:{...blankPhrase(),notes:{0:pitch(48,101,11),6:pitch(53,72,4)}}};
const input={scope,legacy,assignment};
const bytes=encodeTrackTwoAssignment(input);
const restored=decodeTrackTwoAssignment(bytes,scope);
assert.deepEqual(restored.scope,scope);
assert.deepEqual(restored.assignment,assignment);
assert.deepEqual(restored.legacy,legacy); // Exact old container, not an approximation.
assert.deepEqual(decodePhraseWave(restored.legacy),wts); // Old genuine decoder still works.
assert.throws(()=>decodePhraseWave(bytes),/Incomplete phrase archive/); // Never imitate legacy WTS.
assert.throws(()=>decodeTrackTwoAssignment(legacy,scope),/Track 2 assignment/);
assert.throws(()=>decodeTrackTwoAssignment(bytes,{...scope,project:6}),/another project/);
assert.throws(()=>decodeTrackTwoAssignment(bytes,{...scope,pack:6}),/another project/);
assert.throws(()=>decodeTrackTwoAssignment(bytes,null),/project scope/);
assert.throws(()=>decodeTrackTwoAssignment(bytes.slice(0,-7),scope),/Track 2 assignment/);
const future=bytes.slice();future[4]=2;
assert.throws(()=>decodeTrackTwoAssignment(future,scope),/Track 2 assignment/);
const altered=bytes.slice();altered[altered.length-1]^=1;
assert.throws(()=>decodeTrackTwoAssignment(altered,scope),/checksum/);
assert.throws(()=>encodeTrackTwoAssignment({...input,legacy:new Uint8Array([1,2,3])}),/phrase archive/);
assert.throws(()=>encodeTrackTwoAssignment({...input,assignment:{...assignment,patch:Array(10)}}),/patch/);
assert.throws(()=>encodeTrackTwoAssignment({...input,assignment:{...assignment,kind:"organ"}}),/Bass assignment/);
assert.throws(()=>encodeTrackTwoAssignment({...input,assignment:{...assignment,phrase:{...assignment.phrase,notes:{0:pitch(48,101,0)}}}}),/archived note/);
restored.legacy[0]=0;restored.assignment.patch[0]=0;
assert.deepEqual(decodeTrackTwoAssignment(bytes,scope).legacy,legacy);
assert.equal(decodeTrackTwoAssignment(bytes,scope).assignment.patch[0],40);
const nodeBuffer=Buffer.from(bytes);
const copy=decodeTrackTwoAssignment(nodeBuffer,scope);
assert.deepEqual(nodeBuffer,Buffer.from(bytes)); // Buffer.slice() aliases; don't alter input.
copy.legacy[0]=0;
assert.deepEqual(nodeBuffer,Buffer.from(bytes));
console.log("Track 2 rehearsal: scoped Bass phrase and intact legacy WTS recover independently.");
