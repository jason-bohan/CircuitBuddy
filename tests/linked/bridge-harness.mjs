// The real CircuitBuddy bridge (web/fm1-bridge.js connectBridge) on stdin/stdout,
// for the linked route tests (docs/LINKED_ROUTE_TESTS.md, #540). Each line in is
// {"port":"fm"|"rhythm","data":[...]}: a MIDI message arriving from that device.
// Each line out is {"port":...,"data":[...]} (the bridge sending to a device) or
// {"report":"..."}. Card file reads come from an optional fixture (argv[3]); the MIDI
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
// The card: argv[3] is an optional fixture {name, slots: [8 sample ids], volumes: [8 levels],
// samples: [{id, name, rate, pcm: [int16...]}]} for the followed project. Without one, an empty project.
const card=JSON.parse(process.argv[3]||"{}");
const project=new Uint8Array(0x29484);project.set(new TextEncoder().encode("RUSE"));
project.set(new TextEncoder().encode((card.name??"").slice(0,31)),16);
(card.slots??[]).forEach((id,i)=>{project[0x28cec+i]=id;});
(card.volumes??[]).forEach((v,i)=>{project[0x28d30+41*i]=v;});   // each track's saved level (0-127)
function wav({pcm,rate=44100}){
  const buf=new Uint8Array(44+pcm.length*2),v=new DataView(buf.buffer);
  for(const [at,tag] of [[0,"RIFF"],[8,"WAVEfmt "],[36,"data"]])buf.set(new TextEncoder().encode(tag),at);
  v.setUint32(4,buf.length-8,true);v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
  v.setUint32(24,rate,true);v.setUint32(28,rate*2,true);v.setUint16(32,2,true);v.setUint16(34,16,true);
  v.setUint32(40,pcm.length*2,true);pcm.forEach((x,i)=>v.setInt16(44+2*i,x,true));
  return buf;
}
const samples=new Map((card.samples??[]).map(s=>[s.id,s]));
const clips=await import("../../web/rhythm-sample.js");
mock.module("../../web/rhythm-sample.js",{exports:{...clips,
  rhythmDirectory:async()=>[...samples.values()].map(({id,name})=>({id,name})),
  fetchRhythmProject:async()=>project,
  fetchRhythmSample:async(_,pack,id)=>samples.has(id)?wav(samples.get(id)):new Uint8Array(44)}});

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
// argv[4]: connectBridge options, as a page passes them (e.g. {"trackTwoPicker":true},
// which web/rhythm-samples.html sets unless ?track-two=off).
await connectBridge(message=>say({report:String(message)}),undefined,undefined,undefined,undefined,JSON.parse(process.argv[4]||"{}"));
say({ready:true});
for await(const line of createInterface({input:process.stdin})){
  if(!line.trim())continue;
  const msg=JSON.parse(line);
  // {"storage":true}: report the bridge's localStorage, e.g. a saved drum layout (#571).
  if(msg.storage){say({storage:Object.fromEntries(store)});continue;}
  const {port:to,data}=msg;
  (to==="fm"?fmIn:crIn).dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
}
process.exit(0);
