// File-backed test adapter for the Song Manager contracts, never a live card adapter.
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {crc32} from "node:zlib";
import {copyFileSync,existsSync,mkdirSync,readFileSync,readdirSync,renameSync,unlinkSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {decodeStandaloneParts} from "../../web/standalone-parts.js";
import {SONG_FEATURES,validateSongManifest,verifySongRevision,rebuildSongIndex} from "../../web/song-manifest.js";
import {createSongSaveTransaction,verifyRetainedSongSnapshot} from "../../web/song-save-transaction.js";
import {createSongBrowser} from "../../web/song-browser.js";
import {encodeSongManifest,decodeSongManifest,createSongCommitMarker,observeSongPublication} from "../../web/song-publication.js";
import {observeSongFiles} from "../../web/song-file-evidence.js";
import {retainCopiedSong,observeRetainedSong,exportRetainedSong} from "../../tools/song_snapshot.mjs";

const [mode,root,title]=process.argv.slice(2);
assert.ok(["save","cold"].includes(mode));
const card="fixture-card",aID="11111111-1111-4111-8111-111111111111",bID="22222222-2222-4222-8222-222222222222";
const dirs={a1:"a1",a2:"a2",b1:"b1"};
const bindings={a1:{libraryId:card,packId:"fixture-pack-a",packSlot:7,projectSlot:6},
  a2:{libraryId:card,packId:"fixture-pack-a",packSlot:7,projectSlot:6},
  b1:{libraryId:card,packId:"fixture-pack-b",packSlot:8,projectSlot:6}};
const inventory=[{packId:"fixture-pack-a",packSlot:7},{packId:"fixture-pack-b",packSlot:8}];
const source=key=>join(root,"source",dirs[key]),live=binding=>join(root,"live",binding.packId);
const catalog=join(root,"catalog");
const hash=bytes=>({algorithm:"sha256",value:createHash("sha256").update(bytes).digest("hex")});
const fileBytes=(directory,file)=>readFileSync(join(directory,file.locator.name));
function nativeImage(bytes){assert.equal(bytes.toString("ascii",0,4),"RUSE");assert.equal(bytes.readUInt32LE(4),bytes.length);assert.equal(bytes.readUInt32LE(8),1);}
function wav(bytes){assert.equal(bytes.toString("ascii",0,4),"RIFF");assert.equal(bytes.readUInt32LE(4),bytes.length-8);}
function describe(directory,name,id,kind,space,slot,extra={}){
  const bytes=readFileSync(join(directory,name));
  return {id,kind,locator:{space,slot,name},size:bytes.length,checksum:hash(bytes),...extra};
}
function makeManifest(key){
  const directory=source(key),binding=bindings[key],names=readdirSync(directory);
  const partsName=names.find(n=>n.includes("CB Parts")),takeName=names.find(n=>n.includes("CB Take"));
  const parts=decodeStandaloneParts(readFileSync(join(directory,partsName)));
  const take=readFileSync(join(directory,takeName));wav(take);
  assert.ok(parts.refs?.[0]);assert.equal(parts.refs[0].slot,Number(takeName.split("_")[0]));
  assert.equal(parts.refs[0].size,take.length);assert.equal(parts.refs[0].crc32,crc32(take));
  nativeImage(readFileSync(join(directory,"05_Rehearsal.ncs")));
  const files=[describe(directory,"05_Rehearsal.ncs","native","ncs","project",6),
    describe(directory,partsName,"parts","cbpt","pcm",Number(partsName.split("_")[0]),{generation:parts.generation}),
    describe(directory,takeName,"take","take","pcm",Number(takeName.split("_")[0])),
    ...[0,1].map(n=>describe(directory,names.find(name=>name.startsWith("0"+n+"_")),"drum"+n,"sample","pcm",n))];
  const features=Object.fromEntries(SONG_FEATURES.map(k=>[k,{state:"absent",files:[]}]));
  for(const key of ["project","regions","mixer"])features[key]={state:"present",files:["native"]};
  features.samples={state:"present",files:["native","drum0","drum1"]};
  for(const key of ["engineAssignments","patches","patterns","arp"])features[key]={state:"present",files:["parts"]};
  if(parts.fill)features.verseFill={state:"present",files:["parts"]};
  if(parts.layout)features.kit={state:"present",files:["parts"]};
  features.takes={state:"present",files:["parts","take"]};
  return validateSongManifest({version:1,songId:key==="b1"?bID:aID,revision:key==="a2"?2:1,
    name:title,route:"dock",binding,files,features});
}
// Independently list the disposable directory, not the manifest's expected
// names. The read-only production observer must handle actual compiled hub
// Parts and WAV bytes; native RUSE v1 is an explicitly synthetic fixture.
async function observeCopiedArtifact(manifest,directory,observedBinding){
  const locators=readdirSync(directory).flatMap(name=>{
    const match=/^(\d+)_.+\.(ncs|wav)$/i.exec(name);
    if(!match)return [];
    const project=match[2].toLowerCase()==="ncs";
    return [{space:project?"project":"pcm",slot:Number(match[1])+(project?1:0),name}];
  });
  return observeSongFiles(manifest,{
    binding:structuredClone(observedBinding),inventory:locators,stillCurrent:()=>true,
    // This sandbox fixture is bounded and immutable during a read.
    readFile:(locator,limit)=>{
      const bytes=readFileSync(join(directory,locator.name));assert.ok(bytes.length<=limit);return bytes;
    }
  });
}
async function checkCopiedArtifact(key){
  const manifest=makeManifest(key),result=await observeCopiedArtifact(manifest,source(key),bindings[key]);
  assert.equal(result.state,"observed");
  for(const file of manifest.files)
    assert.deepEqual(result.files.find(f=>f.id===file.id),{...file,state:"verified"});
  assert.equal(result.features,undefined);
  assert.equal(result.baseAssignments[0].state,"verified-base-only");
  if(key==="a1"){
    // Reproduce omitted base assignment with the actual compiled-hub WAV
    // copies intact; even a recomputed native hash cannot validate slot 09.
    const path=join(source(key),"05_Rehearsal.ncs"),original=readFileSync(path);
    const changed=Buffer.from(original);changed[0x28cec]=9;
    writeFileSync(path,changed);
    try{
      const mismatched=makeManifest(key),evidence=await observeCopiedArtifact(mismatched,source(key),bindings[key]);
      assert.equal(evidence.files.find(f=>f.id==="native").state,"unverified");
      assert.equal(evidence.files.find(f=>f.id==="drum0").state,"verified");
      assert.equal(evidence.baseAssignments[0].tracks[0].state,"missing-manifest-audio");
    }finally{writeFileSync(path,original);}
    // The same compiled-hub sample bytes must also satisfy explicit stored
    // Sample Flip slots, even in a different track/pattern/page.
    const cell=0x2e4+6*0x5140+7*0xa28+31*8;
    const flipped=Buffer.from(original);
    flipped[cell+2]=0x20;flipped[cell+5]=1;
    writeFileSync(path,flipped);
    try{
      let candidate=makeManifest(key),evidence=await observeCopiedArtifact(candidate,source(key),bindings[key]);
      assert.equal(evidence.files.find(f=>f.id==="native").state,"verified");
      assert.equal(evidence.sampleFlips[0].state,"verified-flips-only");
      assert.ok(evidence.sampleFlips[0].steps.some(s=>s.track===7&&s.pattern===8&&s.step===32&&s.fileId==="drum1"));
      flipped[cell+5]=9;writeFileSync(path,flipped);
      candidate=makeManifest(key);evidence=await observeCopiedArtifact(candidate,source(key),bindings[key]);
      assert.equal(evidence.files.find(f=>f.id==="native").state,"unverified");
      assert.equal(evidence.files.find(f=>f.id==="drum1").state,"verified");
      assert.ok(evidence.sampleFlips[0].steps.some(s=>s.track===7&&s.pattern===8&&s.step===32&&s.state==="missing-manifest-audio"));
    }finally{writeFileSync(path,original);}
  }
}
function observeFiles(manifest,directory,expected=manifest.files){
  return expected.map(file=>{
    try{
      const bytes=fileBytes(directory,file);
      if(file.kind==="ncs")nativeImage(bytes);
      else if(file.kind==="cbpt")assert.equal(decodeStandaloneParts(bytes).generation,file.generation);
      else wav(bytes);
      return {...file,size:bytes.length,checksum:hash(bytes),state:"verified"};
    }catch{return {id:file.id,state:existsSync(join(directory,file.locator.name))?"corrupt":"missing"};}
  });
}
const manifestPath=key=>join(catalog,key+".manifest.json");
const markerPath=key=>join(catalog,key+".commit.json");
const readManifest=key=>decodeSongManifest(readFileSync(manifestPath(key)));
async function record(key){
  const first=readFileSync(manifestPath(key)),manifest=decodeSongManifest(first);
  const found=readdirSync(catalog).filter(name=>name===key+".commit.json" ||
    (name.startsWith(key+".commit.")&&name.endsWith(".json")));
  const observed=await observeSongPublication({manifestBytes:first,
    manifestReadbacks:[readFileSync(manifestPath(key))],
    markerReadbacks:found.map(name=>readFileSync(join(catalog,name))),
    observedBinding:bindings[key],stillCurrent:()=>true});
  // Each directory is bound by the fixture's independent pack table, not a
  // title or inferred device identity. Feature coverage is still controlled.
  const evidence=await observeCopiedArtifact(manifest,live(bindings[key]),bindings[key]);
  const features=Object.fromEntries(Object.entries(manifest.features).map(([name,f])=>
    [name,f.state==="present"&&f.files.some(id=>evidence.files.find(x=>x.id===id)?.state!=="verified")?"missing":f.state]));
  return {...observed,evidence:{...evidence,features}};
}
async function records(){
  const keys=readdirSync(catalog).filter(name=>name.endsWith(".manifest.json"))
    .map(name=>name.replace(/\.manifest\.json$/,""));
  return Promise.all(keys.map(record));
}
const index=async()=>rebuildSongIndex(await records(),{libraryId:card});
const latest=async id=>(await index()).songs.find(s=>s.id===id)?.latest??null;
function context(manifest,sequence,previous=null){
  const directory=live(manifest.binding);
  const slots=manifest.files.filter(f=>f.locator.space==="pcm");
  const rows=slots.map(file=>{
    const matches=readdirSync(directory).filter(name=>/\.wav$/i.test(name)&&Number(name.split("_")[0])===file.locator.slot);
    if(!matches.length)return {slot:file.locator.slot,state:"empty"};
    assert.equal(matches.length,1);
    const bytes=readFileSync(join(directory,matches[0]));
    return {slot:file.locator.slot,state:"verified",file:{...file,locator:{...file.locator,name:matches[0]},
      size:bytes.length,checksum:hash(bytes)}};
  });
  const native=manifest.files[0],old=previous?.files[0];
  const exists=existsSync(join(directory,native.locator.name));
  const nativeObservation=exists?{state:"verified",file:{...(old??native),size:fileBytes(directory,native).length,
    checksum:hash(fileBytes(directory,native))}}:{state:"empty"};
  return {connected:true,linkEpoch:1,libraryId:card,binding:manifest.binding,bindingVerified:true,
    sequence,editVersion:1,transport:"stopped",queued:false,recording:false,capture:false,
    destination:previous?"current":"empty",nativeObservation,inventory:rows};
}
const retainedDirectory=join(root,"retained"),retainedSource=join(root,"retained-source");
async function retain(previous){
  // The hub fixture uses flat temporary directories. Mirror its actual live
  // listing into the ordinary copied-pack layout, without deriving the files
  // from the expected manifest. Use the real portable writer and observer.
  mkdirSync(join(retainedSource,"Sessions"),{recursive:true});
  mkdirSync(join(retainedSource,"PCM"));
  const directory=live(previous.binding);
  for(const name of readdirSync(directory)){
    const extension=name.split(".").at(-1).toLowerCase();
    if(extension==="ncs"||extension==="wav")
      copyFileSync(join(directory,name),join(retainedSource,extension==="ncs"?"Sessions":"PCM",name));
  }
  return retainCopiedSong(previous,retainedSource,retainedDirectory);
}
const readRetained=expected=>observeRetainedSong(expected,retainedDirectory);
async function publish(key,previous=null,crash=false){
  const manifest=makeManifest(key),directory=live(manifest.binding);
  mkdirSync(directory,{recursive:true});
  const gate=createSongSaveTransaction();
  let seq=0;
  const prior=previous?await record("a1"):null;
  assert.equal(gate.begin({intent:"save",previous:prior,candidate:manifest,highWater:previous?.revision??0,
    knownSongIds:previous?[aID]:key==="b1"?[aID]:[],inventoryComplete:true},context(manifest,seq,previous)).state,"pending");
  while(gate.snapshot().state==="pending"){
    const permit=gate.permit(context(manifest,seq,previous));assert.ok(permit,JSON.stringify(gate.snapshot()));
    let proof;
    switch(permit.step){
      case "retain-previous":proof=await retain(previous);break;
      case "stage-manifest":
        writeFileSync(manifestPath(key),encodeSongManifest(manifest),{flag:"wx"});
        proof=await record(key);
        assert.equal(proof.stage,"staged");break;
      case "audio":
      case "sidecars":
      case "native":
        for(const file of permit.files)if(permit.writes.includes(file.id))copyFileSync(join(source(key),file.locator.name),join(directory,file.locator.name));
        proof={files:observeFiles(manifest,directory,permit.files)};
        if(permit.step==="native")proof.native="saved-and-observed"; // test fixture, not hardware ACK
        break;
      case "verify-payload":proof=await record(key);assert.equal(proof.stage,"staged");break;
      case "publish":{
        const marker=await createSongCommitMarker(permit,readFileSync(manifestPath(key)),()=>true);
        assert.ok(marker);
        writeFileSync(markerPath(key),marker,{flag:"wx"});
        proof=await record(key);
        assert.equal(proof.stage,"committed");
        assert.equal(verifySongRevision(proof).state,"verified");break;
      }
      default:assert.fail(permit.step);
    }
    const result=gate.accept({requestId:permit.requestId,step:permit.step,sequence:++seq,proof},context(manifest,seq,previous));
    if(crash&&permit.step==="native"){
      assert.equal(result.step,"verify-payload");gate.abort("simulated-loss-after-native");
      assert.equal(gate.snapshot().retained.state,"retained-verified");
      assert.equal(gate.snapshot().complete,false);
      return manifest;
    }
    assert.notEqual(result.state,"incomplete",JSON.stringify(result));
  }
  assert.equal(gate.snapshot().state,"complete");
  return manifest;
}
async function readyBrowser(browser,libraryId=card){
  const scan=browser.beginScan(libraryId);
  assert.ok(browser.completeScan(scan,await records()));
  return browser.snapshot();
}
async function select(browser,manifest,seq=100){
  const ctx=(sequence,binding=manifest.binding)=>({connected:true,libraryId:card,linkEpoch:2,sequence,
    packInventory:inventory,transport:"stopped",queued:false,edits:"clean",binding});
  const view=browser.snapshot();
  const row=view.rows.find(r=>r.songId===manifest.songId);
  assert.ok(row?.openable);
  assert.ok(browser.select(view.viewId,row.key));
  const plan=browser.beginOpen(browser.snapshot().viewId,ctx(seq));
  assert.equal(plan.state,"await-owner-selection");
  assert.equal(plan.target.songId,manifest.songId);
  assert.deepEqual(plan.target.binding,manifest.binding);
  const evt=(kind,sequence,extra={})=>browser.observeOpen(plan.openId,{requestId:plan.requestId,linkEpoch:2,kind,sequence,...extra});
  const take=sequence=>browser.takeHandoff(plan.openId,ctx(sequence));
  assert.equal(evt("program-change",++seq).state,"await-owner-selection");
  assert.equal(take(seq),null);
  assert.equal(evt("owner-confirmed",++seq,{settled:true,binding:manifest.binding,context:ctx(seq)}).state,"await-readback");
  const confirmationSequence=seq;
  const key=manifest.songId===aID?"a1":"b1";
  assert.equal(evt("revision-verified",++seq,{confirmationSequence,context:ctx(seq),record:await record(key)}).state,"manual-ready");
  return {plan,take,evt,seq};
}
if(mode==="save"){
  for(const key of ["a1","a2","b1"])await checkCopiedArtifact(key);
  mkdirSync(catalog,{recursive:true});
  const a1=await publish("a1"),b1=await publish("b1");
  assert.equal((await index()).songs.filter(s=>s.latest).length,2);
  assert.equal(a1.name,b1.name);
  await publish("a2",a1,true);
  assert.equal((await record("a2")).stage,"staged");
  assert.ok(!existsSync(markerPath("a2")));
  assert.equal(await latest(aID),null);
  assert.equal(verifyRetainedSongSnapshot(a1,await readRetained(a1)).state,"retained-verified");
  console.log("publication rehearsal passed");
}else{
  // Independent process: actual marker and manifest rereads plus byte evidence.
  const a1=readManifest("a1"),b1=readManifest("b1");
  assert.equal(await latest(aID),null);
  assert.equal((await latest(bID)).revision,1);
  assert.equal((await record("a2")).stage,"staged");
  assert.equal(verifyRetainedSongSnapshot(a1,await readRetained(a1)).state,"retained-verified");
  // Real retained objects are checked again from the independently expected
  // pre-overwrite manifest in this new Node process. A changed copied take
  // must not be accepted as a retained revision, even with intact metadata.
  const receipt=await readRetained(a1);
  const takeKey=receipt.archive.entries.find(entry=>entry.file.kind==="take").key;
  const takePath=join(retainedDirectory,takeKey),originalTake=readFileSync(takePath);
  const badTake=Buffer.from(originalTake);badTake[44]^=1;
  writeFileSync(takePath,badTake);
  try{await assert.rejects(readRetained(a1),/Retained dependency evidence failed/);}
  finally{writeFileSync(takePath,originalTake);}
  const recovered=await readRetained(a1);
  // Export a complete verified tree from retained objects, not from the
  // already-mutated fixture. No destination dependency exists beforehand.
  const recovery=join(root,"recovered-a1");
  const exported=await exportRetainedSong(a1,retainedDirectory,recovery);
  assert.equal(exported.state,"recovery-copy-verified");
  assert.equal(exported.scope,"offline-copy-not-live");
  assert.equal(exported.snapshotId,recovered.archive.snapshotId);
  assert.equal(exported.files.length,a1.files.length);
  // This proves the offline copy does not magically repair the live slot.
  assert.equal(await latest(aID),null);
  const interrupted=join(root,"interrupted-a2");
  renameSync(live(a1.binding),interrupted);
  mkdirSync(live(a1.binding));
  for(const folder of ["Sessions","PCM"])
    for(const name of readdirSync(join(recovery,folder)))
      copyFileSync(join(recovery,folder,name),join(live(a1.binding),name));
  // Rebind only the disposable test adapter to the recovered file set.
  // The original interrupted copy remains intact for inspection.
  const changedNative=readManifest("a2").files.find(file=>file.kind==="ncs");
  assert.deepEqual(hash(fileBytes(interrupted,changedNative)),changedNative.checksum);
  assert.equal((await latest(aID)).revision,1);
  const browser=createSongBrowser(),cold=await readyBrowser(browser);
  assert.equal(cold.rows.length,2);
  assert.ok(browser.setFilter(cold.viewId,title+" absent"));
  const empty=browser.snapshot();
  assert.equal(empty.rows.length,0);
  assert.ok(browser.setFilter(empty.viewId,title));
  const matches=browser.snapshot();
  assert.deepEqual(matches.rows.map(row=>row.name),[title,title]);
  assert.notEqual(matches.rows[0].location,matches.rows[1].location);
  assert.equal(matches.selectedKey,null);
  assert.equal(browser.select(cold.viewId,matches.rows[0].key),false);
  const oldSelection=await select(browser,a1);
  let selection=await select(browser,b1);
  assert.equal(oldSelection.evt("owner-confirmed",oldSelection.seq+1),null);
  assert.equal(selection.take(selection.seq).target.songId,bID);
  assert.equal(selection.take(selection.seq),null);
  selection=await select(browser,a1);
  selection.evt("project-queued",selection.seq+1);
  assert.equal(selection.take(selection.seq+1),null);
  const wrong=createSongBrowser(),oldScan=wrong.beginScan(card),wrongScan=wrong.beginScan("wrong-card");
  assert.equal(wrong.completeScan(oldScan,await records()),false);
  assert.ok(wrong.completeScan(wrongScan,await records()));
  assert.equal(wrong.snapshot().rows.length,0);

  // Readback, not the filename, is the publication boundary.
  const savedMarker=readFileSync(markerPath("b1")),tampered=Buffer.from(savedMarker);
  tampered[tampered.length-1]^=1;writeFileSync(markerPath("b1"),tampered);
  assert.equal((await record("b1")).stage,"unpublished");
  assert.equal(await latest(bID),null);
  writeFileSync(markerPath("b1"),savedMarker);
  const duplicate=join(catalog,"b1.commit.duplicate.json");
  writeFileSync(duplicate,savedMarker,{flag:"wx"});
  assert.equal((await record("b1")).stage,"unpublished");
  assert.equal(await latest(bID),null);
  unlinkSync(duplicate);
  const absent=markerPath("b1")+".missing";
  renameSync(markerPath("b1"),absent);
  assert.equal((await record("b1")).stage,"staged");
  assert.equal(await latest(bID),null);
  renameSync(absent,markerPath("b1"));
  assert.equal((await latest(bID)).revision,1);
  const take=b1.files.find(f=>f.kind==="take"),path=join(live(b1.binding),take.locator.name);
  const original=readFileSync(path),changed=Buffer.from(original);changed[changed.length-1]^=1;
  writeFileSync(path,changed);
  const changedEvidence=await record("b1");
  assert.equal(changedEvidence.stage,"committed");
  assert.equal(changedEvidence.evidence.files.find(f=>f.id==="take").state,"changed");
  assert.equal(changedEvidence.evidence.files.find(f=>f.id==="parts").state,"unverified");
  assert.equal(await latest(bID),null);
  const changedBrowser=await readyBrowser(browser);
  assert.ok(changedBrowser.rows.find(r=>r.songId===bID).openable===false);
  writeFileSync(path,original);
  const missing=path+".missing";
  renameSync(path,missing);
  assert.equal(await latest(bID),null);
  renameSync(missing,path);
  assert.equal((await latest(bID)).revision,1);
  await readyBrowser(browser);
  selection=await select(browser,b1);
  assert.ok(browser.cancelOpen(selection.plan.openId));
  assert.equal(selection.take(selection.seq+1),null);
  console.log("cold publication, named browser and selection rehearsal passed");
}
