// #927 Actual bridge route + SDK client; a synthetic MIDI pair holds the shipped module image.
import assert from "node:assert/strict";
import {test} from "node:test";
import {readFileSync} from "node:fs";
import {liveJacquard} from "../../web/jacquard-live.js";

const pre=[240,0,32,41,0,96],mod=readFileSync(new URL("../../rhythm-companion/02cbgrid.mod",import.meta.url));
const delay=ms=>new Promise(r=>setTimeout(r,ms));
const deferred=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve};};
const crc=bytes=>{let v=0xffffffff;for(const b of bytes){v^=b;for(let k=0;k<8;k++)v=(v>>>1)^((v&1)?0xedb88320:0);}return ~v>>>0;};
const job={slot:2,base:63,page:1,notes:[]};
// Deterministic FIFO lock, matching the bridge's single named file lock.
// Node's experimental Web Locks can keep another test's worker alive.
let lockTail=Promise.resolve();
Object.defineProperty(navigator,"locks",{value:{request(_name,fn){
  const next=lockTail.then(fn);lockTail=next.catch(()=>{});return next;
}}});
function rig(kind,point,trackTwoPlayback=false){
  const drafts=new Map();globalThis.localStorage={getItem:k=>drafts.get(k)??null,setItem:(k,v)=>drafts.set(k,v),removeItem:k=>drafts.delete(k)};
  const mem=new Uint8Array(0x4000),view=new DataView(mem.buffer);mem.set(mod,0x400);
  view.setUint32(0x3d0,0x3153514a,true);view.setUint32(0x3d4,5,true);
  mem.set([2,0,0,60,0,kind==="wts"?1:kind==="go"?3:2,0,30],0x3d8);
  view.setUint16(0x3e0,0x200,true);
  const listeners=new Set(),packets=[],reports=[],fm=[],confirmed=[],paused=deferred();
  let scope={pack:1,project:0},held=null,arm=kind!=="wts",stopped=false,restored=0;
  const deliver=body=>queueMicrotask(()=>{for(const f of listeners)f({data:Uint8Array.from([...pre,...body,247])});});
  const active=()=>{const a=new Array(13).fill(0);a[0]=stopped?0:3;a[11]=stopped?0:1;return a;};
  const input={state:"connected",addEventListener:(_,f)=>listeners.add(f),removeEventListener:(_,f)=>listeners.delete(f)};
  const output={state:"connected",send(data){
    if(data[0]!==240){packets.push([...data]);return;}
    const [cmd,...rest]=data.slice(6,-1);packets.push([cmd,...rest]);
    if(cmd===127)deliver([127,...active()]);
    else if(cmd===125){const addr=rest.slice(0,5),at=addr[3]<<7|addr[4],body=[125,...addr,...[...mem.slice(at,at+32)].flatMap(v=>[v>>4,v&15])];
      if(arm&&point==="read"&&at===0x3c0&&held===null){held=body;paused.resolve();}else deliver(body);
    }else if(cmd===4){stopped=true;const at=0x400+(rest[1]<<7|rest[2]),nib=rest.slice(3);
      for(let i=0;i<nib.length/2;i++)mem[at+i]=nib[2*i]<<4|nib[2*i+1];
      if(point==="write"&&held===null){held=[];paused.resolve();}
    }else if(cmd===5){const image=mem.slice(0x400,0x400+mod.length),expected=new DataView(image.buffer).getUint32(8,true);image.fill(0,8,12);
      assert.equal(crc(image),expected,"the staged image passes loader CRC");stopped=false;mem[0x3da]=2;
      const body=[127,...active()];if(point==="ack"&&held===null){held=body;paused.resolve();}else deliver(body);
    }else if(cmd===6&&rest[0]===0){deliver(stopped?[6,2,4,1,6,0,1,0]:[6,0,3,0,0,0,0,0]);}
  }};
  let pair={input,output};const live=liveJacquard({fm:{send:m=>fm.push(m)},ports:()=>pair,binding:()=>scope,report:m=>reports.push(m),lengthMode:()=>"grow",trackTwoPlayback,
    slots:{primarySnapshotFor:()=>({type:2,patch:[32,1,70]})}});
  return {live,packets,reports,fm,confirmed,drafts,paused,
    go:()=>live.jumpCR(job,()=>confirmed.push(true)),kit:v=>live.receiveFM([175,117,v+10]),
    holdNow(){arm=true;},
    async wts(){live.receiveCR([175,119,9]);await delay(20);live.receiveFM([175,117,1]);await delay(20);
      live.receiveCR([250]);live.receiveCR([248]);live.receiveFM([158,62,90]);for(let i=0;i<10;i++)live.receiveCR([248]);live.receiveFM([142,62,0]);arm=true;live.receiveFM([175,117,1]);},
    edge(type){if(type==="queued"||type==="applied")live.receiveCR([207,type==="queued"?70:6]);
      if(type==="disconnect"){live.invalidate();pair={};}scope=type==="refollow"?{pack:1,project:0}:null;},
    reconnect(){scope={pack:1,project:6};pair={input,output};},
    release(){if(held?.length)deliver(held);held=[];},
    ownerRecover(){assert(stopped);mem.set(mod,0x400);stopped=false;restored++;},
    close(){live.stop();},get restored(){return restored;}};
}
const sdkMutations=packets=>packets.filter(p=>[4,5,6,250].includes(p[0]));
for(const [kind,point,edge] of [["go","read","queued"],["kit","read","queued"],["wts","read","queued"],
  ["go","read","applied"],["go","read","refollow"],["go","read","disconnect"],["go","write","queued"],["go","write","disconnect"],["kit","ack","queued"]]){
  test(`${kind} ${point} retired on ${edge}`,async()=>{
    const r=rig(kind,point);let pending;
    try{
      if(kind==="go")pending=r.go();else if(kind==="wts")await r.wts();else r.kit(point==="ack"?6:1);
      await r.paused.promise;const since=r.packets.length;r.edge(edge);r.release();
      if(pending)await pending;else await delay(250);
      const mutations=sdkMutations(r.packets.slice(since));
      if(point==="write"&&edge!=="disconnect"){
        assert.deepEqual(mutations,[[6,0]],"only safe picker open on same pair");r.ownerRecover();assert.equal(r.restored,1);
      }else assert.deepEqual(mutations,[],"stale writes, restart or deferred Start must not escape");
      assert.equal(r.confirmed.length,0);assert(!r.reports.some(m=>m.includes("Bar 1 is on track 7")));
      if(kind==="wts")assert.ok(r.drafts.has("CircuitBuddy.Jacquard.1.0"),"old draft retained");
      if(kind==="go"&&edge!=="disconnect"){
        r.reconnect();await r.go();assert.equal(r.confirmed.length,1,"a fresh confirmed project still works");
      }
    }finally{r.close();}
  });
}
test("old Go CR waiting for the file lock never reaches the Rhythm",async()=>{
  const r=rig("go","lock"),held=deferred(),release=deferred();
  const lock=navigator.locks.request("circuitbuddy-rhythm-files",async()=>{held.resolve();await release.promise;});
  await held.promise;try{const pending=r.go();await delay(10);r.edge("queued");release.resolve();await lock;await pending;
    assert.deepEqual(sdkMutations(r.packets),[]);assert.equal(r.confirmed.length,0);
  }finally{release.resolve();r.close();}
});
test("unknown project parks new edits but permits a deliberate transport command",async()=>{
  const r=rig("kit","none");try{
    r.edge("queued");await r.go();r.kit(1);await delay(30);
    assert.deepEqual(sdkMutations(r.packets),[]);
    r.kit(2);await delay(30);assert.ok(r.packets.some(m=>m[0]===250));
    assert(!r.packets.some(m=>[4,5,6].includes(m[0])));
  }finally{r.close();}
});
test("a new project request survives an older queued Go CR refusal",async()=>{
  const r=rig("go","read");try{
    const old=r.go();await r.paused.promise;r.edge("queued");r.reconnect();const fresh=r.go();r.release();
    await old;await fresh;assert.equal(r.confirmed.length,1);assert.equal(r.packets.filter(m=>m[0]===5).length,1);
  }finally{r.close();}
});

test("new project WTS status waits until the old correlated read drains",async()=>{
  const r=rig("wts","read");try{
    r.holdNow();r.live.receiveCR([175,119,9]);await r.paused.promise;
    const since=r.packets.length;r.edge("queued");r.reconnect();r.live.receiveCR([175,119,9]);
    await delay(30);assert.equal(r.packets.length,since,"no same-address read may overlap the old pending reply");
    r.release();await delay(50);
    assert.ok(r.packets.slice(since).some(m=>m[0]===125&&m[4]===7&&m[5]===64),"fresh WTS preflight ran");
    assert.deepEqual(sdkMutations(r.packets.slice(since)),[]);
  }finally{r.close();}
});

test("Track 2 transition holding the file lock does not deadlock on queued WTS preparation",async()=>{
  const r=rig("wts","none",true);try{
    const first=await navigator.locks.request("circuitbuddy-rhythm-files",async()=>{
      r.live.receiveCR([175,119,9]);r.live.receiveCR([252]);
      return r.live.trackTwoSnapshot();
    });
    assert.equal(first,null,"preparation queued behind the transition cannot be awaited");
    await delay(40);
    const second=await navigator.locks.request("circuitbuddy-rhythm-files",()=>r.live.trackTwoSnapshot());
    assert.ok(second instanceof Uint8Array,"a fresh transition can inspect the prepared WTS project");
  }finally{r.close();}
});
