// The real CircuitBuddy bridge (web/fm1-bridge.js connectBridge) on stdin/stdout,
// for the linked route tests (docs/LINKED_ROUTE_TESTS.md, #540). Each line in is
// {"port":"fm"|"rhythm","data":[...]}: a MIDI message arriving from that device.
// Each line out is {"port":...,"data":[...]} (the bridge sending to a device) or
// {"report":"..."}. Card file reads are the bridge's own too: web/rhythm-sample.js asks
// the Rhythm over its file SysEx, and the stand-in answers from a synthetic card (#592).
import {createInterface} from "node:readline";

const say=line=>process.stdout.write(JSON.stringify(line)+"\n");
// stdout carries the protocol only: the bridge's own logging goes to stderr.
for(const level of ["log","info","debug","warn"])console[level]=(...args)=>process.stderr.write(args.map(a=>typeof a==="string"?a:JSON.stringify(a)).join(" ")+"\n");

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
// Web Locks run one holder at a time, so the file readers take turns as in a browser.
let lockTail=Promise.resolve();
const request=(_,f)=>{const run=lockTail.then(()=>f());lockTail=run.catch(()=>{});return run;};
Object.defineProperty(globalThis,"navigator",{configurable:true,value:{requestMIDIAccess:async()=>access,locks:{request}}});

const {connectBridge}=await import("../../web/fm1-bridge.js");
// argv[3]: connectBridge options, as a page passes them (e.g. {"trackTwoPicker":true},
// which web/rhythm-samples.html sets unless ?track-two=off).
let kit;
await connectBridge(message=>say({report:String(message)}),undefined,undefined,k=>{kit=k;},undefined,JSON.parse(process.argv[3]||"{}"));
// The fixture's seed represents an owner who explicitly selected this saved
// project after checking the Rhythm. It is not proof supplied by localStorage.
const selected=JSON.parse(seed["circuitbuddy.rhythm.followProject"]||"null");
// The follow reads the card over SysEx, so it finishes after "ready": "followed"
// tells chain.py it has settled, so a test never taps before the bridge
// knows the project.
say({ready:true,following:!!selected});
if(selected)void kit.follow(selected.pack,selected.project).catch(e=>say({report:String(e.message)}))
  .finally(()=>say({followed:true}));
for await(const line of createInterface({input:process.stdin})){
  if(!line.trim())continue;
  const msg=JSON.parse(line);
  // {"storage":true}: report the bridge's localStorage, e.g. a saved drum layout (#571).
  if(msg.storage){say({storage:Object.fromEntries(store)});continue;}
  const {port:to,data}=msg;
  (to==="fm"?fmIn:crIn).dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
}
process.exit(0);
