import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import {mkdirSync,mkdtempSync,readFileSync,readdirSync,rmSync,writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {fileURLToPath} from "node:url";
import {test} from "node:test";
import {crc32} from "node:zlib";
import {decodeStandaloneParts} from "../../web/standalone-parts.js";
import {phraseWave} from "../../web/jacquard-live.js";

const cli=fileURLToPath(new URL("../../tools/inspect_buddy_archive.mjs",import.meta.url));
const run=(...args)=>spawnSync(process.execPath,[cli,...args],{encoding:"utf8",timeout:3000});
function fixture(version=2,generation=1,flags=version===2?63:1){
  const body=[...Buffer.from("CBP1"),version,flags,generation&255,generation>>8];
  const offsets={};
  function part(name,note,scan=0){
    offsets[name]=body.length+44;
    body.push(1,note?1:0,0);
    if(note){
      body.push(0,60,96,12);
      if(flags&4)body.push(scan);
    }
  }
  for(let s=0;s<2;s++)for(let track=version===1?3:2;track<=8;track++)
    part((s?"fill":"verse")+track,(!s&&track===3)||(s===1&&(flags&1)&&track===8),
      !s&&track===3?1:0);
  if(flags&16)part("bass",true);
  if(flags&64)part("buddy",true);
  if(flags&2){
    offsets.layout=44+body.length;
    body.push(20,21,22,23,28,29,30,31,0);
  }
  if(flags&8){
    offsets.rack=44+body.length;
    const rack=Buffer.alloc(88);
    rack.set([4,62,38,0,2,80,52,96,24,0,64],0);
    rack.set([2,32,1,70,0,0,0,0,0,0,1],11);
    rack[22]=3;
    rack.set([6,3,64,0,48,0,0,0,0,0,2],33);
    rack.set([0,0,0,0,0,0,0,0,0,8,3],77);
    body.push(...rack);
  }
  if(flags&32){
    offsets.refs=44+body.length;
    const refs=Buffer.alloc(48);
    refs[0]=13;refs.writeUIntLE(644,1,3);refs.writeUInt32LE(0xaabbccdd,4);
    body.push(...refs);
  }
  const padded=body.length+(body.length&1),wav=Buffer.alloc(44+padded+8+4800);
  wav.write("RIFF",0);wav.writeUInt32LE(wav.length-8,4);wav.write("WAVEfmt ",8);
  wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);
  wav.writeUInt32LE(48000,24);wav.writeUInt32LE(96000,28);wav.writeUInt16LE(2,32);wav.writeUInt16LE(16,34);
  wav.write("cbpt",36);wav.writeUInt32LE(body.length,40);wav.set(body,44);
  wav.write("data",44+padded);wav.writeUInt32LE(4800,48+padded);
  return {wav,offsets};
}

test("inspector reads legacy and full flagged CB Parts; does not modify files",()=>{
  const folder=mkdtempSync(join(tmpdir(),"standalone-parts-"));
  try{
    const first=join(folder,"01_CB Parts 06-0001.wav"),second=join(folder,"02_CB Parts 06-0002.wav");
    const full=fixture().wav;
    writeFileSync(first,full);
    let r=run(first);
    assert.equal(r.status,0,r.stderr);
    assert.match(r.stdout,/Standalone CB Parts/);
    assert.match(r.stdout,/Generation: 1/);
    assert.match(r.stdout,/Track 2 Bass:.*selected.*Down/);
    assert.match(r.stdout,/Track 2 WTS:.*Up/);
    assert.match(r.stdout,/Track 3: Resample/);
    assert.match(r.stdout,/Track 4: FM.*Down/);
    assert.match(r.stdout,/Track 8: Formant.*Up\/down/);
    assert.match(r.stdout,/Track 3:.*slot 12.*644 bytes.*aabbccdd/i);
    assert.match(r.stdout,/Verse Track 3: 1 bar, 1 note, 1 Scan lock/);
    assert.match(r.stdout,/Fill Track 8: 1 bar, 1 note/);
    assert.match(r.stdout,/Not checked:.*referenced samples.*audio/);
    writeFileSync(second,fixture(2,2).wav);
    r=run("compare",first,second);
    assert.equal(r.status,0,r.stdout+r.stderr);
    assert.match(r.stdout,/Same decoded contents/);
    const edited=fixture(2,2);
    edited.wav[edited.offsets.rack+34]++;
    edited.wav[edited.offsets.verse3+6]++;
    edited.wav[edited.offsets.refs+4]^=1;
    writeFileSync(second,edited.wav);
    r=run("compare",first,second);
    assert.equal(r.status,3,r.stdout+r.stderr);
    assert.match(r.stdout,/Track 4: rack changed/);
    assert.match(r.stdout,/Verse Track 3: part changed/);
    assert.match(r.stdout,/Track 3: take reference changed/);
    writeFileSync(second,fixture(1,2).wav);
    r=run(second);
    assert.equal(r.status,0,r.stderr);
    assert.match(r.stdout,/Version: 1/);
    assert.match(r.stdout,/Track 2 WTS part: not stored/);
    assert.match(r.stdout,/Verse Track 3: 1 bar, 1 note/);
    assert.deepEqual(readFileSync(first),full);
    assert.equal(readdirSync(folder).length,2);
  }finally{rmSync(folder,{recursive:true,force:true});}
});

test("decoder fails closed on malformed records, wrapper, layout, rack and take refs",()=>{
  const decoded=decodeStandaloneParts(fixture().wav);
  assert.equal(decoded.bass.notes.length,1);
  assert.equal(decoded.verse[1].notes[0].scan,1);
  assert.deepEqual(decoded.refs[0],{track:3,slot:12,size:644,crc32:0xaabbccdd});
  assert.equal(decoded.rack[7].hosted,true);
  assert.equal(decodeStandaloneParts(fixture(1,2,1).wav).verse[0].track,3);
  assert.equal(decodeStandaloneParts(fixture(2,1,0).wav).fill,null);
  const mutate=fn=>{const f=fixture();fn(f.wav,f.offsets);return f.wav;};
  const broken=[
    fixture().wav.subarray(0,-1),
    fixture(2,0).wav,fixture(1,1,4).wav,fixture(2,1,32).wav,
    mutate(w=>w[4]^=1),mutate(w=>w[24]^=1),mutate(w=>w[36]=0),
    mutate(w=>w[40]^=1),mutate(w=>w[44]=0),mutate(w=>w[48]=3),mutate(w=>w[49]|=128),
    mutate((w,o)=>w[o.verse3]=17),mutate((w,o)=>w[o.verse3+1]=255),
    mutate((w,o)=>w[o.verse3+3]=16),mutate((w,o)=>w[o.verse3+4]=28),
    mutate((w,o)=>w[o.verse3+5]=0),mutate((w,o)=>w[o.verse3+5]=128),
    mutate((w,o)=>w[o.verse3+7]=129),mutate((w,o)=>w[o.bass+7]=1),
    mutate(w=>w[49]&=~1),
    mutate((w,o)=>w[o.layout+1]=w[o.layout]),mutate((w,o)=>w[o.layout+8]=5),
    mutate((w,o)=>w[o.rack]=3),mutate((w,o)=>w[o.rack+11]=0),
    mutate((w,o)=>w[o.rack+34]=8),mutate((w,o)=>w[o.rack+87]=4),
    mutate((w,o)=>w[o.refs]=129),mutate((w,o)=>w[o.refs+1]=1),
    mutate((w,o)=>w[o.refs+9]=1),mutate((w,o)=>w[o.rack+22]=2)
  ];
  // A count above 384 must be rejected before attempting a record walk.
  broken.push(mutate((w,o)=>{w[o.verse3+1]=255;w[o.verse3+2]=255;}));
  for(const wav of broken)assert.throws(()=>decodeStandaloneParts(wav),/Invalid standalone CB Parts/);
});

test("comparison refuses cross-format archives and incomplete standalone data",()=>{
  const folder=mkdtempSync(join(tmpdir(),"standalone-parts-cross-"));
  try{
    const a=join(folder,"standalone.wav"),b=join(folder,"bridge.wav");
    const original=fixture().wav;
    writeFileSync(a,original);
    writeFileSync(b,phraseWave({version:1,bars:1,notes:{},automation:{}}));
    let r=run("compare",a,b);
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stderr,/Cannot compare standalone cbpt and bridge cbSQ/);
    writeFileSync(b,original.subarray(0,-1));
    r=run("compare",a,b);
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stderr,/Second archive: Invalid standalone CB Parts/);
    assert.deepEqual(readFileSync(a),original);
  }finally{rmSync(folder,{recursive:true,force:true});}
});

test("verify-takes checks actual same-pack slots and rejects missing or changed bytes",()=>{
  const folder=mkdtempSync(join(tmpdir(),"standalone-parts-takes-"));
  try{
    const pcm=join(folder,"PCM"),other=join(folder,"Other","PCM");
    mkdirSync(pcm);mkdirSync(other,{recursive:true});
    const archive=join(pcm,"01_CB Parts 06-0001.wav"),take=join(pcm,"12_CB Take 01.wav");
    const saved=fixture(),wav=Buffer.alloc(644);
    wav.write("RIFF",0);wav.writeUInt32LE(wav.length-8,4);wav.write("WAVEfmt ",8);
    wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);
    wav.writeUInt32LE(48000,24);wav.writeUInt32LE(96000,28);
    wav.writeUInt16LE(2,32);wav.writeUInt16LE(16,34);
    wav.write("data",36);wav.writeUInt32LE(wav.length-44,40);
    saved.wav.writeUInt32LE(crc32(wav),saved.offsets.refs+4);
    writeFileSync(archive,saved.wav);
    writeFileSync(join(other,"12_CB Take 01.wav"),wav);
    writeFileSync(join(pcm,"13_CB Take 01.wav"),wav);
    let r=run("verify-takes",archive);
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stdout,/Track 3.*slot 12.*MISSING/);
    writeFileSync(take,wav);
    r=run("verify-takes",archive);
    assert.equal(r.status,0,r.stdout+r.stderr);
    assert.match(r.stdout,/Track 3.*slot 12.*OK/);
    assert.match(r.stdout,/Not checked: native Rhythm project/);
    assert.deepEqual(readFileSync(archive),saved.wav);
    assert.deepEqual(readFileSync(take),wav);
    const duplicate=join(pcm,"012_Other.wav");
    writeFileSync(duplicate,wav);
    r=run("verify-takes",archive);
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stdout,/AMBIGUOUS/);
    rmSync(duplicate);
    // The high native slots use three digits, not one-based display positions.
    const multi=Buffer.from(saved.wav);
    multi[saved.offsets.rack+33]=3;
    multi[saved.offsets.refs+8]=128;
    multi.writeUIntLE(wav.length,saved.offsets.refs+9,3);
    multi.writeUInt32LE(crc32(wav),saved.offsets.refs+12);
    writeFileSync(archive,multi);
    r=run("verify-takes",archive);
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stdout,/Track 3.*slot 12.*OK/);
    assert.match(r.stdout,/Track 4.*slot 127.*MISSING/);
    writeFileSync(join(pcm,"127_CB Take 02.wav"),wav);
    r=run("verify-takes",archive);
    assert.equal(r.status,0,r.stdout+r.stderr);
    assert.match(r.stdout,/Track 4.*slot 127.*OK/);
    writeFileSync(archive,saved.wav);
    const changed=Buffer.from(wav);changed[45]^=1;
    writeFileSync(take,changed);
    r=run("verify-takes",archive);
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stdout,/CHANGED.*CRC32/);
    writeFileSync(take,wav.subarray(0,-2));
    r=run("verify-takes",archive);
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stdout,/CHANGED.*size/);
    const invalid=Buffer.from(wav);invalid.writeUInt32LE(44100,24);
    const badArchive=Buffer.from(saved.wav);
    badArchive.writeUInt32LE(crc32(invalid),saved.offsets.refs+4);
    writeFileSync(archive,badArchive);writeFileSync(take,invalid);
    r=run("verify-takes",archive);
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stdout,/INVALID.*WAV/);
    assert.deepEqual(readFileSync(take),invalid);
    assert.deepEqual(readFileSync(archive),badArchive);
    const outside=join(folder,"12_CB Parts.wav");
    writeFileSync(outside,saved.wav);
    r=run("verify-takes",outside);
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stderr,/PCM directory/);
    writeFileSync(archive,fixture(1,1).wav);
    r=run("verify-takes",archive);
    assert.equal(r.status,0,r.stdout+r.stderr);
    assert.match(r.stdout,/No saved take references/);
    assert.doesNotMatch(r.stdout,/All referenced takes verified/);
    writeFileSync(archive,phraseWave({version:1,bars:1,notes:{},automation:{}}));
    r=run("verify-takes",archive);
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stderr,/standalone CB Parts/);
  }finally{rmSync(folder,{recursive:true,force:true});}
});

test("verify-pack checks every present generation, including rollback and filename identity",()=>{
  const folder=mkdtempSync(join(tmpdir(),"standalone-pack-"));
  try{
    const pcm=join(folder,"PCM");mkdirSync(pcm);
    const a=join(pcm,"01_CB Parts 06-0001.wav"),b=join(pcm,"02_CB Parts 06-0002.wav");
    const c=join(pcm,"03_CB Parts 07-9999.wav"),d=join(pcm,"04_CB Parts 07-0001.wav");
    const wav=Buffer.alloc(644);
    wav.write("RIFF",0);wav.writeUInt32LE(wav.length-8,4);wav.write("WAVEfmt ",8);
    wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);
    wav.writeUInt32LE(48000,24);wav.writeUInt32LE(96000,28);wav.writeUInt16LE(2,32);
    wav.writeUInt16LE(16,34);wav.write("data",36);wav.writeUInt32LE(wav.length-44,40);
    const saved=fixture(2,1);
    saved.wav.writeUInt32LE(crc32(wav),saved.offsets.refs+4);
    writeFileSync(a,saved.wav);
    writeFileSync(b,fixture(2,2,0).wav);
    writeFileSync(c,fixture(1,9999).wav);
    writeFileSync(d,fixture(2,1,0).wav);
    const take=join(pcm,"12_CB Take 01.wav");
    const audit=()=>run("verify-pack",pcm);
    writeFileSync(b,fixture(2,1,0).wav);
    let r=run("verify-takes",b);
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stderr,/generation.*filename/i);
    writeFileSync(b,fixture(2,2,0).wav);
    r=audit();
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stdout,/Project 06 · generation 0001/);
    assert.match(r.stdout,/Track 3.*slot 12.*MISSING/);
    assert.match(r.stdout,/Project 07 · generation 9999/);
    assert.match(r.stdout,/Project 07 · generation 0001/);
    writeFileSync(take,wav);
    const snapshot=()=>Object.fromEntries(readdirSync(pcm).sort().map(name=>[name,readFileSync(join(pcm,name))]));
    const before=snapshot();
    r=audit();
    assert.equal(r.status,0,r.stdout+r.stderr);
    assert.match(r.stdout,/4 present CB Parts generations.*2 projects/);
    assert.match(r.stdout,/Not checked:.*native Rhythm project/);
    assert.deepEqual(snapshot(),before);
    // Filename says generation 2 but bytes still say 1. Firmware rejects it.
    writeFileSync(b,fixture(2,1,0).wav);
    r=run("verify-takes",b);
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stderr,/generation.*filename/i);
    r=audit();
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stdout,/generation.*filename/i);
    writeFileSync(b,fixture(2,2,0).wav);
    const duplicate=join(pcm,"05_CB Parts 06-0001.wav");
    writeFileSync(duplicate,saved.wav);
    r=audit();
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stdout,/AMBIGUOUS.*duplicate project\/generation/);
    rmSync(duplicate);
    const slotAlias=join(pcm,"001_other.wav");
    writeFileSync(slotAlias,wav);
    r=audit();
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stdout,/AMBIGUOUS.*duplicate slot/);
    rmSync(slotAlias);
    const malformed=join(pcm,"06_CB Parts 06-0000.wav");
    writeFileSync(malformed,saved.wav);
    r=audit();
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stdout,/INVALID.*filename/);
    rmSync(malformed);
    assert.deepEqual(snapshot(),before);
    const other=join(folder,"Other","PCM");mkdirSync(other,{recursive:true});
    r=run("verify-pack",other);
    assert.equal(r.status,1,r.stdout+r.stderr);
    assert.match(r.stdout,/No named CB Parts/);
  }finally{rmSync(folder,{recursive:true,force:true});}
});

test("Buddy Play part (#1280): flag bit 6 adds a record after the Bass record",()=>{
  const {wav,offsets}=fixture(2,3,127);
  const decoded=decodeStandaloneParts(new Uint8Array(wav));
  assert.equal(decoded.buddy.notes.length,1);
  assert.equal(decoded.buddy.notes[0].pitch,60);
  assert.equal(decoded.bass.notes.length,1);
  const low=Buffer.from(wav);low[offsets.buddy+4]=17;   // two octaves below the synth table: Buddy Play only
  assert.equal(decodeStandaloneParts(new Uint8Array(low)).buddy.notes[0].pitch,17);
  const lowBass=Buffer.from(wav);lowBass[offsets.bass+4]=17;
  assert.throws(()=>decodeStandaloneParts(new Uint8Array(lowBass)),/invalid note/);
  const locked=Buffer.from(wav);locked[offsets.buddy+7]=1;   // Buddy Play notes carry no Scan lock
  assert.throws(()=>decodeStandaloneParts(new Uint8Array(locked)),/invalid note/);
  const withoutBass=fixture(2,3,127&~16);
  assert.equal(decodeStandaloneParts(new Uint8Array(withoutBass.wav)).buddy.notes.length,1);
  const legacy=Buffer.from(fixture(1,3,1).wav);legacy[49]=65;
  assert.throws(()=>decodeStandaloneParts(new Uint8Array(legacy)),/unsupported flags/);
  const folder=mkdtempSync(join(tmpdir(),"standalone-parts-buddy-"));
  try{
    const file=join(folder,"02_CB Parts 06-0003.wav");
    writeFileSync(file,wav);
    const out=run(file);
    assert.equal(out.status,0,out.stderr);
    assert.match(out.stdout,/Buddy Play part: 1 bar, 1 note/);
  }finally{rmSync(folder,{recursive:true,force:true});}
});
