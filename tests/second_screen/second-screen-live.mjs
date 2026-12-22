import assert from "node:assert/strict";
import {readFileSync} from "node:fs";

const nodes=new Map(), labels=[], positions=[], rects=[];
let lastTransform=null;
const canvas=new Proxy({
  fillText(value,x,y){labels.push(value);positions.push([value,x,y,this.textAlign]);},
  roundRect(x,y,w,h,r){rects.push([x,y,w,h,r,this.fillStyle]);},
  setTransform(...m){lastTransform=m;},
  measureText(value){return {width:value.length*8};}
},{get(target,key){return target[key] ?? (()=>{});}});
globalThis.document={fonts:{ready:Promise.resolve()},getElementById(id){
  if(!nodes.has(id))nodes.set(id,{getContext:()=>canvas,clientWidth:844,clientHeight:390,dataset:{},
    addEventListener(type,handler){this[type]=handler;},setAttribute(){}});
  return nodes.get(id);
}};
globalThis.requestAnimationFrame=callback=>callback();
globalThis.devicePixelRatio=1;
let windowResize=()=>{};
globalThis.addEventListener=(type,fn)=>{if(type==="resize")windowResize=fn;};
const motionState={matches:false,listeners:[]};
globalThis.matchMedia=query=>query==="(prefers-reduced-motion: reduce)"
  ?{get matches(){return motionState.matches;},addEventListener(t,fn){if(t==="change")motionState.listeners.push(fn);}}
  :{matches:false,addEventListener(){}};
let resizeObserverCb=null, observedNode=null;
globalThis.ResizeObserver=class{constructor(cb){resizeObserverCb=cb;}observe(node){observedNode=node;}};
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
const {prefersReducedMotion, hooks} = await import("../../web/second-screen.js");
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
send(21,46,5,0,0,0,1,0,0,0,0,0,0);
assert.match(stats.textContent,/Rhythm WAV read in progress/);
send(21,46,5,0,0,0,2,39,7,0,0,3,0);
assert.match(stats.textContent,/Rhythm WAV 935 ms · FM-1 render misses \+3/);
send(21,46,5,0,0,0,2,127,127,127,127,127,127);
assert.match(stats.textContent,/Rhythm WAV ≥268435455 ms · FM-1 render misses ≥16383/);
send(21,46,5,0,0,0,7,0,0,0,0,0,0); // invalid optional timing cannot retain old evidence
assert.equal(stats.textContent,"FM-1 load 46% · Max reported 82% · Dropouts +3");
send(21,46,5,0,0,0,3,0,0,0,0,0,0);
assert.match(stats.textContent,/Rhythm WAV read incomplete/);
assert.doesNotMatch(stats.textContent,/935 ms/);
send(21,46,5,0,0,0,2,39,7,0,0,3,0);
send(21,46,5,0,0,0); // older firmware/session doesn't falsely retain timing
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

// Design Upgrade #2: time grid, readable ms values at active trim/loop flags,
// zoom past one flag (offscreen vs edge), closely spaced labels, and moving cursor.
const u14 = v => [v & 127, v >> 7];
const sx = (cmd, ...p) => Uint8Array.of(0xF0, 0x7D, 0x46, 0x53, cmd, ...p, 0xF7);
const replayStream = async (...msgs) => {
  labels.length = 0; positions.length = 0; rects.length = 0;
  const bytes = Uint8Array.from(msgs.flatMap(m => [...m]));
  await nodes.get("file").change({target:{files:[{name:"sample-474.syx",arrayBuffer:async()=>bytes.buffer}]}});
};
const sampleBase = (trim, loop, active, view = [0, 16383], cursor = 0x3FFF, fine = 0) => [
  sx(0x10, 1, 0), sx(0x11, 8, 3, 1, 10, 0),
  sx(0x12, 0, ...Buffer.from("10_LO-FI TOM MID.WAV")),
  sx(0x24, ...u14(view[0]), ...u14(view[1])),
  sx(0x20, ...u14(trim[0]), ...u14(trim[1]), ...u14(loop[0]), ...u14(loop[1]), active | (fine << 1), ...u14(474)),
  sx(0x13, 1, 38, ...u14(71), 2, 70, ...u14(260)),
  ...(cursor !== 0x3FFF ? [sx(0x22, ...u14(cursor))] : [])
];

// 1. 474 ms file with Loop flags at 71 ms and 260 ms, 50 ms grid, and moving cursor
await replayStream(...sampleBase([0, 14089], [2454, 8986], 1, [0, 16383], 5079));
for (const tick of ["50", "100", "150", "200", "250", "300", "350", "400", "450"]) {
  assert(positions.some(([t, , y]) => t === tick && y === 248), `expected 50 ms grid label ${tick}`);
}
const loopInLabel = positions.find(([t, , y]) => t === "71 ms" && y === 149);
const loopOutLabel = positions.find(([t, , y]) => t === "260 ms" && y === 149);
assert(loopInLabel && loopOutLabel, "Loop flags show 71 ms and 260 ms pills");
assert(loopInLabel[1] < loopOutLabel[1], "Loop In label sits to the left of Loop Out label");
const cursorRect1 = rects.find(([, y, w, h]) => y === 80 && w === 2 && h === 180);
assert(cursorRect1, "moving cursor renders inside the waveform stage");

await replayStream(...sampleBase([0, 14089], [2454, 8986], 1, [0, 16383], 7500));
const cursorRect2 = rects.find(([, y, w, h]) => y === 80 && w === 2 && h === 180);
assert(cursorRect2 && cursorRect2[0] > cursorRect1[0], "moving cursor advances right with position");

// 2. Active Trim pair shows ms values clear of ZOOM and FINE
await replayStream(...sampleBase([2454, 8986], [4000, 7000], 0, [0, 16383], 0x3FFF, 1));
assert(positions.some(([t, , y]) => t === "71 ms" && y === 109), "Trim In shows 71 ms clear of ZOOM/FINE");
assert(positions.some(([t, , y]) => t === "260 ms" && y === 109), "Trim Out shows 260 ms clear of ZOOM/FINE");

// 3. Zooming past one flag: offscreen endpoint vs actual edit point at the edge
await replayStream(...sampleBase([0, 14089], [2454, 8986], 1, [4000, 12000]));
assert(!rects.some(([x, y, w, h]) => x === 56 && y === 142 && w === 3 && h === 114),
  "offscreen left loop endpoint must not draw a flag pole at x=56");
const offLeftLabel = positions.find(([t, , y]) => t === "71 ms" && y === 149);
assert(offLeftLabel && offLeftLabel[1] === 77, "offscreen left endpoint shows arrow + 71 ms pill at left edge");
assert(positions.some(([t, , y]) => t === "260 ms" && y === 149), "onscreen 260 ms flag remains visible");

await replayStream(...sampleBase([0, 14089], [4000, 8986], 1, [4000, 12000]));
assert(rects.some(([x, y, w, h]) => x === 56 && y === 142 && w === 3 && h === 114),
  "actual edit point at left edge (m === from) draws the flag pole at x=56");
const edgeLeftLabel = positions.find(([t, , y]) => t === "116 ms" && y === 149);
assert(edgeLeftLabel && edgeLeftLabel[1] === 65, "edge edit point pill has no offscreen arrow offset");

await replayStream(...sampleBase([0, 14089], [2454, 8986], 1, [1000, 7000]));
assert(!rects.some(([x, y, w, h]) => x === 786 && y === 142 && w === 3 && h === 114),
  "offscreen right loop endpoint must not draw a flag pole at right edge");
assert(positions.some(([t, x, y]) => t === "260 ms" && y === 149 && x > 700),
  "offscreen right endpoint shows 260 ms pill at right edge");

// 4. Closely spaced labels stay legible (flip outward, or stagger vertically near edges)
await replayStream(...sampleBase([0, 14089], [6913, 7259], 1));
const closeA = positions.find(([t, , y]) => t === "200 ms" && y === 149);
const closeB = positions.find(([t, , y]) => t === "210 ms" && y === 149);
assert(closeA && closeB && closeA[1] + closeA[0].length * 8 + 10 <= closeB[1],
  "closely spaced 200 ms and 210 ms pills flip outward without overlapping");

await replayStream(...sampleBase([0, 14089], [173, 415], 1));
const edgeCloseA = positions.find(([t, , y]) => t === "5 ms" && y === 149);
const edgeCloseB = positions.find(([t, , y]) => t === "12 ms" && y === 173);
assert(edgeCloseA && edgeCloseB, "closely spaced edge labels (5 ms, 12 ms) stagger vertically");

// 5. Reduced-motion support and responsive phone/desktop sizing
const screenNode = nodes.get("screen");
assert.equal(prefersReducedMotion(), false);
assert.equal(screenNode.dataset.reducedMotion, "false");
labels.length = 0;
motionState.matches = true;
for (const fn of motionState.listeners) fn();
assert.equal(prefersReducedMotion(), true);
assert.equal(screenNode.dataset.reducedMotion, "true");
assert(labels.length > 0, "reduced-motion change triggers a redraw");

assert.equal(observedNode, screenNode, "ResizeObserver watches the second-screen canvas");
screenNode.clientWidth = 390; screenNode.clientHeight = 664;
resizeObserverCb();
assert.equal(screenNode.width, 390);
assert.equal(screenNode.height, 664);
assert(Math.abs(lastTransform[0] - 390 / 844) < 1e-6, "phone portrait scales width to fit");
assert(lastTransform[5] > 0, "phone portrait centers vertically");

screenNode.clientWidth = 1440; screenNode.clientHeight = 900;
windowResize();
assert.equal(screenNode.width, 1440);
assert.equal(screenNode.height, 900);
assert(Math.abs(lastTransform[0] - 1440 / 844) < 1e-6, "desktop viewport scales to fit");

screenNode.clientWidth = 0; screenNode.clientHeight = 0;
resizeObserverCb();
assert.equal(screenNode.width, 1440, "collapsed 0x0 viewport skips resize");

screenNode.clientWidth = 844; screenNode.clientHeight = 390;
resizeObserverCb();
assert.deepEqual(lastTransform, [1, 0, 0, 1, 0, 0], "native 844x390 restores 1:1 transform");

const html = readFileSync(new URL("../../web/second-screen.html", import.meta.url), "utf8");
assert.match(html, /viewport-fit=cover/);
assert.match(html, /100dvh/);
assert.match(html, /safe-area-inset-bottom/);
assert.match(html, /@media\s*\(max-width:\s*640px\)/);
assert.match(html, /@media\s*\(max-height:\s*460px\)/);
assert.match(html, /@media\s*\(min-width:\s*1024px\)/);
assert.match(html, /@media\s*\(prefers-reduced-motion:\s*reduce\)/);
assert.match(html, /transition:\s*none/);

// 6. Packet receipt, main-thread decode, draw, and firstDraw timing hooks
const timings = [];
const prevTiming = hooks.timing, prevOnTime = hooks.onTime;
hooks.timing = true;
hooks.onTime = (what, ms) => timings.push([what, ms]);
nodes.get("follow").click();
await connect.click();
clock = 25000;
input.onmidimessage({data: [240, 125, 70, 83, 16, 1, 0, 247], timeStamp: 24995});
input.onmidimessage({data: [240, 125, 70, 83, 17, 11, 1, 1, 1, 0, 247], timeStamp: 24998});
assert.deepEqual(timings.filter(([w]) => w === "receipt").map(([, ms]) => ms), [5, 2],
  "receipt timing measures now - e.timeStamp");
assert.equal(timings.filter(([w]) => w === "decode").length, 2, "decode timing fires for each packet");
assert.ok(timings.some(([w, ms]) => w === "draw" && Number.isFinite(ms) && ms >= 0), "draw timing fires");
assert.ok(timings.some(([w, ms]) => w === "firstDraw" && Number.isFinite(ms) && ms >= 0), "firstDraw timing fires");
timings.length = 0;
input.onmidimessage({data: [240, 125, 70, 83, 18, 0, 65, 247]});
assert.equal(timings.filter(([w]) => w === "receipt").length, 0, "missing e.timeStamp does not emit NaN receipt");
assert.ok(timings.every(([, ms]) => Number.isFinite(ms) && ms >= 0), "all emitted timings are finite");
hooks.timing = prevTiming;
hooks.onTime = prevOnTime;

// Queue the actual frame boundary to separate receipt from render work.
const pendingFrames = [];
const previousRAF = globalThis.requestAnimationFrame;
globalThis.requestAnimationFrame = cb => pendingFrames.push(cb);
const flushFrame = () => pendingFrames.splice(0).forEach(cb => cb(clock));
hooks.timing = true;
hooks.onTime = (what, ms) => timings.push([what, ms]);
const firstDraw = () => timings.filter(([name]) => name === "firstDraw").map(([, ms]) => ms);
input.state = "disconnected";
input.onstatechange();
input.state = "connected";
await connect.click();
flushFrame();

timings.length = 0;
clock = 26000;
send(16, 1, 0); // HELLO does not produce a drawable scene.
clock = 26016;
flushFrame();
assert.deepEqual(firstDraw(), []);
clock = 26900;
send(17, 8, 1, 1, 1, 0);
clock = 26907;
send(18, 0, 75, 105, 116);
assert.equal(pendingFrames.length, 1, "live updates coalesce into one paint");
clock = 26916;
flushFrame();
assert.deepEqual(firstDraw(), [16], "first draw excludes the pre-PAGE handshake");

timings.length = 0;
nodes.get("mixer").click();
clock = 27000;
send(18, 0, 65);
for (const hiddenAt of [29000, 31000, 33000, 35000]) {
  clock = hiddenAt;
  send(18, 0, 65, 98);
  flushFrame();
}
clock = 37000;
flushFrame();
assert.deepEqual(firstDraw(), [], "Mixer has no native scene to measure");
nodes.get("mixer").click();
clock = 37016;
flushFrame();
assert.deepEqual(firstDraw(), [], "returning to the canvas does not time hidden MIDI");
clock = 37020;
send(18, 0, 66);
clock = 37028;
flushFrame();
assert.deepEqual(firstDraw(), [8], "visible updates resume normal measurement");

timings.length = 0;
clock = 37100;
send(18, 0, 67);
nodes.get("follow").click();
clock = 37116;
flushFrame();
assert.deepEqual(firstDraw(), [], "pinning cancels a queued live timing sample");
hooks.timing = prevTiming;
hooks.onTime = prevOnTime;
globalThis.requestAnimationFrame = previousRAF;
