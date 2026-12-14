import assert from "node:assert/strict";
import { mock } from "node:test";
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
const { connectBridge }=await import("../web/fm1-bridge.js");
const packet=(...payload)=>[240,125,67,66,111,...payload,247];
const patch=[40,38,0,0,80,52,96,24,0,64];
const fake=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
const input=fake("CircuitBuddy FM-1"),output=fake(input.name);
const inputCR=fake("Circuit Rhythm"),outputCR=fake(inputCR.name);
const sent=[],rhythmSent=[];
output.send=m=>sent.push([...m]);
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
let route;
const disconnect=await connectBridge(()=>{},undefined,undefined,undefined,undefined,{onTrackTwoBass:r=>{route=r;}});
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
rebound({pack:3,project:8});
assert.equal(route.note(57,0),false);
assert.deepEqual(routePackets(),[packet(0),packet(1,1,4,...patch),packet(2,1,4,57,96),packet(3,1,4)]);
assert.deepEqual(rhythmSent.filter(m=>m[0]===240&&m[4]===111),[]);
assert(route.arm(patch));
input.state="disconnected";access.dispatchEvent(new Event("statechange"));
assert.deepEqual(routePackets().at(-1),packet(3,1,4)); // Output still reachable.
assert.equal(route.arm(patch),false);
disconnect();
assert.equal(route.note(57,96),false);
console.log("Opt-in FM-1 bridge isolates Track 2 Bass across actual port dispatch and project changes.");
