import assert from "node:assert/strict";
import { trackTwoBassRoute } from "../web/track-two-bass.js";

const head=[240,125,67,66,111], packet=(...p)=>[...head,...p,247];
const ack=packet(0,1,1,4), patch=[40,38,0,0,80,52,96,24,0,64];
let online=true, binding={pack:1,project:4}, now=100, fail=false;
const sent=[];
const create=()=>trackTwoBassRoute({
    send: data=>{ if(fail)throw Error("disconnected"); sent.push([...data]); },
    online:()=>online, project:()=>binding, clock:()=>now,
});
let route=create();
assert.equal(route.receive(ack),false); // No unsolicited confirmation.
assert.equal(route.arm(patch),false);
assert.equal(route.note(57,96),false);
assert.deepEqual(sent,[]);
assert.equal(route.probe(),true);
assert.deepEqual(sent,[packet(0)]);
assert.equal(route.probe(),false);
for(const bad of [packet(0,2,1,4),packet(0,1,2,4),packet(0,1,1,2),packet(0,1,1,4,0)]) {
    assert.equal(route.receive(bad),false);
    assert.equal(route.arm(patch),false);
}
assert.equal(route.receive(ack),true);
assert.equal(route.arm([40,38,0,0]),false);
assert.equal(route.arm(Array(10)),false);
assert.equal(route.arm([...patch.slice(0,9),128]),false);
assert.equal(route.arm(patch),true);
assert.equal(route.note(57,96),true);
assert.equal(route.note(57,0),true);
assert.equal(route.note(28,96),false);
assert.equal(route.note(57,128),false);
assert.deepEqual(sent,[packet(0),packet(1,1,4,...patch),packet(2,1,4,57,96),packet(2,1,4,57,0)]);
binding={pack:1,project:5};
assert.equal(route.note(57,96),false);
assert.deepEqual(sent.at(-1),packet(3,1,4));
assert.equal(route.arm(patch),true); // Explicit rearm on the current project.
route.close();
assert.deepEqual(sent.at(-1),packet(3,1,4));
assert.equal(route.note(57,96),false);
assert.equal(route.probe(),false);

route=create();assert(route.probe());
now+=751;
assert.equal(route.receive(ack),false);
assert.equal(route.arm(patch),false);
assert.equal(route.probe(),false); // No same-session retries for nonce-free replies.
route=create();assert(route.probe());assert(route.receive(ack));
binding=null;
assert.equal(route.arm(patch),false);
binding={pack:1,project:6};
assert(route.arm(patch));
fail=true;
assert.equal(route.note(57,90),false);
fail=false;
assert.equal(route.arm(patch),false); // Ambiguous send: retire, never replay an edge.
route=create();assert(route.probe());assert(route.receive(ack));
assert(route.arm(patch));
online=false;route.refresh();
online=true;assert.equal(route.arm(patch),false);
assert.equal(route.receive(ack),false);
console.log("Track 2 Bass opt-in: exact capability, project retirement and no legacy output.");
