import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import {mock} from "node:test";
import {fileURLToPath} from "node:url";

if(typeof mock.module!=="function"){
  const run=spawnSync(process.execPath,["--experimental-test-module-mocks","--no-warnings",fileURLToPath(import.meta.url)],{stdio:"inherit"});
  process.exit(run.status??1);
}
let flags=3;
const writes=[],modes=[];
mock.module("../../web/jacquard-record.js",{exports:{jacquardPort:()=>({
  status:async()=>({armed:flags,safe:2}),
  kitControl:async next=>{flags=next;writes.push(next);},
  nativeNotes:async()=>({state:{gen:1},notes:{}}),
})}});
globalThis.localStorage={getItem:()=>null};
if(!navigator.locks)Object.defineProperty(navigator,"locks",{value:{request:(_,f)=>f()}});
const {liveJacquard}=await import("../../web/jacquard-live.js");
const pair={input:{},output:{}};let project=null;
const live=liveJacquard({fm:{send(){}},ports:()=>pair,binding:()=>project,
  report(){},onMode:m=>modes.push(m)});
const cr=(cc,v)=>live.receiveCR([175,cc,v]);
const select=row=>cr(119,row);

select(1);
project={pack:1,project:0};live.trackTwoRebind(); // First Follow keeps the native kit focus.
await live.mode("replace");                       // browser changes the armed native kit
assert.deepEqual(writes,[7]);                      // preserve input-arm + wait flags
assert.equal(modes.at(-1),"replace");
select(9);
assert.equal(modes.at(-1),"overdub");              // primary WTS retains its own mode
flags=3;cr(115,1);cr(116,5);cr(112,16+flags);     // delayed native reports
assert.equal(modes.at(-1),"overdub");
await live.mode("replace");                       // set WTS without writing to Rhythm
cr(115,1);
assert.equal(modes.at(-1),"replace");
select(7);
assert.equal(modes.at(-1),"overdub");
flags=7;cr(115,2);cr(112,16+flags);               // Record + 8, then the native status
await live.mode("replace");                       // choosing current mode is also read-only
assert.equal(modes.at(-1),"replace");
assert.deepEqual(writes,[7]);
select(9);cr(118,4);                              // Record + 7 on the primary WTS
assert.equal(modes.at(-1),"overdub");
select(10);
const count=modes.length;
cr(112,0);cr(115,2);                              // hidden kit cannot drive another slot's UI
assert.equal(modes.length,count);
select(1);assert.equal(modes.at(-1),"replace");
await live.mode("overdub");
assert.deepEqual(writes,[7,3]);
select(9);assert.equal(modes.at(-1),"overdub");
live.stop();
console.log("Native kit and primary WTS keep independent recording modes across both controllers and browser edits.");
