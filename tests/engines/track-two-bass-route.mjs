import assert from "node:assert/strict";
import { trackTwoBassRoute } from "../../web/track-two-bass.js";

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

const reply=(request,armed)=>packet(4,2,1,4,...request.slice(8,12),armed);
binding={pack:1,project:6};now=20;sent.length=0;
route=create();
const first=route.inspectNative();
const request=sent.at(-1);
assert.deepEqual(request.slice(0,8),packet(4,1,4).slice(0,-1));
assert.equal(request.length,13);
assert.equal(route.inspectNative(),first);
assert.equal(sent.length,1);
assert.equal(route.receive(ack),false); // Legacy capability isn't native-state confirmation.
assert.equal(route.receive(reply(request,2)),false);
const wrong=reply(request,1);wrong[9]^=1;
assert.equal(route.receive(wrong),false);
assert(!route.note(57,90));
assert(route.receive(reply(request,0)));
assert.deepEqual(await first,{version:2,armed:false});
assert.equal(route.arm(patch),false); // A read must not give permission to arm.
assert(route.probe());assert(route.receive(ack));
const previous=route.inspectNative(), previousRequest=sent.at(-1);
assert(route.arm(patch));assert.equal(await previous,null);
const armed=route.inspectNative(), armedRequest=sent.at(-1);
assert.notDeepEqual(previousRequest,armedRequest);
assert(!route.receive(reply(previousRequest,0)));
assert(route.receive(reply(armedRequest,1)));
assert.deepEqual(await armed,{version:2,armed:true});
const resetting=route.inspectNative(), resetRequest=sent.at(-1);
route.clear();assert.equal(await resetting,null);
assert(!route.receive(reply(resetRequest,1)));
const changing=route.inspectNative(), changingRequest=sent.at(-1);
binding={...binding}; // reload at the same pack/project is a different binding
assert(!route.receive(reply(changingRequest,0)));
assert.equal(await changing,null);
const late=route.inspectNative(), lateRequest=sent.at(-1);
now+=751;assert(!route.receive(reply(lateRequest,0)));assert.equal(await late,null);
const withPort=route.inspectNative(), stalePort=sent.at(-1);
online=false;route.refresh();
assert.equal(await withPort,null);
assert(!route.receive(reply(stalePort,1)));
online=true;
assert.equal(await create().inspectNative(),null); // A silent old device times out.
console.log("Versioned Track 2 readback matches requests and rejects stale status on reset, reload and port loss.");

route=create();assert(route.probe());assert(route.receive(ack));
assert.equal(await route.inspectPatch(),null); // No session, no query.
assert(route.arm(patch));
const edited=[43,34,1,0,80,57,96,24,0,64];
const patchReply=(q,armed,fields=[])=>packet(8,1,1,4,...q.slice(8,12),armed,...fields);
const read=route.inspectPatch(), query=sent.at(-1);
assert.equal(query[5],8);
assert.equal(route.inspectPatch(),read); // Deduplicate the same read only.
assert.equal(await route.inspectNative(),null); // A patch reply cannot substitute for status.
assert(!route.receive(reply(query,1)));
assert(!route.receive(patchReply(query,1,edited.slice(1))));
assert(!route.receive(patchReply(query,1,edited.map((v,i)=>i===2?2:v))));
assert(!route.receive(patchReply(query,0,edited))); // Disarmed must not contain patch bytes.
assert(route.receive(patchReply(query,1,edited)));
assert.deepEqual(await read,edited);
const lost=route.inspectPatch(), lostQuery=sent.at(-1);
assert(route.receive(patchReply(lostQuery,0)));
assert.equal(await lost,null);
const stale=route.inspectPatch(), staleQuery=sent.at(-1);
route.clear();
assert.equal(await stale,null);
assert(!route.receive(patchReply(staleQuery,1,edited)));
assert(route.arm(patch));
const deadline=route.inspectPatch(), deadlineQuery=sent.at(-1);
now+=751;
assert(!route.receive(patchReply(deadlineQuery,1,edited)));
assert.equal(await deadline,null);
console.log("Edited Track 2 patch accepts only the fresh, complete, armed response.");
