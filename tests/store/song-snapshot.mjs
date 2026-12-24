import assert from "node:assert/strict";
import {test} from "node:test";
import {mkdtempSync,mkdirSync,writeFileSync,readFileSync,readdirSync,existsSync,rmSync,symlinkSync,unlinkSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {createHash} from "node:crypto";
import {crc32} from "node:zlib";
import {spawnSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import {SONG_FEATURES} from "../../web/song-manifest.js";
import {encodeSongManifest} from "../../web/song-publication.js";
import {observeRetainedSong} from "../../tools/song_snapshot.mjs";
import {verifyRetainedSongSnapshot} from "../../web/song-save-transaction.js";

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
