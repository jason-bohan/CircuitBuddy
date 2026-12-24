// #504 Go CR in the live bridge: requests reach Buddy Grid one at a time,
// only the latest of a burst runs, and refusals are reported, not thrown.
import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import {mock} from "node:test";
import {fileURLToPath} from "node:url";

if(typeof mock.module!=="function"){
  const run=spawnSync(process.execPath,["--experimental-test-module-mocks","--no-warnings",fileURLToPath(import.meta.url)],{stdio:"inherit"});
  process.exit(run.status??1);
}
const views=[],confirmed=[];let refuse=null,release;
mock.module("../../web/jacquard-record.js",{exports:{jacquardPort:()=>({
  status:async()=>({armed:0,safe:3}),
  view:async job=>{if(refuse)throw Error(refuse);views.push(job);if(release)await release;},
})}});
globalThis.localStorage={getItem:()=>null};
if(!navigator.locks)Object.defineProperty(navigator,"locks",{value:{request:(_,f)=>f()}});
const {liveJacquard}=await import("../../web/jacquard-live.js");
const reports=[],pair={input:{},output:{}},project={pack:1,project:0};let connected=true;
const live=liveJacquard({fm:{send(){}},ports:()=>connected?pair:{},binding:()=>project,report:m=>reports.push(m)});
const job=(step,pitch)=>({slot:2,step,pitch,base:pitch-1,page:step>>3&1,notes:[]});

// One request: one restart.
await live.jumpCR(job(10,64),()=>confirmed.push(10));
assert.deepEqual(views,[job(10,64)]);assert.deepEqual(confirmed,[10]);
// While a restart runs, a burst of presses collapses to the latest.
let open;release=new Promise(r=>open=r);
const first=live.jumpCR(job(2,60),()=>confirmed.push(2));
await new Promise(r=>setImmediate(r));
live.jumpCR(job(3,61),()=>confirmed.push(3));live.jumpCR(job(4,62),()=>confirmed.push(4));const last=live.jumpCR(job(5,63),()=>confirmed.push(5));
assert.deepEqual(confirmed,[10],"a pending restart is not confirmed");
open();await first;await last;release=null;
assert.deepEqual(views.slice(1),[job(2,60),job(5,63)]);assert.deepEqual(confirmed,[10,2,5]);
// Refusals are reported and the next request still runs.
refuse="Release the Rhythm pads before Go CR.";
await live.jumpCR(job(10,64),()=>confirmed.push(99));
assert.equal(reports.at(-1),refuse);assert.deepEqual(confirmed,[10,2,5]);
refuse=null;connected=false;
await live.jumpCR(job(10,64),()=>confirmed.push(99));
assert.equal(reports.at(-1),"Connect the Rhythm for Go CR.");assert.deepEqual(confirmed,[10,2,5]);
connected=true;
await live.jumpCR(job(12,70),()=>confirmed.push(12));
assert.deepEqual(views.at(-1),job(12,70));assert.deepEqual(confirmed,[10,2,5,12]);
live.stop();
console.log("Go CR requests reach Buddy Grid in order, keep only the latest of a burst and report refusals.");
