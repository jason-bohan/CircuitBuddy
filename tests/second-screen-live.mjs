import assert from "node:assert/strict";

const nodes=new Map(), labels=[], positions=[];
const canvas=new Proxy({
  fillText(value,x,y){labels.push(value);positions.push([value,x,y,this.textAlign]);},
  measureText(value){return {width:value.length*8};}
},{get(target,key){return target[key] ?? (()=>{});}});
globalThis.document={fonts:{ready:Promise.resolve()},getElementById(id){
  if(!nodes.has(id))nodes.set(id,{getContext:()=>canvas,clientWidth:844,clientHeight:390,
    addEventListener(type,handler){this[type]=handler;},setAttribute(){}});
  return nodes.get(id);
}};
globalThis.requestAnimationFrame=callback=>callback();
globalThis.devicePixelRatio=1;globalThis.addEventListener=()=>{};
const timers=new Map();
let timerID=0, sent=0, failSend=false, clock=0;
Object.defineProperty(globalThis,"performance",{value:{now:()=>clock},configurable:true});
globalThis.setInterval=callback=>{timers.set(++timerID,callback);return timerID;};
globalThis.clearInterval=id=>timers.delete(id);
const input={name:"FM-1",state:"connected"},output={name:"FM-1",state:"connected",send(){
  if(failSend)throw Error("closed output");
  sent++;
}};
Object.defineProperty(globalThis,"navigator",{value:{requestMIDIAccess:async()=>({inputs:[input],outputs:[output]})},configurable:true});
await import("../web/second-screen.js");
await nodes.get("connect").click();
const send=(cmd,...payload)=>input.onmidimessage({data:[240,125,70,83,cmd,...payload,247]});
send(16,1,0);send(17,8,1,1,1,0);
nodes.get("follow").click();labels.length=0;
send(18,0,75,105,99,107);send(21,0,2,0,0,0);
assert.equal(labels.length,0);
nodes.get("follow").click();assert(labels.includes("Kick"));assert(labels.includes("FM-1 0 % · 2 dropouts"));
send(17,11,1,1,2,0);
positions.length=0;send(18,0,...Buffer.from("Buddy Backbeat"));
assert.deepEqual(positions.slice(0,4),[
  ["RHYTHM",56,12,"left"],["·  KIT",114,12,"left"],
  ["Buddy Backbeat",788,12,"right"],["TRACK 1",656,12,"right"]
]);
send(50,0,0,0,127,1,2,3,4,5,6,7); // unknown colour index falls back to pad 1

// Optional bench readout uses live STATUS only. Absent telemetry, zeros,
// reboot/reset and the saturation boundary all have distinct meanings.
const stats=document.getElementById("loadStats"), reset=document.getElementById("loadReset");
assert.equal(stats.textContent,"FM-1 load 0% · Max reported 0% · Dropouts +0");
send(21,82,2,0,0,0);
send(21,46,5,0,0,0);
assert.equal(stats.textContent,"FM-1 load 46% · Max reported 82% · Dropouts +3");
reset.click();
assert.equal(stats.textContent,"FM-1 load 46% · Max reported — · Dropouts +0");
send(18,0,...Buffer.from("No new status"));
assert.equal(stats.textContent,"FM-1 load 46% · Max reported — · Dropouts +0");
send(21,51,6,0,0,0);
assert.equal(stats.textContent,"FM-1 load 51% · Max reported 51% · Dropouts +1");
send(21,17,0,0,0,0);
assert.equal(stats.textContent,"FM-1 load 17% · Max reported 17% · Dropouts +0");
send(21,78,127,127,0,0);
assert.match(stats.textContent,/Dropout counter at limit/);
reset.click();
assert.match(stats.textContent,/Dropout counter at limit/);
const connect=nodes.get("connect"), status=nodes.get("status");
const oldMessage=input.onmidimessage, oldPulse=timers.values().next().value;
assert.equal(sent,1);
labels.length=0;
input.state="disconnected";input.onstatechange();
assert.equal(stats.hidden,true);assert.equal(reset.disabled,true);
assert.equal(connect.hidden,false,"unplugging the FM-1 makes Connect available");
assert.match(status.textContent,/disconnected/i);
assert(labels.includes("Connect the FM-1, or open a recording"),"an old live scene cannot look current");
assert.equal(timers.size,0);
input.state="connected";
await connect.click();
assert.equal(sent,2);
assert.equal(timers.size,1);
oldMessage({data:[240,125,70,83,21,99,12,0,0,0,247]});
oldPulse();
assert.equal(sent,2,"old session cannot send requests even when the same port returns");
assert.equal(stats.textContent,"Waiting for FM-1 load");
send(16,1,0);send(17,8,1,1,1,0);send(21,22,0,0,0,0);
assert.equal(stats.hidden,false);
assert.equal(stats.textContent,"FM-1 load 22% · Max reported 22% · Dropouts +0");

const replay = Uint8Array.of(240,125,70,83,16,1,0,247,
  240,125,70,83,17,8,1,1,1,0,247,240,125,70,83,18,0,...Buffer.from("Recorded kick"),247,
  240,125,70,83,21,111,77,0,0,0,247);
await nodes.get("file").change({target:{files:[{name:"bench.syx",arrayBuffer:async()=>replay.buffer}]}});
assert.equal(stats.textContent,"FM-1 load 22% · Max reported 22% · Dropouts +0");
assert(labels.includes("Recorded kick"));
labels.length=0;
send(18,0,...Buffer.from("Live kick"));
output.state="disconnected";output.onstatechange();
assert.equal(connect.hidden,false,"losing only the request port also retires the display link");
assert.equal(stats.hidden,true);
assert.equal(timers.size,0);
nodes.get("song").click();nodes.get("song").click();
assert(labels.includes("Recorded kick")&&!labels.includes("Live kick"),"an open recording stays separate from live MIDI");

output.state="connected";failSend=true;
await connect.click();
assert.equal(connect.hidden,false,"a failed initial send can be retried");
assert.equal(timers.size,0);
assert.match(status.textContent,/closed output/);
failSend=false;
await connect.click();
assert.equal(timers.size,1);
failSend=true;
timers.values().next().value();
assert.equal(connect.hidden,false,"a failed keepalive makes Connect available");
assert.equal(timers.size,0);

// Ports can stay connected while the actual instrument display stream stops.
failSend=false;
const advanceTo=ms=>{clock=ms;for(const pulse of timers.values())pulse();};
await connect.click();
assert.match(status.textContent,/waiting/i,"an open port is not a live display");
send(17,8,1,1,1,0);send(21,88,1,0,0,0);
assert.equal(stats.textContent,"Waiting for FM-1 load","unconfirmed packets cannot look live");
advanceTo(7999);
assert.equal(connect.hidden,true);
advanceTo(8000);
assert.equal(connect.hidden,false,"no display handshake should offer reconnect");
assert.match(status.textContent,/No compatible/i);

await connect.click();
send(16,2,0);
assert.equal(connect.hidden,false,"unknown display version should offer reconnect");
assert.match(status.textContent,/unsupported/i);

await connect.click();
send(16,1,0);send(17,127,1,1,1,0);send(21,88,1,0,0,0);
assert.match(status.textContent,/waiting/i,"an unknown page cannot finish the handshake");
assert.equal(stats.textContent,"Waiting for FM-1 load");
send(17,17,1,1,2,0);send(21,34,5,0,0,0);
assert.match(status.textContent,/Connected/);
assert.match(stats.textContent,/34%/);
advanceTo(14000);
send(21,55,6,0,0,0); // actual display data renews a live feed
advanceTo(20000);
send(16,1,0);
assert.match(stats.textContent,/55%.*Dropouts \+1/,"a USB keepalive HELLO preserves live load history");
input.onmidimessage({data:[248]});
send(17,127,1,1,3,0);
assert.equal(connect.hidden,true);
advanceTo(21000);
assert.equal(connect.hidden,false,"music and unknown pages never renew a stale scene");
assert.match(status.textContent,/feed lost/i);
assert.equal(stats.hidden,true);
assert.equal(timers.size,0);
