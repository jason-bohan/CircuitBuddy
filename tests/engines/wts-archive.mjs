// M4 (bridge half): a multi-bar WTS phrase on a rack slot survives a save,
// a reconnect, and a round trip through the Rhythm SD archive, and plays the
// same notes at the same ticks afterwards. Damaged archives are refused whole,
// and damaged browser storage recovers from a good archive.
import assert from "node:assert/strict";
import {mock} from "node:test";
import {spawnSync} from "node:child_process";
import {fileURLToPath} from "node:url";

// The SD half replaces the Rhythm file service with a fake. That needs module mocks.
if(typeof mock.module!=="function"){
  const r=spawnSync(process.execPath,["--experimental-test-module-mocks","--no-warnings",fileURLToPath(import.meta.url)],{stdio:"inherit"});
  process.exit(r.status??1);
}

const header=[240,125,67,66];
const slot=3,channel=slot;               // a WTS rack slot plays on its own index as MIDI channel
const bars=3,loop=bars*96;

// Bar 1: a three-note chord with three gates, a note on step 16 tied over the
// bar line, and a Release automation point. Bar 2: only the tail of the tie.
// Bar 3: two notes, the last on the final step. Patch: Scan 17, Shape 2, Release 90.
function perform(cr,fm){
  let tick=-1;
  const until=t=>{while(tick<t){cr([248]);tick++;}};
  const on=(p,v)=>fm([158,p,v]),off=p=>fm([142,p,0]);
  cr([175,119,8+slot]);                  // focus rack slot 4
  fm([...header,66,slot,2,247]);         // assign WTS (type 2)
  fm([190,22,17]);fm([190,93,2]);fm([190,74,101]);   // idle: patch only, no automation
  cr([175,109,1]);                       // arm
  cr([250]);
  until(0);on(60,100);on(64,70);on(67,45);
  until(6);off(64);until(12);off(60);until(24);off(67);
  until(48);fm([190,74,90]);             // recorded automation and the final patch value
  until(90);on(72,110);until(110);off(72);
  until(204);on(55,30);until(213);off(55);
  until(282);on(79,127);until(285);off(79);
  until(loop-1);cr([252]);               // stop on the last tick of bar 3: take saved
}
const expectedPhrase={version:1,bars,
  notes:{0:{pitch:60,velocity:100,gate:12},15:{pitch:72,velocity:110,gate:20},34:{pitch:55,velocity:30,gate:9},47:{pitch:79,velocity:127,gate:3}},
  chords:{0:[{pitch:64,velocity:70,gate:6},{pitch:67,velocity:45,gate:24}]},
  automation:{48:{74:90}}};
const expectedPatch=[17,2,90];

// Two loops of playback. Returns [tick, message] for this slot's notes and controls.
function playback(cr,sent){
  const events=[];
  cr([250]);
  for(let tick=0;tick<2*loop;tick++){
    const before=sent.length;cr([248]);
    for(const m of sent.slice(before)){
      const status=m[0]&240,ch=m[0]&15;
      if((status===128||status===144||status===160) && ch===channel)events.push([tick,m.slice()]);
      else if(m.length===9 && header.every((v,i)=>m[i]===v) && m[4]===82 && m[5]===slot)events.push([tick,m.slice()]);
    }
  }
  cr([252]);
  return events;
}
function checkPlayback(events){
  const at=(t,m)=>events.some(([tick,e])=>tick===t && e.join()===m.join());
  for(const lap of [0,loop]){
    for(const [t,m] of [[0,[144+channel,60,100]],[0,[144+channel,64,70]],[0,[144+channel,67,45]],
      [6,[128+channel,64,0]],[12,[128+channel,60,0]],[24,[128+channel,67,0]],[48,[...header,82,slot,74,90,247]],
      [90,[144+channel,72,110]],[110,[128+channel,72,0]],[204,[144+channel,55,30]],[213,[128+channel,55,0]],
      [282,[144+channel,79,127]],[285,[128+channel,79,0]]])
      assert(at(lap+t,m),"missing "+m+" at tick "+(lap+t));
  }
  // The tie is one held note: nothing releases pitch 72 on the bar line.
  assert(!events.some(([t,m])=>t%loop===96 && m[1]===72));
  assert.equal(events.filter(([,m])=>(m[0]&240)===144).length,2*6);
}
const phraseOf=snap=>snap[slot].phrase;

// ---- 1. Browser storage across a reconnect (engineSlots alone) ----
const {engineSlots,validateSlots}=await import("../../web/engine-slots.js");
{
  const saved=new Map(),sent=[],reports=[];
  const storage={getItem:k=>saved.get(k)??null,setItem:(k,v)=>saved.set(k,v)};
  const kit={binding:()=>({pack:7,project:5}),drumNote:()=>{},showKit:()=>{}};
  const connect=()=>engineSlots({storage,kit,fm:{send:m=>sent.push(Array.from(m))},report:m=>reports.push(m)});
  let rack=connect();rack.project();
  perform(m=>rack.receiveCR(m),m=>rack.receiveFM(m));
  const snap=rack.snapshot();
  assert.equal(snap[slot].type,2);
  assert.deepEqual(phraseOf(snap),expectedPhrase);
  assert.deepEqual(snap[slot].patch,expectedPatch);
  assert.deepEqual(JSON.parse(saved.get("CircuitBuddy.Slots.7.5"))[slot],snap[slot]);   // saved on Stop
  const before=playback(m=>rack.receiveCR(m),sent);
  checkPlayback(before);
  rack.stop();

  sent.length=0;rack=connect();rack.project();                          // reconnect: a new rack, same storage
  assert.deepEqual(rack.snapshot(),snap);
  assert(sent.some(m=>m.join()===[...header,74,slot,2,247].join()),"slot type sent again");
  assert(sent.some(m=>m.join()===[...header,81,slot,...expectedPatch,247].join()),"WTS patch sent again");
  assert.deepEqual(playback(m=>rack.receiveCR(m),sent),before);
  rack.stop();

  // Addressed native FX belongs to its source project and lane, even if the
  // other WTS lane became selected while an edit was in flight.
  const sibling=slot+1;
  rack=connect();rack.project();
  rack.receiveCR([175,119,8+sibling]);rack.receiveFM([...header,66,sibling,2,247]);
  const selectedB=rack.snapshot(),beforeEdit=sent.length;
  const edit=(pack,project,lane,cc,value)=>[...header,82,pack,project,lane,cc,value,247];
  assert.equal(rack.receiveFM(edit(7,5,slot,93,3)),true);
  assert.equal(rack.receiveFM(edit(7,5,slot,74,40)),true);
  assert.equal(rack.receiveFM(edit(7,5,slot,93,4)),true);
  assert.equal(rack.receiveFM(edit(7,4,slot,74,127)),true);
  assert.equal(rack.receiveFM(edit(7,5,1,93,1)),true);
  const withFX=rack.snapshot();
  assert.deepEqual(withFX[slot].patch,[17,3,40]);
  assert.deepEqual(withFX[slot].phrase,selectedB[slot].phrase);
  assert.deepEqual(withFX[sibling],selectedB[sibling]);
  assert.deepEqual(withFX[1],selectedB[1]);
  assert.equal(sent.length,beforeEdit,"do not echo edits or affect the other lane");
  rack.stop();
  sent.length=0;rack=connect();rack.project();
  assert.deepEqual(rack.snapshot(),withFX);
  assert.ok(sent.some(m=>m.join()===[...header,81,slot,17,3,40,247].join()));
  rack.stop();

  // Damaged browser storage: report it, keep the damaged copy, and leave the rack usable.
  for(const damaged of ["{not json",JSON.stringify([null,null,null,{type:2,patch:[17,2,90],phrase:{...expectedPhrase,bars:0}}])]){
    saved.set("CircuitBuddy.Slots.7.5",damaged);sent.length=0;reports.length=0;
    rack=connect();assert.doesNotThrow(()=>rack.project());
    assert(reports.some(m=>/damaged/i.test(m)),"damage reported");
    assert.equal(saved.get("CircuitBuddy.Slots.7.5.damaged"),damaged);
    rack.restore(snap);                                                     // what an SD restore does
    assert.deepEqual(rack.snapshot(),snap);
    assert(sent.some(m=>m.join()===[...header,81,slot,...expectedPatch,247].join()));
    rack.stop();
  }
  // A corrupted slot list is refused before anything changes.
  rack=connect();rack.project();
  for(const bad of [
    s=>{s[slot].phrase.notes[48]={pitch:60,velocity:90,gate:4};},             // step past bar 3
    s=>{s[slot].phrase.notes[15].velocity=0;},
    s=>{s[slot].phrase.chords[0].push({pitch:60,velocity:9,gate:9});},        // duplicate pitch in the chord
    s=>{s[slot].patch=[17,4,90];},
    s=>{s[slot].phrase.automation[300]={74:1};}]){
    const corrupt=structuredClone(snap);bad(corrupt);
    assert.throws(()=>validateSlots(corrupt));
    assert.throws(()=>rack.restore(corrupt));
    assert.deepEqual(rack.snapshot(),snap);
  }
  rack.stop();
}

// ---- 2. Through the SD archive in the full bridge ----
const files=await import("../../web/rhythm-sample.js");
const rows=Array.from({length:16},(_,id)=>({id,name:"Sample "+id}));
const project=new Uint8Array(0x29484);project.set(Buffer.from("RUSE"));
project.set(Buffer.from("Buddy Phrase\0"),16);
const archives=new Map();
let nextId=100;
let saveCut,unreadable,holdArchiveRead;
mock.module("../../web/rhythm-sample.js",{exports:{...files,
  rhythmDirectory:async()=>rows.slice(),fetchRhythmProject:async()=>project,
  saveRhythmTake:async(access,pack,name,wav)=>{
    assert.equal(pack,1,"the save goes to the simulated SD pack");
    const id=nextId++,row={id,name:saveCut==="before name"?id+"_PCM.WAV":name+".wav"};
    const size=saveCut==="before name"?80:saveCut==="named partial"?Math.floor(wav.length/2):wav.length;
    archives.set(id,wav.slice(0,size));rows.push(row);
    if(saveCut)throw Error("Simulated disconnect: "+saveCut);
    return row;
  },
  fetchRhythmSample:async(a,p,id)=>{
    if(id===unreadable)throw Error("Rhythm disconnected during read");
    const bytes=archives.get(id)?.slice()??new Uint8Array(48);
    if(holdArchiveRead)await holdArchiveRead(id);
    return bytes;
  }}});
const {connectBridge}=await import("../../web/fm1-bridge.js");
const midi=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
const crIn=midi("Circuit Rhythm"),fmIn=midi("CircuitBuddy FM-1");
const emit=(input,msg)=>input.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(msg)}));
const fmPackets=[];
const fmOut=Object.assign(midi(fmIn.name),{send:m=>fmPackets.push(Array.from(m))});
const settings=[240,0,32,41,1,99,9,0,1,2,3,4,5,6,7,...Array(10).fill(0),1,247];
const rhythmPackets=[];
const crOut=Object.assign(midi(crIn.name),{send(m){rhythmPackets.push([...m]);if(m[6]===73)emit(crIn,settings);}});
const access=Object.assign(new EventTarget(),{inputs:[fmIn,crIn],outputs:[fmOut,crOut]});
navigator.requestMIDIAccess=async()=>access;
const drafts=new Map(),reports=[];
globalThis.localStorage={getItem:k=>drafts.get(k)??null,setItem:(k,v)=>drafts.set(k,v),removeItem:k=>drafts.delete(k)};
let kit,recorder;
const turn=()=>new Promise(r=>setImmediate(r));
const connect=async(projectSlot=2)=>{
  const disconnect=await connectBridge(m=>reports.push(m),undefined,undefined,k=>kit=k,r=>recorder=r);
  await turn();
  if(!kit.binding())await kit.follow(1,projectSlot);
  return disconnect;
};
const key="CircuitBuddy.Slots.1.2";
const cr=m=>emit(crIn,m),fm=m=>emit(fmIn,m);
let disconnect=await connect(),rack=kit.rack;
perform(cr,fm);
const expected=rack.snapshot();
assert.deepEqual(phraseOf(expected),expectedPhrase);
assert.deepEqual(expected[slot].patch,expectedPatch);
const before=playback(cr,fmPackets);
checkPlayback(before);

const row=await recorder.archive();
const wav=archives.get(row.id);
assert.equal(String.fromCharCode(...wav.slice(46,50)),"cbSQ");
const body=JSON.parse(new TextDecoder().decode(wav.slice(54,54+new DataView(wav.buffer).getUint32(50,true))));
assert.equal(body.rackOnly,true);
assert.deepEqual(body.engineSlots[slot],expected[slot]);

// Reconnect with the browser copy gone: the archive alone brings the phrase back.
disconnect();drafts.delete(key);
const sinceReconnect=fmPackets.length;
disconnect=await connect();rack=kit.rack;
assert.equal(rack.snapshot()[slot],null);
await recorder.restore();
assert.deepEqual(rack.snapshot(),expected);
assert.deepEqual(JSON.parse(drafts.get(key)),expected);                   // and it is saved again
assert(fmPackets.slice(sinceReconnect).some(m=>m.join()===[...header,81,slot,...expectedPatch,247].join()),"WTS patch sent after restore");
assert.deepEqual(playback(cr,fmPackets),before);

// Plain reconnect after the restore: browser storage carries it.
disconnect();disconnect=await connect();rack=kit.rack;
assert.deepEqual(rack.snapshot(),expected);
assert.deepEqual(playback(cr,fmPackets),before);

// An old read must not restore the rack after a same-slot re-follow.
{
  const started=Promise.withResolvers(), resume=Promise.withResolvers();
  holdArchiveRead=async id=>{assert.equal(id,row.id);started.resolve();await resume.promise;};
  const oldBinding=kit.binding();
  const pending=assert.rejects(recorder.restore(),/Project changed during restore/);
  await started.promise;
  cr([207,2]);
  await kit.follow(1,2);
  assert.deepEqual(kit.binding(),oldBinding);
  assert.notEqual(kit.binding(),oldBinding);
  cr([175,119,8+slot]);
  fm([190,22,61]); // a distinct edit on the newly followed rack
  const newRack=rack.snapshot(),newDraft=drafts.get(key),afterEdit=fmPackets.length;
  assert.equal(newRack[slot].patch[0],61);
  holdArchiveRead=undefined;
  resume.resolve();
  await pending;
  assert.deepEqual(rack.snapshot(),newRack);
  assert.equal(drafts.get(key),newDraft);
  assert(!fmPackets.slice(afterEdit).some(m=>header.every((v,i)=>m[i]===v) && m[4]===80),
    "discarding a stale archive must not reset the FM-1 rack");
  await recorder.restore();
  assert.deepEqual(rack.snapshot(),expected,"a fresh restore on the current binding still works");
}

// With no previous candidate, corrupt data must leave the rack and storage intact.
const goodStored=drafts.get(key);
rows.splice(rows.findIndex(r=>r.id===row.id),1);
const newest=bytes=>{const id=nextId++;archives.set(id,bytes);rows.push({id,name:"JQ3-zzzz"+id+".wav"});return id;};
const reframe=text=>{const b=new TextEncoder().encode(text),w=new Uint8Array(54+b.length+(b.length&1));w.set(wav.slice(0,54));
  const v=new DataView(w.buffer);v.setUint32(4,w.length-8,true);v.setUint32(50,b.length,true);w.set(b,54);return w;};
const badBody=edit=>{const c=structuredClone(body);edit(c);return reframe(JSON.stringify(c));};
for(const [label,bytes] of [
  ["truncated",wav.slice(0,wav.length-40)],
  ["short header",wav.slice(0,20)],
  ["wrong tag",(()=>{const w=wav.slice();w.set([120,120,120,120],46);return w;})()],
  ["cut JSON",reframe(new TextDecoder().decode(wav.slice(54,54+200)))],
  ["note past the phrase",badBody(c=>{c.engineSlots[slot].phrase.notes[60]={pitch:60,velocity:90,gate:4};})],
  ["bad velocity",badBody(c=>{c.engineSlots[slot].phrase.chords[0][1].velocity=200;})],
  ["bad patch",badBody(c=>{c.engineSlots[slot].patch=[17,9,90];})],
  ["bad primary phrase",badBody(c=>{c.bars=0;})]]){
  const id=newest(bytes);
  await assert.rejects(recorder.restore(),Error,label);
  assert.deepEqual(rack.snapshot(),expected,label);
  assert.equal(drafts.get(key),goodStored,label);
  rows.splice(rows.findIndex(r=>r.id===id),1);
}

// Damaged browser storage with a good archive: the reconnect reports it and the archive recovers.
rows.push(row);
disconnect();drafts.set(key,"[{\"type\":2");reports.length=0;
disconnect=await connect();rack=kit.rack;
assert(reports.some(m=>/damaged/i.test(m)),"damaged storage reported: "+reports.join(" | "));
await recorder.restore();
assert.deepEqual(rack.snapshot(),expected);
assert.deepEqual(JSON.parse(drafts.get(key)),expected);
assert.deepEqual(playback(cr,fmPackets),before);
disconnect();

console.log("WTS archive: 3-bar phrase (chord, tie over the bar line, automation, patch) survives storage, reconnect, SD archive, corrupt archives and damaged storage.");

// Rehearse the playable Buddy Backbeat seed on the bridge-owned kit. Only the
// card file service and MIDI ports are simulated. Recreate the entire bridge
// with empty browser storage before reading the saved WAV through restore().
{
  drafts.clear();
  project.set(Buffer.from("Buddy Backbeat\0"),16);
  disconnect=await connect(0);
  const {hitPacket}=await import("../../web/drum-kit.js");
  const kitMap=kit.rack.kitState();
  kitMap.sounds[0]=0;kitMap.sounds[1]=1;
  kit.rack.setKit(kitMap);
  const kicks=[0,8,10],snares=[4,12];
  for(const step of kicks)assert.ok(kit.rack.toggleKitStep(step,0));
  for(const step of snares)assert.ok(kit.rack.toggleKitStep(step,1));
  kitMap.sounds[0]=12;
  kit.rack.setKit(kitMap);

  const organ=4,pulse=n=>{for(let i=0;i<n;i++)cr([248]);};
  cr([175,119,8+organ]);fm([...header,66,organ,7,247]);
  fm([...header,97,organ,3,8,247]); // Gospel, slow Rotor
  cr([175,109,1]);cr([250]);pulse(1);
  for(const [p,v] of [[53,94],[57,82],[60,70]])fm([158,p,v]);
  pulse(12);fm([142,57,0]);
  pulse(12);fm([...header,97,organ,3,45,247]);fm([142,60,0]);
  pulse(24);cr([176,22,110]);fm([142,53,0]);
  pulse(24);cr([175,111,44]); // 20 detents slower
  cr([252]);
  const song=kit.rack.snapshot();
  assert.deepEqual(song[organ].patch,[3,90]);
  assert.deepEqual(song[organ].phrase.automation,{0:{22:8},24:{22:45},48:{22:110},72:{22:90}});
  assert.equal(song[0].kit.sounds[0],12);

  function playSong(){
    cr([...header,89,1,247]); // simulated Rhythm kit renderer advertises its capability
    const events=[];
    cr([250]);
    for(let tick=0;tick<192;tick++){
      const f=fmPackets.length,r=rhythmPackets.length;
      cr([248]);
      for(const m of fmPackets.slice(f)){
        if(m[0]===154 || m[0]===138 || m[4]===98)events.push([tick,"organ",m]);
      }
      for(const m of rhythmPackets.slice(r))if(m[4]===88)events.push([tick,"kit",m]);
    }
    cr([252]);return events;
  }
  const reference=[];
  for(const offset of [0,96]){
    for(const [tick,speed] of [[0,8],[24,45],[48,110],[72,90]])
      reference.push([offset+tick,"organ",[...header,98,organ,3,speed,247]]);
    for(const [pitch,velocity,gate] of [[53,94,48],[57,82,12],[60,70,24]]){
      reference.push([offset,"organ",[154,pitch,velocity]],[offset+gate,"organ",[138,pitch,0]]);
    }
    for(const [steps,sample] of [[kicks,12],[snares,1]])
      for(const step of steps)reference.push([offset+step*6,"kit",hitPacket(1,sample,96)]);
  }
  const original=playSong();
  const sortedPackets=events=>events.map(event=>JSON.stringify(event)).sort();
  assert.deepEqual(sortedPackets(original),sortedPackets(reference));
  const countBefore=archives.size;
  cr([175,75,0]);assert.equal(archives.size,countBefore);
  cr([175,75,1]);cr([175,75,1]); // one physical Save, plus a duplicate while busy
  await turn();await turn();
  assert.equal(archives.size,countBefore+1);
  const written=rows.at(-1);
  assert.ok(reports.some(s=>s.includes("Verified Buddy archive "+written.name)));
  disconnect();drafts.clear();
  disconnect=await connect(0);
  assert.equal(kit.rack.snapshot()[organ],null);
  assert.equal((await recorder.restore()).id,written.id);
  assert.deepEqual(kit.rack.snapshot(),song);
  assert.deepEqual(playSong(),original);
  // A live turn starts at the speed currently heard on the restored lane.
  // With Record off it changes the patch without writing a new automation point.
  cr([175,119,8+organ]);cr([250]);pulse(25); // tick 24: Rotor 45, saved patch 90
  cr([175,111,67]);cr([252]);
  const edited=kit.rack.snapshot();
  assert.deepEqual(edited[organ].patch,[3,48]);
  assert.deepEqual(edited[organ].phrase,song[organ].phrase);
  assert.deepEqual(edited[0],song[0]);
  // Save a visibly different kit and performance. Lose power at the simulated
  // file service, and reopen with only the card contents surviving each cut.
  const goodBytes=archives.get(written.id).slice();
  const freshSession=async()=>{
    disconnect();drafts.clear();disconnect=await connect(0);
    assert.equal(kit.rack.snapshot()[organ],null);
  };
  const nameClock=mock.method(Date,"now");
  let stamp=Date.now();
  let changedSong,changedPlayback;
  for(const cut of ["before name","named partial","after complete name"]){
    const changedKit=kit.rack.kitState();changedKit.sounds[0]=14;changedKit.sounds[1]=15;
    kit.rack.setKit(changedKit);
    cr([175,119,8+organ]);fm([...header,97,organ,1,17,247]);
    cr([175,109,1]);cr([250]);pulse(1);fm([158,72,89]);
    pulse(6);fm([142,72,0]);pulse(12);cr([176,22,104]);cr([252]);
    changedSong=kit.rack.snapshot();changedPlayback=playSong();
    assert.notDeepEqual(changedSong[organ].phrase,song[organ].phrase);
    assert.notDeepEqual(changedPlayback,original);
    stamp+=1000;nameClock.mock.mockImplementation(()=>stamp);
    saveCut=cut;
    if(cut==="before name"){
      const before=reports.length;
      cr([175,75,1]);await turn();await turn();
      assert.ok(reports.slice(before).some(s=>s.includes("Buddy archive save failed: Simulated disconnect")));
      assert.ok(!reports.slice(before).some(s=>s.includes("Verified Buddy archive")));
    }else await assert.rejects(recorder.archive(),/Simulated disconnect/);
    saveCut=undefined;
    const attempted=rows.at(-1);
    await freshSession();
    if(cut==="named partial"){
      unreadable=attempted.id;
      await assert.rejects(recorder.restore(),/disconnected during read/);
      assert.equal(kit.rack.snapshot()[organ],null);
      unreadable=undefined;
    }
    const result=await recorder.restore(),complete=cut==="after complete name";
    assert.equal(result.id,complete?attempted.id:written.id);
    assert.equal(result.recoveredFrom,cut==="named partial"?attempted.name:undefined);
    assert.deepEqual(kit.rack.snapshot(),complete?changedSong:song);
    assert.deepEqual(playSong(),complete?changedPlayback:original);
    assert.deepEqual(archives.get(written.id),goodBytes);
  }
  nameClock.mock.restore();
  disconnect();
  console.log("Buddy Backbeat: two loops match after fresh-session reload and interrupted saves before naming, with a partial file, and after publication.");
}

// Even a zero-byte named file must pass the file-transfer checksum before
// archive selection can skip it. The normal WAV audition still rejects it.
{
  const input=midi("Circuit Rhythm"),output=midi("Circuit Rhythm");
  const prefix=[240,0,32,41,1,99,3],zeros=Array(8).fill(0),address=[5,1,7];
  let crc=0;
  output.send=packet=>{
    const reply=(...data)=>emit(input,[...prefix,...data,247]);
    if(packet[7]===64)reply(4);
    if(packet[7]===1){
      reply(1,...zeros,...address,1,...zeros);
      reply(3,...zeros.slice(1),1,...address,...zeros.slice(1),crc);
    }
  };
  const port={inputs:[input],outputs:[output]};
  if(!navigator.locks)Object.defineProperty(navigator,"locks",{value:{request:(_,f)=>f()}});
  await assert.rejects(files.fetchRhythmSample(port,1,7),/Invalid sample size/);
  assert.equal((await files.fetchRhythmSample(port,1,7,{allowShortFile:true})).length,0);
  crc=1;
  await assert.rejects(files.fetchRhythmSample(port,1,7,{allowShortFile:true}),/checksum mismatch/);
}
