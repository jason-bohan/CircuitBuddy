// The real CircuitBuddy bridge (web/fm1-bridge.js connectBridge) on stdin/stdout,
// for the linked route tests (docs/LINKED_ROUTE_TESTS.md, #540). Each line in is
// {"port":"fm"|"rhythm","data":[...]}: a MIDI message arriving from that device.
// Each line out is {"port":...,"data":[...]} (the bridge sending to a device) or
// {"report":"..."}. Card file reads are stubbed with an empty project; the MIDI
// routes are the bridge's own.
import {spawnSync} from "node:child_process";
import {mock} from "node:test";
import {createInterface} from "node:readline";
import {fileURLToPath} from "node:url";

if(typeof mock.module!=="function"){
  const run=spawnSync(process.execPath,["--experimental-test-module-mocks","--no-warnings",fileURLToPath(import.meta.url),...process.argv.slice(2)],{stdio:"inherit"});
  process.exit(run.status??1);
}
const say=line=>process.stdout.write(JSON.stringify(line)+"\n");
// stdout carries the protocol only: the bridge's own logging goes to stderr.
for(const level of ["log","info","debug","warn"])console[level]=(...args)=>process.stderr.write(args.map(a=>typeof a==="string"?a:JSON.stringify(a)).join(" ")+"\n");
const project=new Uint8Array(0x29484);project.set(new TextEncoder().encode("RUSE"));
const clips=await import("../../web/rhythm-sample.js");
mock.module("../../web/rhythm-sample.js",{exports:{...clips,
  rhythmDirectory:async()=>[],fetchRhythmProject:async()=>project,fetchRhythmSample:async()=>new Uint8Array(44)}});

const seed=JSON.parse(process.argv[2]||"{}");
const store=new Map(Object.entries(seed));
globalThis.localStorage={getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,String(v)),removeItem:k=>store.delete(k)};
globalThis.BroadcastChannel=class{postMessage(){}close(){}};
globalThis.OfflineAudioContext=class{
  createBufferSource(){return{connect(){},start(){}};}
  createBuffer(c,frames){const d=new Float32Array(frames);return(this.buffer={getChannelData:()=>d});}
  async startRendering(){return this.buffer;}
};
const port=(name,kind)=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{},
  send:d=>say({port:kind,data:Array.from(d)})});
const fmIn=port("CircuitBuddy FM-1","fm"),fmOut=port("CircuitBuddy FM-1","fm");
const crIn=port("Circuit Rhythm","rhythm"),crOut=port("Circuit Rhythm","rhythm");
const access=Object.assign(new EventTarget(),{inputs:new Map([["fm",fmIn],["cr",crIn]]),outputs:new Map([["fm",fmOut],["cr",crOut]])});
Object.defineProperty(globalThis,"navigator",{configurable:true,value:{requestMIDIAccess:async()=>access,locks:{request:(_,f)=>f()}}});

const {connectBridge}=await import("../../web/fm1-bridge.js");
await connectBridge(message=>say({report:String(message)}));
say({ready:true});
for await(const line of createInterface({input:process.stdin})){
  if(!line.trim())continue;
  const {port:to,data}=JSON.parse(line);
  (to==="fm"?fmIn:crIn).dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
}
process.exit(0);
