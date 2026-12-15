import assert from "node:assert/strict";
import { mock } from "node:test";
import * as rhythmFiles from "../web/rhythm-sample.js";
import { blankPhrase } from "../web/jacquard-take.js";
let archiveBytes;
mock.module("../web/rhythm-sample.js",{exports:{...rhythmFiles,
    rhythmDirectory:async()=>[{id:4,name:"JQ8-GUARD"}],
    fetchRhythmSample:async()=>archiveBytes,
}});
let rebound;
let project;
mock.module("../web/rhythm-kit.js", { exports: { rhythmKit(_access,_out,_report,onBinding) {
    rebound=next=>{project=next;onBinding();};
    return {
        binding:()=>project,
        formantSeed:()=>null,
        midiChannelMap:()=>null,
        mixerChannelsReady:()=>false,
        resetKitPort(){},
        receive:()=>true,
        stop:()=>rebound(null),
        restore:async()=>rebound({pack:3,project:7}),
    };
}}});
const { rehearseTrackTwoClock } = await import("../web/track-two-clock.js");
const { rehearseTrackTwoSwitch } = await import("../web/track-two-switch.js");
const { encodeTrackTwoAssignment } = await import("../web/track-two-assignment.js");
const { phraseWave } = await import("../web/jacquard-live.js");
const legacyPatch = [93,1,41], organPatch = [2,88];
archiveBytes = phraseWave({...blankPhrase(),rackOnly:true,engineSlots:[
    null,{type:2,patch:legacyPatch},null,null,null,null,null,
    {type:7,patch:organPatch,phrase:blankPhrase()},
]});
const { connectBridge }=await import("../web/fm1-bridge.js");
const packet=(...payload)=>[240,125,67,66,111,...payload,247];
const patch=[40,38,0,0,80,52,96,24,0,64];
const fake=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
const input=fake("CircuitBuddy FM-1"),output=fake(input.name);
const inputCR=fake("Circuit Rhythm"),outputCR=fake(inputCR.name);
const sent=[],rhythmSent=[];
const nativeNotes = new Set();
let nativeArmed = false;
const legacy = (...payload) => [240,125,67,66,...payload,247];
const forced = legacy(80,3,7,1);
const same = (a,b) => a.length===b.length && a.every((v,i)=>v===b[i]);
output.send=m=>{
    sent.push([...m]);
    if (same(m,forced) || same(m,packet(3,1,4))) {
        nativeArmed=false;
        nativeNotes.clear();
    } else if (same(m,packet(1,1,4,...patch))) {
        nativeArmed=true;
    } else if (m[4]===111 && m[5]===2 && nativeArmed) {
        if (m[9]) nativeNotes.add(m[8]); else nativeNotes.delete(m[8]);
    }
};
outputCR.send=m=>rhythmSent.push([...m]);
const access=Object.assign(new EventTarget(),{inputs:[input,inputCR],outputs:[output,outputCR]});
navigator.requestMIDIAccess=async()=>access;
globalThis.localStorage={getItem:()=>null,setItem(){}};
const forward=(port,data)=>port.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
const routePackets=()=>sent.filter(m=>m[0]===240&&m[4]===111);
const vanilla=await connectBridge(()=>{});
await new Promise(resolve=>setTimeout(resolve,0));
assert.deepEqual(routePackets(),[]);
vanilla();
let route,recorder;
const disconnect=await connectBridge(()=>{},undefined,undefined,undefined,r=>{recorder=r;},{onTrackTwoBass:r=>{route=r;}});
await new Promise(resolve=>setTimeout(resolve,0));
assert(route);
assert.deepEqual(routePackets(),[]);  // Even the opt-in connection doesn't probe automatically.
assert.equal(route.arm(patch),false);
assert(route.probe());
forward(inputCR,packet(0,1,1,4)); // Unrelated port cannot authorize Bass.
assert.equal(route.arm(patch),false);
forward(input,packet(0,1,1,4));
assert(route.arm(patch));
assert(route.note(57,96));
assert(nativeNotes.has(57));
const startRestore=sent.length, originalBinding=project;
assert.equal((await recorder.restore()).name,"JQ8-GUARD");
assert.equal(project,originalBinding); // Same binding object, not project change.
assert.equal(nativeArmed,false);
assert.equal(nativeNotes.size,0);
const restored=sent.slice(startRestore);
assert.equal(restored.filter(m=>same(m,forced)).length,1);
assert(restored.findIndex(m=>same(m,packet(3,1,4)))>=0);
assert(restored.findIndex(m=>same(m,packet(3,1,4)))<restored.findIndex(m=>same(m,forced)));
assert(restored.some(m=>same(m,legacy(81,1,...legacyPatch))));
assert(restored.some(m=>same(m,legacy(74,7,7)))); // Existing Track 8 Organ is restored.
const sentAfterRestore=sent.length;
assert.equal(route.note(57,0),false);
assert.equal(route.note(59,96),false);
assert.equal(sent.length,sentAfterRestore);
assert(route.arm(patch)); // No new capability probe needed, but arm is explicit.
assert(route.note(59,96));
assert(nativeNotes.has(59));
rebound({pack:3,project:8});
assert.equal(route.note(57,0),false);
assert.deepEqual(routePackets(),[packet(0),packet(1,1,4,...patch),packet(2,1,4,57,96),packet(3,1,4),packet(1,1,4,...patch),packet(2,1,4,59,96),packet(3,1,4)]);
assert.deepEqual(rhythmSent.filter(m=>m[0]===240&&m[4]===111),[]);
assert(route.arm(patch));
input.state="disconnected";access.dispatchEvent(new Event("statechange"));
assert.deepEqual(routePackets().at(-1),packet(3,1,4)); // Output still reachable.
assert.equal(route.arm(patch),false);
disconnect();
assert.equal(route.note(57,96),false);
console.log("Opt-in FM-1 bridge isolates Track 2 Bass across actual port dispatch and project changes.");

// Reuse the actual rack-only restore with the higher-level switch and clock.
input.state="connected";
const ownerDisconnect=await connectBridge(()=>{},undefined,undefined,undefined,
    r=>{recorder=r;},{onTrackTwoBass:r=>{route=r;}});
await new Promise(resolve=>setTimeout(resolve,0));
assert(route.probe());
forward(input,packet(0,1,1,4));
const wtsNotes=[];
const switcher=rehearseTrackTwoSwitch({project:()=>project,bass:route,wtsNote:(...m)=>wtsNotes.push(m)});
const phrase={...blankPhrase(),notes:{1:{pitch:58,velocity:89,gate:3}}};
const candidate=encodeTrackTwoAssignment({scope:project,legacy:archiveBytes,assignment:{kind:"bass",patch,phrase}});
const apply=()=>switcher.restoreBass(async()=>candidate,fn=>fn());

// A restore already waiting for its lock must not arm from under a rack reset,
// even while no native Bass lane is armed.
let finishRead, beginLock;
const atLock=new Promise(resolve=>{beginLock=resolve;});
const delayed=switcher.restoreBass(async()=>candidate,fn=>new Promise(resolve=>{
    finishRead=()=>resolve(fn());
    beginLock();
}));
await atLock;
const bindingBefore=project;
await recorder.restore();
assert.equal(project,bindingBefore);
const afterUnarmedReset=routePackets().length;
finishRead();
assert.equal(await delayed,false);
assert.equal(routePackets().length,afterUnarmedReset);

assert(await apply());
const oldTag=switcher.generation();
const hold=switcher.press(oldTag,57,100);
const oldClock=rehearseTrackTwoClock(switcher,oldTag,phrase);
oldClock(250);oldClock(248);
assert(hold && nativeNotes.has(57));
await recorder.restore();
assert.equal(switcher.press(oldTag,57,80),null);
assert.equal(switcher.press(switcher.generation(),57,80),null); // Bass remains chosen.
assert.deepEqual(wtsNotes,[]);
assert(await apply());
const newTag=switcher.generation();
assert.notEqual(newTag,oldTag);
const fresh=switcher.press(newTag,57,101);
assert(fresh && nativeNotes.has(57));
const afterFresh=routePackets().length;
assert.equal(switcher.release(hold),false);
for(let i=0;i<6;i++)oldClock(248);
assert.equal(routePackets().length,afterFresh);
assert(nativeNotes.has(57));
assert(switcher.release(fresh));
assert.equal(nativeNotes.size,0);
assert.deepEqual(switcher.recoverWts(),archiveBytes);
ownerDisconnect();
console.log("Forced restore also retires hold, clock and pending read ownership before a fresh Bass arm.");
