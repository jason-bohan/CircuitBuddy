import assert from "node:assert/strict";
import {test} from "node:test";
import {mkdtempSync,mkdirSync,writeFileSync,readFileSync,readdirSync,existsSync,rmSync,symlinkSync,unlinkSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {createHash} from "node:crypto";
import {crc32} from "node:zlib";
import {spawnSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import {SONG_FEATURES,rebuildSongIndex} from "../../web/song-manifest.js";
import {deriveSongDependencyDraft,observeSongFiles} from "../../web/song-file-evidence.js";
import {encodeSongManifest,createSongCommitMarker,observeSongPublication} from "../../web/song-publication.js";
import {observeRetainedSong,retainCopiedSong,draftCopiedSong,duplicateCopiedSong} from "../../tools/song_snapshot.mjs";
import {decodeSongTitleRecord} from "../../web/song-title-record.js";
import {verifyRetainedSongSnapshot,createSongSaveTransaction} from "../../web/song-save-transaction.js";

const cli=fileURLToPath(new URL("../../tools/song_snapshot.mjs",import.meta.url));
const run=(...args)=>spawnSync(process.execPath,[cli,...args],{encoding:"utf8",timeout:5000});
function fixture(){
  const root=mkdtempSync(join(tmpdir(),"cb-song-snapshot-")),pack=join(root,"copied-pack"),dest=join(root,"backup");
  mkdirSync(join(pack,"Sessions"),{recursive:true});mkdirSync(join(pack,"PCM"));
  const native=Buffer.alloc(169092);native.write("RUSE");native.writeUInt32LE(native.length,4);native.writeUInt32LE(1,8);native.fill(4,0x28cec,0x28cec+8);
  const sample=Buffer.alloc(48);sample.write("RIFF");sample.writeUInt32LE(40,4);sample.write("WAVEfmt ",8);
  sample.writeUInt32LE(16,16);sample.writeUInt16LE(1,20);sample.writeUInt16LE(1,22);
  sample.writeUInt32LE(48000,24);sample.writeUInt32LE(96000,28);sample.writeUInt16LE(2,32);
  sample.writeUInt16LE(16,34);sample.write("data",36);sample.writeUInt32LE(4,40);
  const files=[
    {id:"native",kind:"ncs",locator:{space:"project",slot:6,name:"05_Test.ncs"},size:native.length,
      checksum:{algorithm:"sha256",value:createHash("sha256").update(native).digest("hex")}},
    {id:"sample",kind:"sample",locator:{space:"pcm",slot:4,name:"04_Sample.wav"},size:sample.length,
      checksum:{algorithm:"crc32",value:crc32(sample).toString(16).padStart(8,"0")}}
  ];
  const features=Object.fromEntries(SONG_FEATURES.map(key=>[key,{state:"absent",files:[]}]));
  features.project={state:"present",files:["native"]};features.samples={state:"present",files:["sample"]};
  const manifest={version:1,songId:"11111111-1111-4111-8111-111111111111",revision:1,route:"dock",name:"Same title",
    binding:{libraryId:"card-A",packId:"pack-A",packSlot:4,projectSlot:6},files,features};
  const expected=join(root,"expected.json"),nativePath=join(pack,"Sessions","05_Test.ncs"),samplePath=join(pack,"PCM","04_Sample.wav");
  writeFileSync(expected,encodeSongManifest(manifest));writeFileSync(nativePath,native);writeFileSync(samplePath,sample);
  return {root,pack,dest,expected,manifest,native,sample,nativePath,samplePath};
}
const retain=f=>run("retain-copy",f.pack,f.expected,f.dest);
const verify=f=>run("verify",f.expected,f.dest);
test("portable copied-song snapshot verifies after source bytes change, with actual retained gate proof",async()=>{
  const f=fixture();try{
    let r=retain(f);assert.equal(r.status,0,r.stderr);
    assert.deepEqual(readdirSync(f.dest).sort(),["archive.json","dep-000","dep-001"]);
    assert.deepEqual(readFileSync(f.nativePath),f.native);
    assert.deepEqual(readFileSync(f.samplePath),f.sample);
    const receipt=await observeRetainedSong(f.manifest,f.dest);
    assert.equal(verifyRetainedSongSnapshot(f.manifest,receipt).state,"retained-verified");
    const changed=Buffer.from(f.native);changed[20]=7;writeFileSync(f.nativePath,changed);
    r=verify(f);assert.equal(r.status,0,r.stderr);
    assert.match(r.stdout,/offline-copy-not-live/);
    const wrong={...f.manifest,revision:2};writeFileSync(f.expected,encodeSongManifest(wrong));
    r=verify(f);assert.notEqual(r.status,0);
    writeFileSync(f.expected,encodeSongManifest(f.manifest));
    const backup=join(f.dest,"dep-000"),altered=readFileSync(backup);altered[20]^=1;writeFileSync(backup,altered);
    assert.notEqual(verify(f).status,0);
  }finally{rmSync(f.root,{recursive:true,force:true});}
});
test("export verified retained dependencies to a fresh local tree even after source changes",()=>{
  const f=fixture();try{
    assert.equal(retain(f).status,0);
    const old=readFileSync(join(f.dest,"archive.json")),changed=Buffer.from(f.native);
    changed[20]^=1;writeFileSync(f.nativePath,changed);
    const output=join(f.root,"recovered");
    const r=run("export-recovery",f.expected,f.dest,output);
    assert.equal(r.status,0,r.stderr);
    const report=JSON.parse(r.stdout);
    assert.equal(report.state,"recovery-copy-verified");
    assert.equal(report.scope,"offline-copy-not-live");
    assert.equal(report.snapshotId,JSON.parse(old).snapshotId);
    assert.equal(report.songId,f.manifest.songId);
    assert.equal(report.revision,1);
    assert.equal(report.files.length,2);
    assert.ok(report.files.every(file=>file.state==="verified"));
    assert.equal(report.complete,undefined);
    assert.deepEqual(readFileSync(join(output,"Sessions","05_Test.ncs")),f.native);
    assert.deepEqual(readFileSync(join(output,"PCM","04_Sample.wav")),f.sample);
    assert.deepEqual(readFileSync(f.nativePath),changed);
    assert.deepEqual(readFileSync(join(f.dest,"archive.json")),old);
    assert.equal(verify(f).status,0);
    // A second export is forbidden even if the same bytes are already there.
    assert.notEqual(run("export-recovery",f.expected,f.dest,output).status,0);
    assert.deepEqual(readFileSync(join(output,"Sessions","05_Test.ncs")),f.native);
  }finally{rmSync(f.root,{recursive:true,force:true});}
});
test("recovery export refuses wrong revision, corrupted objects and unsafe destination before writing",()=>{
  const f=fixture();try{
    assert.equal(retain(f).status,0);
    const output=join(f.root,"recovered"),nested=join(f.dest,"nested");
    assert.notEqual(run("export-recovery",f.expected,f.dest,nested).status,0);
    assert.equal(existsSync(nested),false);
    const wrong={...f.manifest,revision:2};writeFileSync(f.expected,encodeSongManifest(wrong));
    assert.notEqual(run("export-recovery",f.expected,f.dest,output).status,0);
    assert.equal(existsSync(output),false);
    writeFileSync(f.expected,encodeSongManifest(f.manifest));
    const path=join(f.dest,"dep-001"),original=readFileSync(path),altered=Buffer.from(original);
    altered[44]^=1;writeFileSync(path,altered);
    assert.notEqual(run("export-recovery",f.expected,f.dest,output).status,0);
    assert.equal(existsSync(output),false);
    writeFileSync(path,original);
    assert.notEqual(run("export-recovery",f.expected,f.dest,f.pack).status,0);
    assert.deepEqual(readFileSync(f.nativePath),f.native);
    symlinkSync(f.pack,output,"dir");
    assert.notEqual(run("export-recovery",f.expected,f.dest,output).status,0);
    assert.deepEqual(readFileSync(f.samplePath),f.sample);
  }finally{rmSync(f.root,{recursive:true,force:true});}
});

test("legacy retained objects cannot export mismatched or nonportable filenames",()=>{
  for(const name of ["04_Wrong.ncs","05_Unportable?.ncs"]){
    const f=fixture();try{
      f.manifest.files[0].locator.name=name;
      assembleLegacySnapshot(f,f.native,f.sample);
      // Opaque retained keys can still describe the expected revision, but
      // neither name is safe to materialize at the intended physical slot.
      assert.equal(verify(f).status,0);
      const output=join(f.root,"recovered"),r=run("export-recovery",f.expected,f.dest,output);
      assert.notEqual(r.status,0);
      assert.match(r.stderr,/Unsafe or unsupported recovery locator/);
      assert.equal(existsSync(output),false);
    }finally{rmSync(f.root,{recursive:true,force:true});}
  }
});

test("changed/missing/duplicate source or symlink refuses before creating destination",()=>{
  for(const mutate of [
    f=>{const v=Buffer.from(f.sample);v[44]^=1;writeFileSync(f.samplePath,v);},
    f=>unlinkSync(f.nativePath),
    f=>writeFileSync(join(f.pack,"PCM","04_Other.wav"),f.sample),
    f=>{unlinkSync(f.samplePath);const outside=join(f.root,"outside.wav");writeFileSync(outside,f.sample);symlinkSync(outside,f.samplePath);}
  ]){
    const f=fixture();try{mutate(f);const r=retain(f);assert.notEqual(r.status,0,r.stdout);assert.equal(existsSync(f.dest),false);}
    finally{rmSync(f.root,{recursive:true,force:true});}
  }
});
test("never overwrite existing destination or write into copied source tree",()=>{
  const f=fixture();try{
    mkdirSync(f.dest);writeFileSync(join(f.dest,"keep"),"untouched");
    assert.notEqual(retain(f).status,0);
    assert.equal(readFileSync(join(f.dest,"keep"),"utf8"),"untouched");
    const nested=join(f.pack,"backup");
    assert.notEqual(run("retain-copy",f.pack,f.expected,nested).status,0);
    assert.equal(existsSync(nested),false);
  }finally{rmSync(f.root,{recursive:true,force:true});}
});
test("partial, missing, symlinked or ambiguous archive is never a retained proof",()=>{
  const f=fixture();try{
    mkdirSync(f.dest);writeFileSync(join(f.dest,"dep-000"),f.native);
    assert.notEqual(verify(f).status,0);
    rmSync(f.dest,{recursive:true});assert.equal(retain(f).status,0);
    const archive=join(f.dest,"archive.json"),original=readFileSync(archive);
    const bad=JSON.parse(original);bad.entries[1].key=bad.entries[0].key;
    writeFileSync(archive,JSON.stringify(bad));assert.notEqual(verify(f).status,0);
    writeFileSync(archive,original);
    unlinkSync(join(f.dest,"dep-001"));symlinkSync(f.samplePath,join(f.dest,"dep-001"));
    assert.notEqual(verify(f).status,0);
  }finally{rmSync(f.root,{recursive:true,force:true});}
});

test("retain-copy refuses a correctly hashed native project whose assigned slot is omitted",()=>{
  const f=fixture();
  try{
    const native=Buffer.from(f.native);native[0x28cec]=9;
    writeFileSync(f.nativePath,native);
    f.manifest.files[0].checksum.value=createHash("sha256").update(native).digest("hex");
    writeFileSync(f.expected,encodeSongManifest(f.manifest));
    const r=retain(f);
    assert.notEqual(r.status,0);
    assert.match(r.stderr,/base-track-1-missing-manifest-audio/);
    assert.equal(existsSync(f.dest),false);
  }finally{rmSync(f.root,{recursive:true,force:true});}
});

test("retain-copy refuses a correctly hashed native project whose active Sample Flip file is omitted",()=>{
  const f=fixture();
  try{
    const native=Buffer.from(f.native),at=0x2e4+7*0x5140+7*0xa28+31*8;
    native[at+2]=0x20;native[at+5]=9;
    writeFileSync(f.nativePath,native);
    f.manifest.files[0].checksum.value=createHash("sha256").update(native).digest("hex");
    writeFileSync(f.expected,encodeSongManifest(f.manifest));
    const r=retain(f);
    assert.notEqual(r.status,0);
    assert.match(r.stderr,/flip-track-8-pattern-8-step-32-missing-manifest-audio/);
    assert.equal(existsSync(f.dest),false);
  }finally{rmSync(f.root,{recursive:true,force:true});}
});

// An older or externally assembled snapshot can contain a canonical archive
// and independently expected hashes for bytes that are not a safe dependency
// tree. The cold verification entry point must not trust the prior writer.
function assembleLegacySnapshot(f,native,sample){
  f.manifest.files[0].checksum.value=createHash("sha256").update(native).digest("hex");
  f.manifest.files[1].checksum.value=crc32(sample).toString(16).padStart(8,"0");
  writeFileSync(f.expected,encodeSongManifest(f.manifest));
  mkdirSync(f.dest);
  const entries=f.manifest.files.map((file,i)=>({file,key:"dep-"+String(i).padStart(3,"0")}));
  writeFileSync(join(f.dest,"dep-000"),native);writeFileSync(join(f.dest,"dep-001"),sample);
  writeFileSync(join(f.dest,"archive.json"),JSON.stringify({kind:"retained-snapshot",
    snapshotId:"legacy-copy",manifest:f.manifest,entries}));
}
for(const [label,mutate,reason] of [
  ["omitted base sample",(_f,native)=>{native[0x28cec]=9;},"base-track-1-missing-manifest-audio"],
  ["omitted flip sample",(_f,native)=>{const at=0x2e4+7*0x5140+7*0xa28+31*8;native[at+2]=32;native[at+5]=9;},"flip-track-8-pattern-8-step-32-missing-manifest-audio"],
  ["unsupported native header",(_f,native)=>{native.writeUInt32LE(2,8);},"unsupported or incomplete RUSE v1"],
  ["orphan take",(f)=>{f.manifest.files[1].kind="take";},"no-verified-parts-reference"],
  ["malformed WAV",(_f,_native,sample)=>{sample.writeUInt32LE(9999,40);},"truncated sample chunk"],
]){
  test("cold verify refuses matching hashes for "+label,()=>{
    const f=fixture();
    try{
      const native=Buffer.from(f.native),sample=Buffer.from(f.sample);mutate(f,native,sample);
      assembleLegacySnapshot(f,native,sample);
      const before=readFileSync(join(f.dest,"archive.json"));
      const r=verify(f);assert.notEqual(r.status,0);assert.ok(r.stderr.includes(reason),r.stderr);
      assert.deepEqual(readFileSync(join(f.dest,"archive.json")),before);
    }finally{rmSync(f.root,{recursive:true,force:true});}
  });
}

function gridFxFixture(){
  const f=fixture(),bank=Buffer.alloc(112);
  // Settings bytes only; distinguish every seven-byte pad, including pad 16.
  for(let pad=0;pad<16;pad++){bank[pad*7]=2;bank[pad*7+1]=pad%8;}
  bank.copy(f.native,0x2909c);
  f.manifest.files[0].checksum.value=createHash("sha256").update(f.native).digest("hex");
  writeFileSync(f.nativePath,f.native);
  writeFileSync(f.expected,encodeSongManifest(f.manifest));
  const bankDir=join(f.pack,"GridFx"),bankPath=join(bankDir,"00_GRIDFX.ncg");
  mkdirSync(bankDir);writeFileSync(bankPath,bank);
  return {...f,bank,bankDir,bankPath};
}
const gridEvidence=(f,pack=f.pack)=>run("gridfx-evidence",pack,f.expected);
function observedBank(f,pack){
  const r=gridEvidence(f,pack);assert.equal(r.status,0,r.stderr);
  return JSON.parse(r.stdout);
}
test("same project in two offline packs distinguishes exact Grid FX bytes from a different bank",()=>{
  const f=gridFxFixture();try{
    const other=join(f.root,"other-pack");
    for(const dir of ["Sessions","PCM","GridFx"])mkdirSync(join(other,dir),{recursive:true});
    writeFileSync(join(other,"Sessions","05_Test.ncs"),f.native);
    writeFileSync(join(other,"PCM","04_Sample.wav"),f.sample);
    const otherBank=Buffer.from(f.bank);otherBank[111]^=1;
    writeFileSync(join(other,"GridFx","00_GRIDFX.ncg"),otherBank);
    const a=observedBank(f),b=observedBank(f,other);
    assert.equal(a.state,"exact-bank-byte-match");assert.equal(b.state,"bank-byte-mismatch");
    assert.equal(a.scope,"gridfx-bank-bytes-only");assert.equal(a.version,1);
    assert.equal(a.hardwarePrecedence,"unverified");assert.equal(b.hardwarePrecedence,"unverified");
    assert.deepEqual(a.project,b.project);assert.deepEqual(a.embedded,b.embedded);
    assert.equal(a.embedded.sha256,a.packBank.sha256);
    assert.equal(b.packBank.sha256,createHash("sha256").update(otherBank).digest("hex"));
    assert.notEqual(b.embedded.sha256,b.packBank.sha256);
    assert.deepEqual(readFileSync(f.nativePath),f.native);
    assert.deepEqual(readFileSync(f.bankPath),f.bank);
    assert.deepEqual(readFileSync(join(other,"GridFx","00_GRIDFX.ncg")),otherBank);
  }finally{rmSync(f.root,{recursive:true,force:true});}
});
test("missing, alternate, malformed, ambiguous and symlinked Grid FX banks never imply defaults or match",()=>{
  for(const [mutate,state] of [
    [f=>unlinkSync(f.bankPath),"bank-missing"],
    [f=>rmSync(f.bankDir,{recursive:true}),"bank-missing"],
    [f=>{unlinkSync(f.bankPath);writeFileSync(join(f.bankDir,"01_OTHER.ncg"),f.bank);},"bank-unsupported"],
    [f=>writeFileSync(f.bankPath,f.bank.subarray(0,111)),"bank-unsupported"],
    [f=>writeFileSync(f.bankPath,Buffer.alloc(113)),"bank-unsupported"],
    [f=>writeFileSync(join(f.bankDir,"01_OTHER.ncg"),f.bank),"bank-ambiguous"],
    [f=>{unlinkSync(f.bankPath);const outside=join(f.root,"outside.ncg");writeFileSync(outside,f.bank);symlinkSync(outside,f.bankPath);},"bank-unverified"],
    [f=>{rmSync(f.bankDir,{recursive:true});const outside=join(f.root,"other-gridfx");mkdirSync(outside);writeFileSync(join(outside,"00_GRIDFX.ncg"),f.bank);symlinkSync(outside,f.bankDir,"dir");},"bank-unverified"]
  ]){
    const f=gridFxFixture();try{
      mutate(f);const actual=observedBank(f);
      assert.equal(actual.state,state);assert.equal(actual.packBank,null);
      assert.equal(actual.hardwarePrecedence,"unverified");
    }finally{rmSync(f.root,{recursive:true,force:true});}
  }
});
test("Grid FX evidence refuses mismatched native revision even when embedded bank still matches",()=>{
  const f=gridFxFixture();try{
    const changed=Buffer.from(f.native);changed[20]^=1;writeFileSync(f.nativePath,changed);
    assert.equal(observedBank(f).state,"project-unverified");
    writeFileSync(f.nativePath,f.native);
    writeFileSync(join(f.pack,"Sessions","05_Other.ncs"),f.native);
    assert.equal(observedBank(f).state,"project-unverified");
    unlinkSync(join(f.pack,"Sessions","05_Other.ncs"));
    const unsupported=Buffer.from(f.native);unsupported.writeUInt32LE(2,8);
    writeFileSync(f.nativePath,unsupported);
    f.manifest.files[0].checksum.value=createHash("sha256").update(unsupported).digest("hex");
    writeFileSync(f.expected,encodeSongManifest(f.manifest));
    assert.equal(observedBank(f).state,"project-unverified");
    const malformed=Buffer.from(f.native);malformed[0]|=128;
    writeFileSync(f.nativePath,malformed);
    f.manifest.files[0].checksum.value=createHash("sha256").update(malformed).digest("hex");
    writeFileSync(f.expected,encodeSongManifest(f.manifest));
    assert.equal(observedBank(f).state,"project-unverified");
    writeFileSync(f.nativePath,f.native);
    f.manifest.files[0].checksum.value=createHash("sha256").update(f.native).digest("hex");
    writeFileSync(f.expected,encodeSongManifest(f.manifest));
    unlinkSync(f.nativePath);
    const outside=join(f.root,"outside.ncs");writeFileSync(outside,f.native);
    symlinkSync(outside,f.nativePath);
    assert.equal(observedBank(f).state,"project-unverified");
  }finally{rmSync(f.root,{recursive:true,force:true});}
});
test("Grid FX inspection never reads PCM contents or claims sample coverage",()=>{
  const f=gridFxFixture();try{
    unlinkSync(f.samplePath);symlinkSync(join(f.root,"missing.wav"),f.samplePath);
    const result=observedBank(f);
    assert.equal(result.state,"exact-bank-byte-match");
    assert.equal(result.scope,"gridfx-bank-bytes-only");
    assert.equal(result.hardwarePrecedence,"unverified");
    assert.notEqual(retain(f).status,0);
  }finally{rmSync(f.root,{recursive:true,force:true});}
});
test("v1 retained byte receipt does not become a Grid FX compatibility certificate",()=>{
  const f=gridFxFixture();try{
    assert.equal(retain(f).status,0);assert.equal(verify(f).status,0);
    const changed=Buffer.from(f.bank);changed[0]^=1;writeFileSync(f.bankPath,changed);
    assert.equal(observedBank(f).state,"bank-byte-mismatch");
    const receipt=verify(f);assert.equal(receipt.status,0);
    assert.match(receipt.stdout,/offline-copy-not-live/);
    assert.doesNotMatch(receipt.stdout,/exact-bank-byte-match/);
    assert.deepEqual(readdirSync(f.dest).sort(),["archive.json","dep-000","dep-001"]);
  }finally{rmSync(f.root,{recursive:true,force:true});}
});

function draftIdentity(f){
  const {songId,revision,name,binding}=f.manifest;
  const path=join(f.root,"draft-identity.json");
  writeFileSync(path,JSON.stringify({songId,revision,name,binding}));
  return path;
}
function draftSidecar(kind,generation,take){
  const part=kind==="cbpt";
  const body=Buffer.alloc(part?8+14*3+88+48:27);
  body.write(part?"CBP1":"CBK1");body[4]=part?2:1;body[5]=part?40:1;
  body.writeUInt16LE(generation,6);
  if(part){
    for(let i=0;i<14;i++)body[8+i*3]=1;
    const rack=8+14*3;body[rack+11]=2;body[rack+22]=3;
    const refs=rack+88;body[refs]=12+1;body.writeUIntLE(take.length,refs+1,3);
    body.writeUInt32LE(crc32(take),refs+4);
  }else{
    body.writeUInt16LE(1234,8);body[25]=128;
  }
  return metadataWave(kind,body);
}
function metadataWave(kind,body){
  const end=44+body.length+(body.length&1),wave=Buffer.alloc(end+4808);
  wave.write("RIFF");wave.writeUInt32LE(wave.length-8,4);wave.write("WAVEfmt ",8);
  wave.writeUInt32LE(16,16);wave.writeUInt16LE(1,20);wave.writeUInt16LE(1,22);
  wave.writeUInt32LE(48000,24);wave.writeUInt32LE(96000,28);
  wave.writeUInt16LE(2,32);wave.writeUInt16LE(16,34);
  wave.write(kind,36);wave.writeUInt32LE(body.length,40);body.copy(wave,44);
  wave.write("data",end);wave.writeUInt32LE(4800,end+4);
  return wave;
}
function draftFixture(){
  const f=fixture(),pcm=join(f.pack,"PCM"),identity=draftIdentity(f);
  const native=Buffer.from(f.native),at=0x2e4+7*0x5140+7*0xa28+31*8;
  native[at+2]=32;native[at+5]=99;writeFileSync(f.nativePath,native);
  writeFileSync(join(pcm,"99_Flip.wav"),f.sample);
  writeFileSync(join(pcm,"12_CB Take 01.wav"),f.sample);
  writeFileSync(join(pcm,"10_CB Parts 06-9999.wav"),draftSidecar("cbpt",9999,f.sample));
  writeFileSync(join(pcm,"11_CB Parts 06-0001.wav"),draftSidecar("cbpt",1,f.sample));
  writeFileSync(join(pcm,"15_CB Knobs 06-0003.wav"),draftSidecar("cbks",3));
  writeFileSync(join(pcm,"16_CB Parts 07-0002.wav"),draftSidecar("cbpt",2,f.sample));
  return {...f,pcm,identity};
}
for(const [slot,name] of [["04","Sample"],["99","Flip"]]){
  for(const label of ["CB Title 06-0001",name]){
    test("draft-copy rejects title metadata in "+slot+"_"+label+".wav",()=>{
      const f=draftFixture();
      try{
        const body=Buffer.alloc(80);
        body.write("CBN1");body.set([1,4,5,4],4);
        body.writeUInt32LE(crc32(readFileSync(f.nativePath)),8);
        body.write("Song",12);body.writeUInt32LE(crc32(body.subarray(0,76)),76);
        unlinkSync(join(f.pcm,slot+"_"+name+".wav"));
        const path=join(f.pcm,slot+"_"+label+".wav");
        writeFileSync(path,metadataWave("cbnm",body));
        const r=run("draft-copy",f.pack,f.identity);
        assert.notEqual(r.status,0);assert.equal(r.stdout,"");
        assert.match(r.stderr,/sidecar is not a sample/);
        // Identical silent PCM with an unrelated RIFF chunk remains audio.
        writeFileSync(path,metadataWave("JUNK",body));
        const ok=run("draft-copy",f.pack,f.identity);
        assert.equal(ok.status,0,ok.stderr);
      }finally{rmSync(f.root,{recursive:true,force:true});}
    });
  }
}
test("draft-copy derives exact native, flipped sample, wrapping Parts and knob archive and take bytes",()=>{
  const f=draftFixture();try{
    const before=readdirSync(f.pcm).map(name=>[name,readFileSync(join(f.pcm,name))]);
    const r=run("draft-copy",f.pack,f.identity);
    assert.equal(r.status,0,r.stderr);
    const report=JSON.parse(r.stdout),m=report.manifest;
    assert.equal(report.state,"dependency-draft");
    assert.equal(report.scope,"offline-copy-not-live");
    assert.equal(report.stage,"unpublished");
    assert.deepEqual(m.binding,f.manifest.binding);
    assert.deepEqual(m.files.map(x=>x.locator.name).sort(),[
      "04_Sample.wav","05_Test.ncs","11_CB Parts 06-0001.wav","12_CB Take 01.wav","15_CB Knobs 06-0003.wav","99_Flip.wav"
    ].sort());
    assert.ok(report.files.every(x=>x.state==="verified"));
    assert.equal(m.features.fx.state,"unsupported");
    assert.equal(m.features.arrangement.state,"unsupported");
    assert.ok(m.features.samples.files.length===2);
    assert.equal(m.features.takes.files.length,2);
    assert.equal(m.files.find(x=>x.kind==="cbpt").generation,1);
    assert.deepEqual(readdirSync(f.pcm).map(name=>[name,readFileSync(join(f.pcm,name))]),before);
    assert.equal(existsSync(f.dest),false);
    writeFileSync(f.expected,encodeSongManifest(m));
    assert.notEqual(retain(f).status,0,"draft is not a complete retained song");
  }finally{rmSync(f.root,{recursive:true,force:true});}
});
test("draft-copy refuses missing flip, corrupt newest archive, tied generation and changed take",()=>{
  for(const change of [
    f=>unlinkSync(join(f.pcm,"99_Flip.wav")),
    f=>writeFileSync(join(f.pcm,"11_CB Parts 06-0001.wav"),draftSidecar("cbpt",2,f.sample)),
    f=>writeFileSync(join(f.pcm,"17_CB Parts 06-0001.wav"),draftSidecar("cbpt",1,f.sample)),
    f=>{const take=Buffer.from(f.sample);take[44]^=1;writeFileSync(join(f.pcm,"12_CB Take 01.wav"),take);},
    f=>writeFileSync(join(f.pcm,"04_Duplicate.wav"),f.sample),
  ]){
    const f=draftFixture();try{
      change(f);const r=run("draft-copy",f.pack,f.identity);
      assert.notEqual(r.status,0);assert.equal(r.stdout,"");assert.equal(existsSync(f.dest),false);
    }finally{rmSync(f.root,{recursive:true,force:true});}
  }
});
test("draft-copy deduplicates a take also referenced by native PCM and does not assume absence",()=>{
  const f=draftFixture();try{
    const native=readFileSync(f.nativePath);native[0x28cec]=12;writeFileSync(f.nativePath,native);
    unlinkSync(join(f.pcm,"15_CB Knobs 06-0003.wav"));
    const r=run("draft-copy",f.pack,f.identity);
    assert.equal(r.status,0,r.stderr);
    const {manifest:m}=JSON.parse(r.stdout);
    assert.equal(m.files.filter(x=>x.locator.space==="pcm"&&x.locator.slot===12).length,1);
    const take=m.files.find(x=>x.kind==="take");
    assert.ok(m.features.samples.files.includes(take.id));
    assert.ok(m.features.takes.files.includes(take.id));
    assert.equal(m.features.buddyPlayKnobs.state,"unsupported");
    assert.ok(Object.values(m.features).every(x=>x.state!=="absent"));
  }finally{rmSync(f.root,{recursive:true,force:true});}
});

test("draft refuses a source changed between initial discovery and independent reread",async()=>{
  const f=fixture();try{
    const {songId,revision,name,binding}=f.manifest;
    const identity={songId,revision,name,binding},inventory=f.manifest.files.map(file=>file.locator);
    let reads=0;
    await assert.rejects(deriveSongDependencyDraft(identity,{binding,inventory,stillCurrent:()=>true,
      readFile:locator=>{
        if(locator.space==="project")return f.native;
        const bytes=Buffer.from(f.sample);
        if(++reads===2)bytes[44]^=1;
        return bytes;
      }}),/dependency draft failed readback/);
    assert.equal(reads,2);
    let current=true;
    await assert.rejects(deriveSongDependencyDraft(identity,{binding,inventory,stillCurrent:()=>current,
      readFile:locator=>{
        if(locator.space==="project")return f.native;
        current=false;
        return f.sample;
      }}),/changed copied file/);
  }finally{rmSync(f.root,{recursive:true,force:true});}
});

function duplicateFixture(){
  const f=draftFixture();
  // The take serves both a local Resample lane and native base/Flip PCM.
  const native=readFileSync(f.nativePath);native[0x28cec]=12;
  native[0x2e4+2]=1;native[0x2e4+5]=12;
  // A dormant slot byte must not be interpreted or edited.
  native[0x2e4+8+5]=12;
  writeFileSync(f.nativePath,native);
  const result=run("draft-copy",f.pack,f.identity);assert.equal(result.status,0,result.stderr);
  const source=JSON.parse(result.stdout).manifest;
  for(const feature of Object.values(source.features))if(feature.state==="unsupported")feature.state="absent";
  source.features.engineAssignments.state="present";source.features.buddyPlayKnobs.state="present";
  writeFileSync(f.expected,encodeSongManifest(source));
  const proposed={songId:"22222222-2222-4222-8222-222222222222",name:"Duplicate",projectSlot:9};
  const proposal=join(f.root,"copy-identity.json");writeFileSync(proposal,JSON.stringify(proposed));
  return {...f,source,proposed,proposal,native};
}
test("offline duplicate allocates independent Parts, Knobs and takes without overwriting source slots",()=>{
  const f=duplicateFixture();try{
    const r=run("duplicate-copy",f.pack,f.expected,f.proposal,f.dest);
    assert.equal(r.status,0,r.stderr);
    const report=JSON.parse(r.stdout);
    assert.equal(report.state,"duplicate-copy-verified");
    assert.equal(report.scope,"offline-copy-not-live");assert.equal(report.stage,"unpublished");
    const b=report.candidate;
    assert.equal(b.songId,f.proposed.songId);assert.equal(b.revision,1);
    assert.equal(b.binding.projectSlot,9);
    assert.deepEqual(report.original,f.source);
    const take=b.files.find(x=>x.kind==="take"),parts=b.files.find(x=>x.kind==="cbpt"),knobs=b.files.find(x=>x.kind==="cbks");
    assert.equal(take.locator.slot,0);assert.equal(parts.locator.slot,1);assert.equal(knobs.locator.slot,2);
    assert.equal(parts.locator.name,"01_CB Parts 09-0001.wav");
    assert.equal(knobs.locator.name,"02_CB Knobs 09-0003.wav");
    const copied=readFileSync(join(f.dest,"Sessions","08_Duplicate.ncs"));
    const expectedNative=Buffer.from(f.native);expectedNative[0x28cec]=0;expectedNative[0x2e4+5]=0;
    assert.deepEqual(copied,expectedNative,"only the two active native references change");
    assert.equal(copied[0x2e4+8+5],12);
    const expectedParts=readFileSync(join(f.pcm,"11_CB Parts 06-0001.wav"));
    expectedParts[44+expectedParts.readUInt32LE(40)-48]=1;
    assert.deepEqual(readFileSync(join(f.dest,"PCM",parts.locator.name)),expectedParts,
      "only the exact assigned-take reference byte changes");
    assert.deepEqual(readFileSync(join(f.dest,"PCM",knobs.locator.name)),
      readFileSync(join(f.pcm,"15_CB Knobs 06-0003.wav")));
    assert.deepEqual(readFileSync(join(f.dest,"PCM",take.locator.name)),f.sample);
    assert.equal(readdirSync(join(f.dest,"PCM")).filter(name=>name.endsWith("_Sample.wav")).length,1);
    assert.deepEqual(readFileSync(join(f.dest,"Sessions","05_Test.ncs")),f.native);
    assert.deepEqual(readFileSync(f.nativePath),f.native);
    assert.equal(run("duplicate-copy",f.pack,f.expected,f.proposal,f.dest).status,1);
  }finally{rmSync(f.root,{recursive:true,force:true});}
});

test("cold duplicate and original resolve exact independent WAV and archive references",()=>{
  const f=duplicateFixture();try{
    const result=run("duplicate-copy",f.pack,f.expected,f.proposal,f.dest);
    assert.equal(result.status,0,result.stderr);
    const {original,candidate,candidateFiles,originalFiles}=JSON.parse(result.stdout);
    assert.ok([...candidateFiles,...originalFiles].every(file=>file.state==="verified"));
    const sourceIdentity=join(f.root,"cold-a.json"),copyIdentity=join(f.root,"cold-b.json");
    const identity=m=>({songId:m.songId,revision:m.revision,name:m.name,binding:m.binding});
    writeFileSync(sourceIdentity,JSON.stringify(identity(original)));
    writeFileSync(copyIdentity,JSON.stringify(identity(candidate)));
    const exact=m=>m.files.map(({id,...file})=>file).sort((a,b)=>a.locator.name.localeCompare(b.locator.name));
    for(const [manifest,path] of [[original,sourceIdentity],[candidate,copyIdentity]]){
      const cold=run("draft-copy",f.dest,path);
      assert.equal(cold.status,0,cold.stderr);
      assert.deepEqual(exact(JSON.parse(cold.stdout).manifest),exact(manifest));
    }
    const copiedTake=candidate.files.find(file=>file.kind==="take"),oldTake=original.files.find(file=>file.kind==="take");
    const copiedPath=join(f.dest,"PCM",copiedTake.locator.name),bytes=readFileSync(copiedPath);
    bytes[44]^=1;writeFileSync(copiedPath,bytes);
    assert.notEqual(run("draft-copy",f.dest,copyIdentity).status,0);
    assert.equal(run("draft-copy",f.dest,sourceIdentity).status,0);
    assert.deepEqual(readFileSync(join(f.dest,"PCM",oldTake.locator.name)),f.sample);
    assert.deepEqual(readFileSync(join(f.pack,"PCM",oldTake.locator.name)),f.sample);
  }finally{rmSync(f.root,{recursive:true,force:true});}
});

test("duplicate preflight refuses occupied or orphan destination, full PCM, ambiguity and stale source",()=>{
  for(const change of [
    f=>writeFileSync(join(f.pack,"Sessions","08_Occupied.ncs"),f.native),
    f=>writeFileSync(join(f.pcm,"17_CB Parts 09-0001.wav"),draftSidecar("cbpt",1,f.sample)),
    f=>writeFileSync(join(f.pcm,"17_CB Knobs 09-0001.wav"),draftSidecar("cbks",1)),
    f=>writeFileSync(join(f.pcm,"17_JQ9-old.wav"),f.sample),
    f=>writeFileSync(join(f.pcm,"04_Duplicate.wav"),f.sample),
    f=>writeFileSync(join(f.pcm,"unmapped.wav"),f.sample),
    f=>writeFileSync(join(f.pack,"Hosted.dse"),Buffer.from([1])),
    f=>{const used=new Set(readdirSync(f.pcm).map(name=>Number(name.split("_")[0])));
      for(let i=0;i<128;i++)if(!used.has(i))writeFileSync(join(f.pcm,String(i).padStart(2,"0")+"_Occupied.wav"),f.sample);},
    f=>{const changed=Buffer.from(f.native);changed[20]^=1;writeFileSync(f.nativePath,changed);},
    f=>{writeFileSync(f.proposal,JSON.stringify({...f.proposed,songId:f.source.songId}));},
    f=>{writeFileSync(f.proposal,JSON.stringify({...f.proposed,name:"Bad?title"}));},
    f=>{writeFileSync(f.proposal,JSON.stringify({...f.proposed,projectSlot:6}));},
  ]){
    const f=duplicateFixture();try{
      change(f);
      const before=readdirSync(f.pcm).map(name=>[name,readFileSync(join(f.pcm,name))]);
      const r=run("duplicate-copy",f.pack,f.expected,f.proposal,f.dest);
      assert.notEqual(r.status,0,r.stdout);assert.equal(existsSync(f.dest),false);
      assert.deepEqual(readdirSync(f.pcm).map(name=>[name,readFileSync(join(f.pcm,name))]),before);
    }finally{rmSync(f.root,{recursive:true,force:true});}
  }
});

function titleMarker(native,project,title="Old song"){
  const body=Buffer.alloc(80);body.write("CBN1");
  body.set([1,4,project-1,title.length],4);body.writeUInt32LE(crc32(native),8);
  body.write(title,12);body.writeUInt32LE(crc32(body.subarray(0,76)),76);
  return metadataWave("cbnm",body);
}
function missingNeighbor(f){
  const neighbor=Buffer.from(f.native);
  neighbor.fill(0,0x28cec,0x28cec+8);neighbor[0x2e4+5]=1;
  // Inactive step bytes do not reserve slots; 2 remains usable.
  neighbor[0x2e4+8+5]=2;
  writeFileSync(join(f.pack,"Sessions","10_Neighbor.ncs"),neighbor);
  return neighbor;
}
test("offline song copy refuses an orphan title that would bind to the new native bytes",()=>{
  for(const command of ["duplicate-copy","duplicate-pack-copy"]){
    for(const name of ["18_CB Title 09-0001.wav","18_cb title 09-bogus.wav"]){
      const f=duplicateFixture();try{
        const native=Buffer.from(f.native);native[0x28cec]=0;native[0x2e4+5]=0;
        const marker=titleMarker(native,9);
        assert.equal(decodeSongTitleRecord(marker,native,4,8),"Old song");
        const path=join(f.pcm,name);writeFileSync(path,marker);
        const r=run(command,f.pack,f.expected,f.proposal,f.dest);
        assert.notEqual(r.status,0,r.stdout);assert.match(r.stderr,/orphan archives/);
        assert.equal(existsSync(f.dest),false);
        assert.deepEqual(readFileSync(path),marker);assert.deepEqual(readFileSync(f.nativePath),f.native);
      }finally{rmSync(f.root,{recursive:true,force:true});}
    }
  }
});
test("offline copies preserve missing native base and active Flip slots in neighboring projects",()=>{
  for(const command of ["duplicate-copy","duplicate-pack-copy"]){
    const f=duplicateFixture();try{
      const neighbor=missingNeighbor(f);
      const marker=titleMarker(f.native,6,"Original");writeFileSync(join(f.pcm,"18_CB Title 06-0001.wav"),marker);
      const r=run(command,f.pack,f.expected,f.proposal,f.dest);assert.equal(r.status,0,r.stderr);
      const {candidate}=JSON.parse(r.stdout);
      assert.equal(candidate.files.find(x=>x.kind==="take").locator.slot,2);
      assert.equal(candidate.files.find(x=>x.kind==="cbpt").locator.slot,3);
      assert.equal(candidate.files.find(x=>x.kind==="cbks").locator.slot,5);
      assert.deepEqual(readFileSync(join(f.pack,"Sessions","10_Neighbor.ncs")),neighbor);
      assert.deepEqual(readFileSync(join(f.pcm,"18_CB Title 06-0001.wav")),marker);
      if(command==="duplicate-pack-copy"){
        assert.deepEqual(readFileSync(join(f.dest,"Sessions","10_Neighbor.ncs")),neighbor);
        assert.deepEqual(readFileSync(join(f.dest,"PCM","18_CB Title 06-0001.wav")),marker);
      }
      assert.ok(readdirSync(join(f.dest,"PCM")).every(name=>!/^(00|01)_/.test(name)));
    }finally{rmSync(f.root,{recursive:true,force:true});}
  }
});
test("offline copy refuses unsupported neighbor reference evidence or exhausted safe capacity before output",()=>{
  for(const fault of ["unknown-base","unknown-flip","bad-format","full"]){
    const f=duplicateFixture();try{
      const neighbor=missingNeighbor(f),path=join(f.pack,"Sessions","10_Neighbor.ncs");
      if(fault==="unknown-base")neighbor[0x28cec]=128;
      if(fault==="unknown-flip")neighbor[0x2e4+5]=128;
      if(fault==="bad-format")neighbor[8]=2;
      writeFileSync(path,neighbor);
      if(fault==="full"){
        const used=new Set(readdirSync(f.pcm).map(name=>Number(name.split("_")[0])));
        for(let i=3;i<128;i++)if(!used.has(i))writeFileSync(join(f.pcm,String(i).padStart(2,"0")+"_Occupied.wav"),f.sample);
      }
      const before=readdirSync(f.pcm);
      const r=run("duplicate-pack-copy",f.pack,f.expected,f.proposal,f.dest);
      assert.notEqual(r.status,0,r.stdout);assert.equal(existsSync(f.dest),false);
      assert.deepEqual(readFileSync(path),neighbor);assert.deepEqual(readdirSync(f.pcm),before);
    }finally{rmSync(f.root,{recursive:true,force:true});}
  }
});

test("offline dependency-subset copy refuses success when a neighboring native file changes during readback",async()=>{
  const f=duplicateFixture();let done=false,changed=false;
  try{
    const neighbor=missingNeighbor(f),path=join(f.pack,"Sessions","10_Neighbor.ncs");
    // The actual output is created synchronously before asynchronous SHA
    // readback. Edit only a disposable unrelated source project at that edge.
    const poll=()=>{
      if(done)return;
      if(!existsSync(f.dest)){setImmediate(poll);return;}
      neighbor[0x28cec]=2;writeFileSync(path,neighbor);changed=true;
    };
    setImmediate(poll);
    await assert.rejects(duplicateCopiedSong(f.source,f.proposed,f.pack,f.dest),/Native sample reference evidence changed during copy/);
    assert.equal(changed,true);assert.deepEqual(readFileSync(path),neighbor);
    assert.deepEqual(readFileSync(f.nativePath),f.native);
  }finally{done=true;rmSync(f.root,{recursive:true,force:true});}
});
test("whole copied-pack Save As keeps every original file and folder plus independent song",()=>{
  const f=duplicateFixture();try{
    mkdirSync(join(f.pack,"GridFx"));mkdirSync(join(f.pack,"Meta","Empty"),{recursive:true});
    writeFileSync(join(f.pack,"GridFx","00_GRIDFX.ncg"),Buffer.alloc(112,13));
    writeFileSync(join(f.pack,"Meta","00_META.ncm"),Buffer.from([8,7,6]));
    writeFileSync(join(f.pack,"Meta","zero.dat"),Buffer.alloc(0));
    writeFileSync(join(f.pack,"pack-info.dat"),Buffer.from([5,4,3,2,1]));
    writeFileSync(join(f.pack,"Sessions","11_Unrelated.ncs"),f.native);
    writeFileSync(join(f.pcm,"17_Unrelated.wav"),f.sample);
    const tree=(path)=>Object.fromEntries(readdirSync(path,{withFileTypes:true}).flatMap(e=>
      e.isDirectory()?[[e.name,tree(join(path,e.name))]]:[[e.name,readFileSync(join(path,e.name))]]));
    const before=tree(f.pack);
    const r=run("duplicate-pack-copy",f.pack,f.expected,f.proposal,f.dest);assert.equal(r.status,0,r.stderr);
    const report=JSON.parse(r.stdout);assert.equal(report.state,"duplicate-pack-copy-verified");
    assert.equal(report.scope,"offline-copy-not-live");assert.equal(report.stage,"unpublished");
    assert.deepEqual(tree(f.pack),before);
    const after=tree(f.dest);
    for(const [folder,contents] of Object.entries(before)){
      if(Buffer.isBuffer(contents)){assert.deepEqual(after[folder],contents,folder);continue;}
      for(const [name,bytes] of Object.entries(contents))assert.deepEqual(after[folder][name],bytes,folder+"/"+name);
    }
    assert.equal(Object.keys(after.Sessions).length,Object.keys(before.Sessions).length+1);
    assert.equal(Object.keys(after.PCM).length,Object.keys(before.PCM).length+3);
    assert.equal(report.addedFiles,4);
    for(const manifest of [report.original,report.candidate]){
      const identity=join(f.root,"cold-"+manifest.binding.projectSlot+".json");
      writeFileSync(identity,JSON.stringify({songId:manifest.songId,revision:manifest.revision,name:manifest.name,binding:manifest.binding}));
      const cold=run("draft-copy",f.dest,identity);assert.equal(cold.status,0,cold.stderr);
      const exact=m=>m.files.map(({id,...file})=>file).sort((a,b)=>a.locator.name.localeCompare(b.locator.name));
      assert.deepEqual(exact(JSON.parse(cold.stdout).manifest),exact(manifest));
    }
    assert.notEqual(run("duplicate-pack-copy",f.pack,f.expected,f.proposal,f.dest).status,0);
  }finally{rmSync(f.root,{recursive:true,force:true});}
});

test("whole copied-pack Save As refuses unsafe unrelated paths before creating output",()=>{
  for(const change of [
    f=>symlinkSync(f.nativePath,join(f.pack,"outside.ncs")),
    f=>symlinkSync(f.pcm,join(f.pack,"linked-folder"),"dir"),
    f=>{mkdirSync(join(f.pack,"Meta"));writeFileSync(join(f.pack,"Meta","same"),"a");writeFileSync(join(f.pack,"Meta","SAME"),"b");},
    f=>writeFileSync(join(f.pack,"unsafe?name"),"a"),
    f=>writeFileSync(join(f.pack,"CON.txt"),"a")
  ]){
    const f=duplicateFixture();try{
      change(f);
      const r=run("duplicate-pack-copy",f.pack,f.expected,f.proposal,f.dest);
      assert.notEqual(r.status,0,r.stdout);assert.equal(existsSync(f.dest),false);
    }finally{rmSync(f.root,{recursive:true,force:true});}
  }
});

function previousVersionFixture(){
  const f=duplicateFixture(),snapshot=join(f.root,"retained"),currentPath=join(f.root,"current.json");
  assert.equal(run("retain-copy",f.pack,f.expected,snapshot).status,0);
  const changedNative=Buffer.from(f.native);changedNative[20]^=1;writeFileSync(f.nativePath,changedNative);
  const changedSample=Buffer.from(f.sample);changedSample[44]=13;
  const changedTake=Buffer.from(f.sample);changedTake[46]=23;
  writeFileSync(join(f.pcm,"04_Sample.wav"),changedSample);
  writeFileSync(join(f.pcm,"12_CB Take 01.wav"),changedTake);
  writeFileSync(join(f.pcm,"17_CB Parts 06-0002.wav"),draftSidecar("cbpt",2,changedTake));
  writeFileSync(f.identity,JSON.stringify({songId:f.source.songId,name:f.source.name,revision:2,binding:f.source.binding}));
  const r=run("draft-copy",f.pack,f.identity);assert.equal(r.status,0,r.stderr);
  const current=JSON.parse(r.stdout).manifest;
  for(const [key,value] of Object.entries(current.features))value.state=f.source.features[key].state;
  writeFileSync(currentPath,encodeSongManifest(current));
  return {...f,snapshot,currentPath,current,changedNative,changedSample,changedTake};
}
const recoverPrevious=f=>run("recover-previous-copy",f.pack,f.currentPath,f.expected,f.snapshot,f.proposal,f.dest);
test("recover retained previous revision into independent slots without replacing the current version",()=>{
  const f=previousVersionFixture();try{
    const r=recoverPrevious(f);assert.equal(r.status,0,r.stderr);
    const report=JSON.parse(r.stdout);
    assert.equal(report.state,"previous-version-copy-verified");
    assert.equal(report.stage,"unpublished");assert.equal(report.scope,"offline-copy-not-live");
    assert.deepEqual(report.original,f.current);
    assert.equal(report.recoveredFrom.songId,f.source.songId);assert.equal(report.recoveredFrom.revision,1);
    const candidate=report.candidate;assert.equal(candidate.songId,f.proposed.songId);assert.equal(candidate.binding.projectSlot,9);
    const oldSample=candidate.files.find(x=>x.kind==="sample"&&x.locator.name.endsWith("_Sample.wav"));
    const oldFlip=candidate.files.find(x=>x.kind==="sample"&&x.locator.name.endsWith("_Flip.wav"));
    const oldTake=candidate.files.find(x=>x.kind==="take");
    assert.notEqual(oldSample.locator.slot,4);assert.notEqual(oldTake.locator.slot,12);
    assert.equal(oldFlip.locator.slot,99,"same name and bytes can stay shared");
    assert.deepEqual(readFileSync(join(f.dest,"PCM",oldSample.locator.name)),f.sample);
    assert.deepEqual(readFileSync(join(f.dest,"PCM",oldTake.locator.name)),f.sample);
    const actual=readFileSync(join(f.dest,"Sessions","08_Duplicate.ncs")),expected=Buffer.from(f.native);
    expected[0x28cec]=oldTake.locator.slot;expected.fill(oldSample.locator.slot,0x28ced,0x28cec+8);
    expected[0x2e4+5]=oldTake.locator.slot;assert.deepEqual(actual,expected);
    const part=candidate.files.find(x=>x.kind==="cbpt");
    const bytes=readFileSync(join(f.dest,"PCM",part.locator.name));assert.equal(bytes[44+bytes.readUInt32LE(40)-48],oldTake.locator.slot+1);
    for(const base of [f.pack,f.dest]){
      assert.deepEqual(readFileSync(join(base,"Sessions","05_Test.ncs")),f.changedNative);
      assert.deepEqual(readFileSync(join(base,"PCM","04_Sample.wav")),f.changedSample);
      assert.deepEqual(readFileSync(join(base,"PCM","12_CB Take 01.wav")),f.changedTake);
    }
    assert.equal(run("verify",f.expected,f.snapshot).status,0);
    for(const manifest of [report.original,candidate]){
      const p=join(f.root,"cold-"+manifest.binding.projectSlot+".json");
      writeFileSync(p,JSON.stringify({songId:manifest.songId,revision:manifest.revision,name:manifest.name,binding:manifest.binding}));
      const cold=run("draft-copy",f.dest,p);assert.equal(cold.status,0,cold.stderr);
      const exact=m=>m.files.map(({id,...file})=>file).sort((a,b)=>a.locator.name.localeCompare(b.locator.name));
      assert.deepEqual(exact(JSON.parse(cold.stdout).manifest),exact(manifest));
    }
  }finally{rmSync(f.root,{recursive:true,force:true});}
});

test("all offline copy modes refuse malformed reserved destination families before writing",()=>{
  for(const command of ["duplicate-copy","duplicate-pack-copy","recover-previous-copy"]){
    for(const name of ["18_CB Parts 09-bogus.wav","18_cb knobs 09-000X.wav",
      "18_CB Title 09-old.wav","18_JQ9-old copy.wav","18_JQ9-.wav","18_CB Parts 090.wav"]){
      const previous=command==="recover-previous-copy";
      const f=previous?previousVersionFixture():duplicateFixture();
      try{
        const path=join(f.pcm,name),original=readFileSync(f.nativePath);
        writeFileSync(path,f.sample);
        const before=readdirSync(f.pcm).map(n=>[n,readFileSync(join(f.pcm,n))]);
        const r=previous?recoverPrevious(f):run(command,f.pack,f.expected,f.proposal,f.dest);
        assert.notEqual(r.status,0,command+": "+name);
        assert.match(r.stderr,/orphan archives/);
        assert.equal(existsSync(f.dest),false);
        assert.deepEqual(readFileSync(f.nativePath),original);
        assert.deepEqual(readdirSync(f.pcm).map(n=>[n,readFileSync(join(f.pcm,n))]),before);
        if(previous)assert.equal(run("verify",f.expected,f.snapshot).status,0);
      }finally{rmSync(f.root,{recursive:true,force:true});}
    }
  }
});
test("similar reserved names of other projects do not block a clean offline copy",()=>{
  for(const command of ["duplicate-copy","duplicate-pack-copy","recover-previous-copy"]){
    const previous=command==="recover-previous-copy";
    const f=previous?previousVersionFixture():duplicateFixture();
    try{
      const names=["18_CB Parts 10-bogus.wav","19_CB Knobs 19-old.wav",
        "20_CB Title 19-old.wav","21_JQ19-old copy.wav","22_JQ90-old.wav"];
      for(const name of names)writeFileSync(join(f.pcm,name),f.sample);
      const r=previous?recoverPrevious(f):run(command,f.pack,f.expected,f.proposal,f.dest);
      assert.equal(r.status,0,r.stderr);
      for(const name of names){
        assert.deepEqual(readFileSync(join(f.pcm,name)),f.sample);
        if(command!=="duplicate-copy")assert.deepEqual(readFileSync(join(f.dest,"PCM",name)),f.sample);
      }
    }finally{rmSync(f.root,{recursive:true,force:true});}
  }
});
test("previous-version recovery also reserves neighbor references and refuses orphan title family",()=>{
  for(const orphan of [false,true]){
    const f=previousVersionFixture();try{
      const neighbor=missingNeighbor(f),path=join(f.pack,"Sessions","10_Neighbor.ncs");
      if(orphan)writeFileSync(join(f.pcm,"18_CB Title 09-0001.wav"),titleMarker(f.native,9));
      const r=recoverPrevious(f);
      if(orphan){
        assert.notEqual(r.status,0,r.stdout);assert.match(r.stderr,/orphan archives/);
        assert.equal(existsSync(f.dest),false);
      }else{
        assert.equal(r.status,0,r.stderr);
        assert.ok(readdirSync(join(f.dest,"PCM")).every(name=>!/^(00|01)_/.test(name)));
        assert.deepEqual(readFileSync(join(f.dest,"Sessions","10_Neighbor.ncs")),neighbor);
      }
      assert.deepEqual(readFileSync(path),neighbor);
      assert.equal(run("verify",f.expected,f.snapshot).status,0);
      assert.deepEqual(readFileSync(f.nativePath),f.changedNative);
    }finally{rmSync(f.root,{recursive:true,force:true});}
  }
});
test("retained recovery refuses wrong revisions, damaged data, unsafe or full destination without changing current",()=>{
  for(const change of [
    f=>writeFileSync(f.currentPath,encodeSongManifest({...f.current,revision:1})),
    f=>writeFileSync(f.currentPath,encodeSongManifest({...f.current,songId:f.proposed.songId})),
    f=>writeFileSync(f.currentPath,encodeSongManifest({...f.current,binding:{...f.current.binding,packSlot:5}})),
    f=>{const path=join(f.snapshot,"dep-000"),bytes=readFileSync(path);bytes[20]^=1;writeFileSync(path,bytes);},
    f=>{const bytes=Buffer.from(f.changedNative);bytes[20]^=2;writeFileSync(f.nativePath,bytes);},
    f=>writeFileSync(join(f.pack,"Sessions","08_Occupied.ncs"),f.native),
    f=>writeFileSync(join(f.pcm,"18_CB Knobs 09-0001.wav"),draftSidecar("cbks",1)),
    f=>writeFileSync(join(f.pcm,"18_JQ9-old.wav"),f.sample),
    f=>{const used=new Set(readdirSync(f.pcm).map(name=>Number(name.split("_")[0])));
      for(let i=0;i<128;i++)if(!used.has(i))writeFileSync(join(f.pcm,String(i).padStart(2,"0")+"_Occupied.wav"),f.sample);},
    f=>symlinkSync(f.snapshot,join(f.pack,"unsafe"),"dir"),
  ]){
    const f=previousVersionFixture();try{
      change(f);
      const before=readdirSync(f.pcm).map(name=>[name,readFileSync(join(f.pcm,name))]);
      const original=readFileSync(f.nativePath);
      const r=recoverPrevious(f);assert.notEqual(r.status,0,r.stdout);assert.equal(existsSync(f.dest),false);
      assert.deepEqual(readFileSync(f.nativePath),original);
      assert.deepEqual(readdirSync(f.pcm).map(name=>[name,readFileSync(join(f.pcm,name))]),before);
    }finally{rmSync(f.root,{recursive:true,force:true});}
  }
});

test("previous-version recovery remaps a missing native sample and a changed active Flip sample",()=>{
  const f=previousVersionFixture();try{
    const now=Buffer.from(f.changedNative);now.fill(5,0x28ced,0x28cec+8);writeFileSync(f.nativePath,now);
    unlinkSync(join(f.pcm,"04_Sample.wav"));writeFileSync(join(f.pcm,"05_Replacement.wav"),f.changedSample);
    writeFileSync(join(f.pcm,"99_Flip.wav"),f.changedSample);
    const draft=run("draft-copy",f.pack,f.identity);assert.equal(draft.status,0,draft.stderr);
    const current=JSON.parse(draft.stdout).manifest;
    for(const [key,value] of Object.entries(current.features))value.state=f.source.features[key].state;
    writeFileSync(f.currentPath,encodeSongManifest(current));
    const r=recoverPrevious(f);assert.equal(r.status,0,r.stderr);
    const {candidate}=JSON.parse(r.stdout);
    const sample=candidate.files.find(x=>x.kind==="sample"&&x.locator.name.endsWith("_Sample.wav"));
    const flip=candidate.files.find(x=>x.kind==="sample"&&x.locator.name.endsWith("_Flip.wav"));
    assert.notEqual(sample.locator.slot,5);assert.notEqual(flip.locator.slot,99);
    for(const file of [sample,flip])assert.deepEqual(readFileSync(join(f.dest,"PCM",file.locator.name)),f.sample);
    const native=readFileSync(join(f.dest,"Sessions","08_Duplicate.ncs"));
    assert.equal(native[0x28ced],sample.locator.slot);
    assert.equal(native[0x2e4+7*0x5140+7*0xa28+31*8+5],flip.locator.slot);
    assert.deepEqual(readFileSync(join(f.dest,"PCM","99_Flip.wav")),f.changedSample);
    assert.deepEqual(readFileSync(join(f.dest,"Sessions","05_Test.ncs")),now);
  }finally{rmSync(f.root,{recursive:true,force:true});}
});

// A copied pack supplies file evidence. Feature coverage and native receipts
// are controlled inputs for this fixture, never inferred from a directory.
function interruptedSave(f){
  const {binding}=f.source;
  const features=Object.fromEntries(Object.entries(f.source.features).map(([k,v])=>[k,v.state]));
  const stage=r=>join(f.root,r+".manifest"),marker=r=>join(f.root,r+".commit");
  const stillCurrent=()=>true;
  async function read(r){
    const publication=await observeSongPublication({
      manifestBytes:readFileSync(stage(r)),manifestReadbacks:[readFileSync(stage(r))],
      markerReadbacks:existsSync(marker(r))?[readFileSync(marker(r))]:[],
      observedBinding:binding,stillCurrent
    });
    const inventory=["Sessions","PCM"].flatMap(folder=>readdirSync(join(f.pack,folder)).map(name=>({
      name,space:folder==="PCM"?"pcm":"project",slot:parseInt(name,10)+(folder==="PCM"?0:1)
    })));
    const evidence=await observeSongFiles(publication.manifest,{binding,inventory,stillCurrent,
      readFile:({space,name})=>readFileSync(join(f.pack,space==="pcm"?"PCM":"Sessions",name))});
    return {...publication,evidence:{...evidence,features}};
  }
  async function cold(){
    const records=await Promise.all(readdirSync(f.root).filter(n=>n.endsWith(".manifest")).map(n=>read(parseInt(n,10))));
    const index=rebuildSongIndex(records,{libraryId:binding.libraryId});
    assert.equal(index.songs.length,1);
    return index;
  }
  // Drive the actual publication gate. Existing audio is reused. The caller
  // controls the interruption between the two new sidecar writes.
  async function save(candidate,previous,writePair){
    const {revision,songId}=candidate;
    const gate=createSongSaveTransaction();
    if(!previous)unlinkSync(f.nativePath); // Start with an empty project slot for A.
    const ctx={connected:true,linkEpoch:1,sequence:0,editVersion:revision,libraryId:binding.libraryId,
      bindingVerified:true,binding,transport:"stopped",queued:false,recording:false,capture:false,
      destination:previous?"current":"empty",nativeObservation:previous?
        {state:"verified",file:previous.manifest.files.find(x=>x.kind==="ncs")}:{state:"empty"},
      inventory:candidate.files.filter(x=>x.locator.space==="pcm").map(file=>({
        slot:file.locator.slot,file,state:existsSync(join(f.pcm,file.locator.name))?"verified":"empty"
      }))};
    const start=gate.begin({intent:"save",candidate,previous,inventoryComplete:true,
      highWater:previous?1:0,knownSongIds:previous?[songId]:[]},ctx);
    assert.equal(start.state,"pending",start.reason);
    while(gate.snapshot().state==="pending"){
      const p=gate.permit(ctx);
      let proof;
      if(p.step==="retain-previous")proof=await retainCopiedSong(previous.manifest,f.pack,f.dest);
      else if(p.step==="stage-manifest"){
        writeFileSync(stage(revision),encodeSongManifest(candidate),{flag:"wx"});
        proof=await read(revision);
      }else if(p.step==="verify-payload")proof=await read(revision);
      else if(p.step==="publish"){
        const bytes=await createSongCommitMarker(p,readFileSync(stage(revision)),stillCurrent);
        assert.ok(bytes);
        writeFileSync(marker(revision),bytes,{flag:"wx"});
        proof=await read(revision);
      }else{
        if(p.step==="sidecars"&&writePair){
          assert.equal(p.writes.length,2);
          if(!await writePair())return gate.abort("power-loss");
        }
        if(p.step==="native")writeFileSync(f.nativePath,f.native);
        // Reused take references are still bound through the current Parts file.
        const {evidence}=await read(previous&&p.step==="audio"?1:revision);
        proof={files:evidence.files.filter(x=>p.files.some(file=>file.id===x.id))};
        if(p.step==="native")proof.native="saved-and-observed";
      }
      gate.accept({requestId:p.requestId,step:p.step,sequence:++ctx.sequence,proof},ctx);
    }
    return gate.snapshot();
  }
  return {read,cold,save,marker,stage};
}

for(const scenario of ["Parts only","Knobs only","failed readback","complete"]){
  test("interrupted SAVE cold recovery: "+scenario,async t=>{
    const f=duplicateFixture();
    t.after(()=>rmSync(f.root,{recursive:true,force:true}));
    const {read,cold,save,marker,stage}=interruptedSave(f);
    assert.equal((await save(f.source)).state,"complete");
    assert.equal((await cold()).songs[0].latest.revision,1);
    const a=await read(1),b=structuredClone(f.source);
    b.revision=2;
    const parts=draftSidecar("cbpt",2,f.sample),knobs=draftSidecar("cbks",4);
    function plan(kind,slot,name,generation,bytes){
      const file=b.files.find(x=>x.kind===kind);
      file.locator={space:"pcm",slot,name};
      file.generation=generation;
      file.size=bytes.length;
      file.checksum={algorithm:"crc32",value:crc32(bytes).toString(16).padStart(8,"0")};
      return join(f.pcm,name);
    }
    const partPath=plan("cbpt",17,"17_CB Parts 06-0002.wav",2,parts);
    const knobPath=plan("cbks",18,"18_CB Knobs 06-0004.wav",4,knobs);
    const result=await save(b,a,async()=>{
      if(scenario!=="Knobs only")writeFileSync(partPath,parts);
      if(scenario!=="Parts only")writeFileSync(knobPath,knobs);
      const {songId,name,binding,revision}=b;
      const draft=await draftCopiedSong({songId,name,binding,revision},f.pack);
      assert.equal(draft.stage,"unpublished");
      const generations=["cbpt","cbks"].map(k=>draft.manifest.files.find(x=>x.kind===k).generation);
      assert.deepEqual(generations,[scenario==="Knobs only"?1:2,scenario==="Parts only"?3:4]);
      const index=await cold();
      assert.equal(index.songs[0].latest,null,"A shadowed, B still staged");
      assert.equal(index.songs[0].revisions[0].state,"incomplete");
      assert.equal((await read(2)).stage,"staged");
      assert.ok(index.rejected.some(r=>r.revision===2&&r.state==="unpublished"));
      if(scenario==="failed readback")writeFileSync(knobPath,knobs.subarray(0,-1));
      return scenario==="complete"||scenario==="failed readback";
    });
    const retained=await observeRetainedSong(f.source,f.dest);
    assert.equal(verifyRetainedSongSnapshot(f.source,retained).state,"retained-verified");
    assert.equal(verifyRetainedSongSnapshot(b,retained).state,"unverified");
    if(scenario!=="complete"){
      assert.equal(result.reason,scenario==="failed readback"?"sidecars-not-verified":"power-loss");
      assert.equal(existsSync(marker(2)),false);
      assert.equal((await cold()).songs[0].latest,null);
      return;
    }
    assert.equal(result.state,"complete");
    assert.deepEqual((await cold()).songs[0].latest.manifest,b);
    // Keep B's marker but substitute a different proposed pair at the same
    // song ID and revision. Even one changed identity field invalidates it.
    for(const kind of ["cbpt","cbks"]){
      for(const field of ["generation","size","checksum"]){
        const changed=structuredClone(b);
        const file=changed.files.find(x=>x.kind===kind);
        if(field==="checksum")file.checksum.value=file.checksum.value==="00000000"?"ffffffff":"00000000";
        else if(field==="generation"){
          file.generation++;
          file.locator.name=file.locator.name.replace(/-[0-9]{4}\.wav$/,"-"+String(file.generation).padStart(4,"0")+".wav");
        }else file.size++;
        writeFileSync(stage(2),encodeSongManifest(changed));
        assert.equal((await read(2)).reason,"marker-mismatch",kind+" "+field);
      }
    }
    writeFileSync(stage(2),encodeSongManifest(b));
    // Even with the correct marker a same-size changed knob value fails CRC.
    assert.equal((await cold()).songs[0].latest.revision,2);
    knobs[52]^=1;
    writeFileSync(knobPath,knobs);
    assert.equal((await cold()).songs[0].latest,null);
  });
}
