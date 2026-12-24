import assert from "node:assert/strict";
import {test} from "node:test";
import {mkdtemp,rm,readFile,writeFile} from "node:fs/promises";
import {join} from "node:path";
import {tmpdir} from "node:os";
import {createHash} from "node:crypto";
import {SONG_FEATURES,verifySongRevision,rebuildSongIndex} from "../../web/song-manifest.js";
import {createSongSaveTransaction} from "../../web/song-save-transaction.js";
import {observeSongFiles} from "../../web/song-file-evidence.js";
import {encodeSongManifest,decodeSongManifest,createSongCommitMarker,observeSongPublication} from "../../web/song-publication.js";

const A="11111111-1111-4111-8111-111111111111";
const binding={libraryId:"card-A",packId:"pack-A",packSlot:4,projectSlot:6};
function fixture(overrides={}){
  const bytes=Buffer.alloc(169092);
  bytes.write("RUSE");bytes.writeUInt32LE(bytes.length,4);bytes.writeUInt32LE(1,8);
  const file={id:"native",kind:"ncs",locator:{space:"project",slot:6,name:"05_Backbeat.ncs"},
    size:bytes.length,checksum:{algorithm:"sha256",value:createHash("sha256").update(bytes).digest("hex")}};
  const features=Object.fromEntries(SONG_FEATURES.map(key=>[key,{state:"absent",files:[]}]));
  features.project={state:"present",files:["native"]};
  const manifest={version:1,songId:A,revision:1,route:"dock",name:"Café / Backbeat",binding:{...binding},
    files:[file],features,...overrides};
  return {bytes,file,manifest};
}
const copy=bytes=>Uint8Array.from(bytes);
const ctx=(sequence,extra={})=>({connected:true,linkEpoch:3,libraryId:"card-A",bindingVerified:true,binding:{...binding},
  sequence,editVersion:6,transport:"stopped",queued:false,recording:false,capture:false,
  destination:"empty",nativeObservation:{state:"empty"},inventory:[],...extra});
function inputs(manifest,markers=[],extra={}){
  const first=encodeSongManifest(manifest);
  return {manifestBytes:first,manifestReadbacks:[copy(first)],markerReadbacks:markers,
    observedBinding:{...manifest.binding},stillCurrent:()=>true,...extra};
}
const permit=m=>({step:"publish",requestId:1,linkEpoch:3,sequence:5,candidate:m,files:[],writes:[],prior:null});
const marker=async m=>createSongCommitMarker(permit(m),encodeSongManifest(m),()=>true);

test("canonical manifest encoding is byte stable and rejects invalid/noncanonical data",()=>{
  const {manifest:m}=fixture();
  const reversed=Object.fromEntries(Object.entries(m).reverse());
  const b=encodeSongManifest(m);
  assert.deepEqual(b,encodeSongManifest(reversed));
  assert.deepEqual(decodeSongManifest(b),m);
  const text=new TextDecoder().decode(b),enc=new TextEncoder();
  for(const bad of [enc.encode(text+"\n"),enc.encode(text.replace('"revision":1','"revision":1,"revision":1')),
    enc.encode(text.replace("Café","Caf\\u00e9")),b.subarray(0,-1),Uint8Array.of(255),new Uint8Array(1024*1024+1)]){
    assert.throws(()=>decodeSongManifest(bad));
  }
  assert.throws(()=>encodeSongManifest({...m,name:" "}));
});
test("marker binds exact manifest bytes, not same title, same revision number or file names",async()=>{
  const {manifest:m}=fixture(),commit=await marker(m);
  assert.ok(commit);
  const result=await observeSongPublication(inputs(m,[commit]));
  assert.equal(result.stage,"committed");
  assert.deepEqual(result.manifest,m);
  assert.equal(result.evidence,undefined);
  for(const changed of [{...m,name:"New title"},{...m,revision:2},
    {...m,binding:{...m.binding,packSlot:5,packId:"pack-B"}},
    {...m,files:m.files.map(f=>({...f,checksum:{algorithm:"sha256",value:"0".repeat(64)}}))}]){
    assert.equal((await observeSongPublication(inputs(changed,[commit]))).stage,"unpublished");
  }
  assert.equal((await observeSongPublication(inputs(m,[commit],{observedBinding:{...binding,libraryId:"card-B"}}))).stage,"unpublished");
});
test("missing marker is staged, torn, duplicate, unverifiable or aliased readback fails closed",async()=>{
  const {manifest:m}=fixture(),commit=await marker(m),bytes=encodeSongManifest(m);
  assert.equal((await observeSongPublication(inputs(m))).stage,"staged");
  for(const markers of [[commit.subarray(0,-1)],[commit,copy(commit)],[new Uint8Array(0)],null]){
    assert.equal((await observeSongPublication(inputs(m,markers))).stage,"unpublished");
  }
  for(const readbacks of [[],[bytes,copy(bytes)],[encodeSongManifest({...m,name:"Different"})]]){
    assert.equal((await observeSongPublication(inputs(m,[commit],{manifestReadbacks:readbacks}))).stage,"unpublished");
  }
  assert.equal((await observeSongPublication(inputs(m,[commit],{manifestBytes:bytes,manifestReadbacks:[bytes]}))).stage,"unpublished");
  assert.equal((await observeSongPublication(inputs(m,[commit],{stillCurrent:()=>false}))).stage,"unpublished");
  let checks=0;
  assert.equal((await observeSongPublication(inputs(m,[commit],{stillCurrent:()=>++checks===1}))).stage,"unpublished");
  checks=0;
  assert.equal((await observeSongPublication(inputs(m,[commit],{stillCurrent:()=>++checks<3}))).stage,"unpublished");
});
test("non-publish permit, changed staged readback or retired lease cannot encode marker",async()=>{
  const {manifest:m}=fixture(),bytes=encodeSongManifest(m);
  assert.equal(await createSongCommitMarker({...permit(m),step:"verify-payload"},bytes,()=>true),null);
  assert.equal(await createSongCommitMarker(permit(m),encodeSongManifest({...m,name:"Wrong"}),()=>true),null);
  assert.equal(await createSongCommitMarker(permit(m),bytes,()=>false),null);
  let checks=0;
  assert.equal(await createSongCommitMarker(permit(m),bytes,()=>++checks===1),null);
  checks=0;
  assert.equal(await createSongCommitMarker(permit(m),bytes,()=>++checks<3),null);
});
test("real SM5 gate: publish marker last, re-read disk, complete only with independent file proof",async()=>{
  const {manifest:m,bytes,file}=fixture(),folder=await mkdtemp(join(tmpdir(),"song-publication-"));
  const stagedPath=join(folder,"stage"),markerPath=join(folder,"commit"),nativePath=join(folder,file.locator.name);
  const gate=createSongSaveTransaction();
  let sequence=0;
  const actualPublication=async(revision=m,markers=[])=>observeSongPublication({
    manifestBytes:await readFile(stagedPath),manifestReadbacks:[await readFile(stagedPath)],
    markerReadbacks:markers,observedBinding:{...revision.binding},stillCurrent:()=>true
  });
  const evidence=async()=>{
    const observed=await observeSongFiles(m,{binding:{...binding},inventory:[file.locator],stillCurrent:()=>true,
      readFile:()=>readFile(nativePath)});
    // Controlled native-only fixture coverage; not generic physical semantics.
    return {...observed,features:Object.fromEntries(Object.entries(m.features).map(([k,f])=>[k,f.state]))};
  };
  try{
    const start=gate.begin({intent:"save",candidate:m,highWater:0,knownSongIds:[],inventoryComplete:true},ctx(sequence));
    assert.equal(start.step,"stage-manifest");
    while(gate.snapshot().state==="pending"){
      const p=gate.permit(ctx(sequence));assert.ok(p);
      let proof;
      switch(p.step){
        case "stage-manifest":{
          await writeFile(stagedPath,encodeSongManifest(m),{flag:"wx"});
          const observed=await actualPublication();
          assert.equal(observed.stage,"staged");
          proof=observed;break;
        }
        case "audio":case "sidecars":proof={files:[]};break;
        case "native":
          await writeFile(nativePath,bytes,{flag:"wx"});
          proof={native:"saved-and-observed",files:(await evidence()).files};break;
        case "verify-payload":{
          const staged=await actualPublication();
          proof={...staged,evidence:await evidence()};
          assert.equal(rebuildSongIndex([proof],{libraryId:"card-A"}).songs.length,0);
          break;
        }
        case "publish":{
          const commit=await createSongCommitMarker(p,await readFile(stagedPath),()=>true);
          assert.ok(commit);
          await writeFile(markerPath,commit,{flag:"wx"});
          const observed=await actualPublication(m,[await readFile(markerPath)]);
          assert.equal(observed.stage,"committed");
          assert.equal(verifySongRevision(observed).state,"wrong-binding"); // no fabricated evidence
          proof={...observed,evidence:await evidence()};break;
        }
        default:assert.fail(p.step);
      }
      const result=gate.accept({requestId:p.requestId,step:p.step,sequence:++sequence,proof},ctx(sequence));
      assert.notEqual(result.state,"incomplete",JSON.stringify(result));
    }
    assert.equal(gate.snapshot().state,"complete");
    const cold={...await actualPublication(m,[await readFile(markerPath)]),evidence:await evidence()};
    assert.equal(rebuildSongIndex([cold],{libraryId:"card-A"}).songs[0].latest.revision,1);
    const altered=Buffer.from(bytes);altered[20]^=1;await writeFile(nativePath,altered);
    const stale={...await actualPublication(m,[await readFile(markerPath)]),evidence:await evidence()};
    assert.equal(stale.stage,"committed"); // committed metadata, but changed native bytes
    assert.equal(rebuildSongIndex([stale],{libraryId:"card-A"}).songs[0].latest,null);
  }finally{await rm(folder,{recursive:true,force:true});}
});

test("interrupted next revision cannot use its predecessor marker or revive the old native bytes",async()=>{
  const {manifest:old,bytes}=fixture(),oldCommit=await marker(old);
  const replacement=Buffer.from(bytes);replacement[22]^=1;
  const next={...structuredClone(old),revision:2,name:"New draft"};
  next.files[0].checksum.value=createHash("sha256").update(replacement).digest("hex");
  const ev=async(m,currentBytes)=>{
    const files=await observeSongFiles(m,{binding:{...binding},inventory:[m.files[0].locator],
      stillCurrent:()=>true,readFile:async()=>currentBytes});
    return {...files,features:Object.fromEntries(Object.entries(m.features).map(([key,f])=>[key,f.state]))};
  };
  const first={...await observeSongPublication(inputs(old,[oldCommit])),evidence:await ev(old,bytes)};
  const staged={...await observeSongPublication(inputs(next,[oldCommit])),evidence:await ev(next,replacement)};
  assert.equal(staged.stage,"unpublished");
  assert.equal(rebuildSongIndex([first,staged],{libraryId:"card-A"}).songs[0].latest.revision,1);
  const oldNativeOverwritten={...first,evidence:await ev(old,replacement)};
  assert.equal(rebuildSongIndex([oldNativeOverwritten,staged],{libraryId:"card-A"}).songs[0].latest,null);
  const good={...await observeSongPublication(inputs(next,[await marker(next)])),evidence:await ev(next,replacement)};
  assert.equal(rebuildSongIndex([oldNativeOverwritten,good],{libraryId:"card-A"}).songs[0].latest.revision,2);
});
