import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test, {mock} from "node:test";
import * as files from "../../web/rhythm-sample.js";

let rows=Array.from({length:128},(_,i)=>({id:127-i,name:"Sample "+i})),reads=0;
let audioReads=0;
const frames=8192,wav=Buffer.alloc(44+2*frames);
wav.write("RIFF");wav.writeUInt32LE(wav.length-8,4);wav.write("WAVEfmt ",8);
wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);
wav.writeUInt32LE(8000,24);wav.writeUInt32LE(16000,28);wav.writeUInt16LE(2,32);wav.writeUInt16LE(16,34);
wav.write("data",36);wav.writeUInt32LE(2*frames,40);wav.writeInt16LE(32767,wav.length-2);
let cardWave=wav;
const writes=[];
const project=new Uint8Array(0x29484);
project.set(Buffer.from("RUSE"));
globalThis.OfflineAudioContext=class {
  constructor(_,outputFrames){this.outputFrames=outputFrames;}
  createBufferSource(){return {connect(){},start(){}};}
  createBuffer(_,n){const pcm=new Float32Array(n);return this.buffer={getChannelData:()=>pcm};}
  async startRendering(){
    const input=this.buffer.getChannelData(0);
    const rendered=Float32Array.from({length:this.outputFrames},
      (_,i)=>input[Math.floor(i*input.length/this.outputFrames)]);
    return {getChannelData:()=>rendered};
  }
};
mock.module("../../web/rhythm-sample.js",{exports:{...files,
  fetchRhythmProject:async()=>project,
  saveRhythmTake:async(_access,pack,_name,bytes)=>{
    writes.push({pack,bytes});return {id:12,name:"12_Cut.wav"};
  },
  fetchRhythmSample:async()=>{audioReads++;return cardWave;},rhythmDirectory:async()=>{
  reads++;return rows.slice();
}}});
const {connectBridge}=await import("../../web/fm1-bridge.js");
const header=[240,125,67,66];
const input=Object.assign(new EventTarget(),{name:"CircuitBuddy FM-1",state:"connected",open:async()=>{}});
const receive=data=>input.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
const sent=[];
let done,holdCompletion;
const output={...input,send(data){
  sent.push(data);
  if([32,33,34,35,36,37].includes(data[4])){
    queueMicrotask(()=>{
      const ack=()=>{
        receive([...header,17,...data.slice(5,9),247]);
        if(data[4]===35)done();
      };
      if(data[4]===35 && holdCompletion)holdCompletion(data,ack);
      else ack();
    });
  }
}};
const access=Object.assign(new EventTarget(),{inputs:[input],outputs:[output]});
navigator.requestMIDIAccess=async()=>access;
globalThis.localStorage={getItem:()=>null,setItem(){}};
let kit;
const disconnect=await connectBridge(()=>{},undefined,undefined,k=>{kit=k;});
assert(sent.some(packet=>packet.join()===[...header,5,1,1,1,1,1,1,1,247].join()));
let token=0;
async function browse(kind,...options){
  const start=sent.length;
  await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>reject(Error("Missing directory completion")),2000);
    done=()=>{clearTimeout(timer);resolve();};
    receive([...header,16,++token,0,kind,3,0,...options,247]);
  });
  return sent.slice(start);
}
const ids=packets=>packets.filter(p=>p[4]===32).map(p=>p[9]);
let packets=await browse(1,1,0);
assert.deepEqual(packets[0].slice(9,-1),[0,1,0]);assert.equal(ids(packets).length,16);
rows=rows.slice(0,20);
packets=await browse(1,2,7);
assert.deepEqual(ids(packets),Array.from({length:16},(_,i)=>15-i));assert.equal(reads,1);
packets=await browse(1,1,7); // fresh visit after directory shrinks
assert.deepEqual(packets[0].slice(9,-1),[20,0,1]);assert.deepEqual(ids(packets),[111,110,109,108]);
rows=[];packets=await browse(0,1,0);
assert.deepEqual(packets.map(p=>p[4]),[37,35]);assert.deepEqual(packets[0].slice(9,-1),[0,0,0]);
rows=Array.from({length:23},(_,i)=>({id:i,name:"Legacy "+i}));
packets=await browse(1,1);assert.equal(ids(packets).length,23);assert.equal(packets[0][4],32);
await browse(6,1);
const range=[token,0,3,0,0,126,127,127]; // tail, up to EOF
receive([...header,90,...range,247]);
const refined=sent.at(-1);
assert.deepEqual(refined.slice(0,13),[...header,91,...range]);
assert.equal(refined.length,214);
assert.deepEqual(refined.slice(-3),[64,127,247]);
assert(refined.slice(13,-3).every(v=>v===64));
// One visible frame is repeated across all columns, including the last.
receive([...header,90,token,0,3,0,126,127,127,127,247]);
assert(sent.at(-1).slice(13,-1).every(v=>v===127));
const before=sent.length;
receive([...header,90,token-1,...range.slice(1),247]);
receive([...header,90,token,0,3,1,...range.slice(4),247]);
receive([...header,90,token,0,3,0,0,0,0,0,247]);
assert.equal(sent.length,before);
assert.equal(audioReads,1);

// Exercise Save through the real MIDI handler and kit, with an in-memory card.
const cr=Object.assign(new EventTarget(),{name:"Circuit Rhythm",state:"connected",open:async()=>{}});
const settings=Uint8Array.from([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7,0,0,0,0,0,0,0,0,0,0,3,247]);
const controls=[];
access.inputs.push(cr);
access.outputs.push({name:cr.name,state:"connected",send(d){
  if(d[0]===240)cr.dispatchEvent(new MessageEvent("midimessage",{data:settings}));
  else controls.push(d);
}});
access.dispatchEvent(new Event("statechange"));
const settle=()=>new Promise(resolve=>setImmediate(resolve));
await settle();
rows=[{id:0,name:"Hit.wav"}];
await kit.follow(3,5,0);
await settle();
await browse(6,1);
const oldToken=token;
// Replace the bytes under the same pack/slot/name. Refollow that project, as after an SD edit.
cardWave=Buffer.from(wav);
cardWave.writeUInt32LE(48000,24);cardWave.writeUInt32LE(96000,28);
cardWave.writeInt16LE(-12000,44+2*200);cardWave.writeInt16LE(18000,44+2*6400);
await kit.follow(3,5,0);
await settle();
function crop(t){
  receive([...header,69,t,0,3,0,0,1,0,64,127,127,247]);  // second half onto pad 2
}
async function expectCropRefused(t,count){
  const start=sent.length;
  crop(t);await settle();
  assert.equal(writes.length,count);
  const error=sent.slice(start).find(p=>p[4]===70 && p[5]===t && p[6]===0);
  assert(error && error.length>8,"return the reason on the requesting editor token");
}
let completion;
const waiting=new Promise(resolve=>{
  holdCompletion=(message,ack)=>{completion=ack;resolve(message);};
});
const fetching=browse(6,1);
const end=await waiting;
const newToken=token,heard=Buffer.from(cardWave);
receive([...header,17,oldToken,0,...end.slice(7,9),247]); // prior token, same end sequence
await expectCropRefused(newToken,0);
holdCompletion=undefined;completion();
const editorPackets=await fetching;await settle();
const audition=editorPackets.filter(m=>m[4]===34).flatMap(m=>m.slice(9,-1));
function sampleAt(index){
  const i=index*3,bits=audition[i]+(audition[i+1]<<7)+(audition[i+2]<<14);
  return bits>=32768?bits-65536:bits;
}
assert.equal(audition.length,frames/2*3);  // 48 kHz source, 24 kHz audition
assert.equal(sampleAt(100),-12000);
assert.equal(sampleAt(3200),18000);
await expectCropRefused(oldToken,0);
assert.equal(controls.length,0);
// The file-service cache can be reused by other jobs before the performer presses Save.
await kit.sourceWave(3,1);
cardWave=Buffer.from(heard);cardWave.writeInt16LE(1000,44+2*6400);
const readsBeforeSave=audioReads;
crop(newToken);await settle();
assert.equal(writes.length,1);
assert.equal(writes[0].pack,3);
assert.deepEqual(Buffer.from(writes[0].bytes.slice(44)),heard.subarray(44+2*Math.floor(frames*8192/16383)));
assert.equal(audioReads,readsBeforeSave,"Save crops the exact source of the editor audition");
assert.deepEqual(controls,[[177,8,12],[177,22,0],[177,86,0],[177,23,127],[177,87,127]]);
await browse(1,1);
await expectCropRefused(newToken,1);
await browse(6,1);await settle();
await kit.follow(3,6,0);await settle();
await expectCropRefused(token,1);  // same pack and slot in another project
// Incoming CC 123 (All Notes Off) triggers immediate MIDI Panic output.
const beforePanic=sent.length;
receive([0xb0,123,0]);
assert(sent.slice(beforePanic).some(m=>m[0]===0xbe && m[1]===123 && m[2]===0));
disconnect();
console.log("Bridge directory paging, zoom ranges and editor-bound crop saves passed.");

test("app-nav cross-links are consistent across Play and USB Bridge pages",()=>{
  const indexHtml=readFileSync(new URL("../../web/index.html",import.meta.url),"utf8");
  const samplesHtml=readFileSync(new URL("../../web/rhythm-samples.html",import.meta.url),"utf8");
  for(const [name,html,currentLabel] of [
    ["web/index.html",indexHtml,"Play"],
    ["web/rhythm-samples.html",samplesHtml,"USB Bridge"],
  ]){
    const navMatch=html.match(/<nav class="app-nav" aria-label="CircuitBuddy apps">([\s\S]*?)<\/nav>/);
    assert(navMatch,`${name} should include .app-nav`);
    const nav=navMatch[1];
    assert(nav.includes(`<strong aria-current="page">${currentLabel}</strong>`),`${name} should mark ${currentLabel} as current`);
    for(const label of ["Play","USB Bridge","Extended Mixer","Second Screen","Explore Designs"]){
      assert(nav.includes(label),`${name} .app-nav should include ${label}`);
    }
    assert(nav.includes('href="mixer.html"'),`${name} should link to Extended Mixer`);
    assert(nav.includes('href="second-screen.html"'),`${name} should link to Second Screen`);
    assert(nav.includes('id="designPlayground"'),`${name} should include designPlayground link`);
    assert(html.includes("../design/playground/"),`${name} should rewrite Explore Designs when served under /web/`);
  }
});

test("rhythm-samples.html exposes waiting, wrong-device, disconnected, and retry helpers",()=>{
  const html=readFileSync(new URL("../../web/rhythm-samples.html",import.meta.url),"utf8")+readFileSync(new URL("../../web/rhythm-samples-page.js",import.meta.url),"utf8");
  assert(html.includes('id="connectionBadge"'),"connectionBadge element should exist");
  assert(html.includes('id="retryConnection"'),"retryConnection button should exist");
  const helperSlice=html.match(/const CONNECTION_LABELS=[\s\S]*?retryConnection\.onclick=[\s\S]*?\};/)?.[0];
  assert(helperSlice,"connection recovery helpers should be defined in web/rhythm-samples-page.js");
  const connectionBadge={dataset:{},textContent:""};
  const status={textContent:""};
  const retryConnection={hidden:true,onclick:null};
  let bridgeClicks=0,browseClicks=0;
  const bridge={click:()=>{bridgeClicks++;}};
  const browse={click:()=>{browseClicks++;}};
  const fn=new Function("connectionBadge","status","retryConnection","bridge","browse","navigator",
    `${helperSlice}\nreturn {setConnectionState,describeBridgeWaiting,classifyConnectionError};`);
  const {setConnectionState,describeBridgeWaiting,classifyConnectionError}=
    fn(connectionBadge,status,retryConnection,bridge,browse,{requestMIDIAccess:async()=>({})});

  assert.match(describeBridgeWaiting("bridge"),/Waiting for FM-1 bridge/i);
  assert.match(describeBridgeWaiting("browse"),/Waiting for Circuit Rhythm/i);

  const wrongFm=classifyConnectionError(new Error("Connect an FM-1 running CircuitBuddy, then retry."),{target:"bridge",portNames:["Circuit Rhythm"]});
  assert.equal(wrongFm.state,"wrong-device");
  assert.equal(wrongFm.retryable,true);
  assert.match(wrongFm.message,/CircuitBuddy FM-1/);
  assert.match(wrongFm.message,/saw: Circuit Rhythm/);

  const wrongRhythm=classifyConnectionError(new Error("Connect the Circuit Rhythm by USB."),{target:"browse",portNames:[]});
  assert.equal(wrongRhythm.state,"wrong-device");
  assert.match(wrongRhythm.message,/Circuit Rhythm/);
  assert.match(wrongRhythm.message,/no MIDI devices found/);

  const denied=classifyConnectionError(Object.assign(new Error("Permission denied"),{name:"NotAllowedError"}));
  assert.equal(denied.state,"disconnected");
  assert.equal(denied.retryable,true);
  assert.match(denied.message,/MIDI permission blocked/i);

  setConnectionState(wrongFm.state,wrongFm.message,{retryAction:"bridge"});
  assert.equal(connectionBadge.dataset.state,"wrong-device");
  assert.equal(connectionBadge.textContent,"Wrong device");
  assert.equal(retryConnection.hidden,false);
  retryConnection.onclick();
  assert.equal(bridgeClicks,1);

  setConnectionState("disconnected","Bridge disconnected.",{retryAction:"browse"});
  assert.equal(connectionBadge.dataset.state,"disconnected");
  retryConnection.onclick();
  assert.equal(browseClicks,1);
});

test("USB link warnings stay visible through unrelated pack and transport updates",()=>{
  const html=readFileSync(new URL("../../web/rhythm-samples.html",import.meta.url),"utf8")+readFileSync(new URL("../../web/rhythm-samples-page.js",import.meta.url),"utf8");
  assert(html.includes('id="bridgeLinkWarning" role="status" hidden'));
  const source=html.match(/const bridgeLinkWarning=[\s\S]*?\nconst CONNECTION_LABELS=/)?.[0];
  assert(source);
  const banner={textContent:"",hidden:true}, connection={hidden:false}, transport={hidden:false};
  const show=new Function("document","connectionBadge","transportBadge",
    source.slice(0,-"const CONNECTION_LABELS=".length)+"\nreturn showBridgeLink;")(
      {querySelector:()=>banner},connection,transport);
  show("rhythm-disconnected");
  assert.match(banner.textContent,/Circuit Rhythm disconnected/);
  assert.equal(banner.hidden,false);
  assert.equal(connection.hidden,true);
  assert.equal(transport.hidden,true);
  connection.textContent="Connected";
  transport.textContent="Rhythm stopped";
  assert.equal(connection.hidden,true);
  assert.equal(transport.hidden,true);
  assert.match(banner.textContent,/disconnected/);
  show("fm1-disconnected");
  assert.match(banner.textContent,/FM-1 disconnected/);
  show("rhythm-connecting");
  assert.equal(banner.hidden,false);
  show("connected");
  assert.equal(banner.hidden,true);
  assert.equal(banner.textContent,"");
  assert.equal(connection.hidden,false);
  assert.equal(transport.hidden,false);
});

test("Stop-state UX surfaces Stop Rhythm to refresh packs and recovers on Stop (252)",async()=>{
  const html=readFileSync(new URL("../../web/rhythm-samples.html",import.meta.url),"utf8")+readFileSync(new URL("../../web/rhythm-samples-page.js",import.meta.url),"utf8");
  assert(html.includes('id="transportBadge"'),"transportBadge element should exist");
  const helperSlice=html.match(/const CONNECTION_LABELS=[\s\S]*?retryConnection\.onclick=[\s\S]*?\};/)?.[0];
  assert(helperSlice,"connection recovery helpers should be defined in web/rhythm-samples-page.js");
  const connectionBadge={dataset:{},textContent:""};
  const status={textContent:""};
  const retryConnection={hidden:true,onclick:null};
  const fn=new Function("connectionBadge","status","retryConnection","bridge","browse","navigator",
    `${helperSlice}\nreturn {setConnectionState,classifyConnectionError};`);
  const {setConnectionState,classifyConnectionError}=
    fn(connectionBadge,status,retryConnection,{click(){}},{click(){}},{requestMIDIAccess:async()=>({})});

  const refused=classifyConnectionError(Object.assign(new Error("Rhythm refused to open the file browser (code 03)."),
    {code:"RHYTHM_DIRECTORY_BEGIN_REFUSED"}),{target:"browse",portNames:["Circuit Rhythm"]});
  assert.equal(refused.state,"waiting");
  assert.equal(refused.stopRequired,true);
  assert.equal(refused.retryable,true);
  assert.match(refused.message,/Stop Rhythm to refresh packs/i);

  const stopErr=classifyConnectionError(new Error("Stop the Rhythm before refreshing packs."),{target:"browse"});
  assert.equal(stopErr.state,"waiting");
  assert.equal(stopErr.stopRequired,true);
  setConnectionState(stopErr.state,stopErr.message,{retryAction:"browse"});
  assert.equal(connectionBadge.dataset.state,"waiting");
  assert.equal(connectionBadge.textContent,"Waiting");
  assert.equal(retryConnection.hidden,false);

  const reports=[];
  const transports=[];
  let bridgeKit;
  rows=[{id:0,name:"Factory"}];
  const close=await connectBridge(
    s=>reports.push(s),
    undefined,
    undefined,
    k=>{bridgeKit=k;},
    undefined,
    {onTransport:t=>transports.push(t)}
  );
  try{
    assert.deepEqual(bridgeKit.transportState(),{playing:false,stopBlocked:false});
    cr.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from([250])}));
    assert.deepEqual(bridgeKit.transportState(),{playing:true,stopBlocked:false});

    const packStart=sent.length;
    receive([...header,113,1,1,0,0,0,1,0,247]);
    await settle();
    const blockedReply=sent.slice(packStart).find(p=>p[4]===113 && p[5]===2);
    assert(blockedReply && (blockedReply[12]&2)!==0,"pack refresh before Stop should flag bit 1");
    assert.deepEqual(bridgeKit.transportState(),{playing:true,stopBlocked:true});
    assert.match(reports.at(-1),/Stop Rhythm to refresh packs/i);

    cr.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from([252])}));
    assert.deepEqual(bridgeKit.transportState(),{playing:false,stopBlocked:false});
    assert.match(reports.at(-1),/Rhythm stopped/i);
    assert(transports.some(t=>t.playing&&t.stopBlocked));
    assert.deepEqual(transports.at(-1),{playing:false,stopBlocked:false});

    const afterStop=sent.length;
    receive([...header,113,1,1,0,0,0,2,0,247]);
    await settle();
    const okReply=sent.slice(afterStop).find(p=>p[4]===113 && p[5]===2);
    assert(okReply && (okReply[12]&1)!==0 && (okReply[12]&6)===0,"pack refresh after Stop (252) should succeed");
    assert.deepEqual(bridgeKit.transportState(),{playing:false,stopBlocked:false});
  }finally{
    close();
  }
});
