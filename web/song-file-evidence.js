// Read-only SM5/SM7 dependency-byte evidence. The adapter supplies an observed
// binding, independently listed locators, bounded byte reads and a live lease.
// This module does not declare semantic feature coverage, publication or applied
// project identity, and performs no device or filesystem actions itself.
import {SONG_FEATURES,validateSongManifest} from "./song-manifest.js";
import {decodeStandaloneParts} from "./standalone-parts.js";

const MAX_BYTES=16*1024*1024;
// RUSE v1 base per-track PCM slots (same offset as the Rhythm kit reader
// and tools/rhythm_project_format.py).
const RUSE_SAMPLE_SLOTS_AT=0x28cec;
// Pinned Arrhythmia tools/crsong.py step_bytes() and _step(), also the
// repository's audit_buddy_play_recording.py: eight 8-pattern tracks,
// 32 eight-byte cells, low six microstep flags and explicit slot at byte 5.
const RUSE_PATTERN_AT=0x2e4, RUSE_TRACK_STRIDE=0x5140, RUSE_PATTERN_STRIDE=0xa28;
function storedSampleFlips(bytes){
  const steps=[];
  for(let track=0;track<8;track++)for(let pattern=0;pattern<8;pattern++)for(let step=0;step<32;step++){
    const at=RUSE_PATTERN_AT+track*RUSE_TRACK_STRIDE+pattern*RUSE_PATTERN_STRIDE+step*8;
    const slot=bytes[at+5];
    if((bytes[at+2]&0x3f)&&slot!==0xff)
      steps.push({track:track+1,pattern:pattern+1,step:step+1,slot});
  }
  return steps;
}
const token=value=>typeof value==="string"&&/^[A-Za-z0-9_-]{1,96}$/.test(value);
const integer=(value,min,max)=>Number.isSafeInteger(value)&&value>=min&&value<=max;
const sameBinding=(a,b)=>a?.libraryId===b.libraryId&&a?.packId===b.packId&&
  a?.packSlot===b.packSlot&&a?.projectSlot===b.projectSlot;
const sameLocator=(a,b)=>a.space===b.space&&a.slot===b.slot&&a.name===b.name;
const sameSlot=(a,b)=>a.space===b.space&&(a.space==="pack"?
  a.name.toLowerCase()===b.name.toLowerCase():a.slot===b.slot);
const bindingOk=b=>token(b?.libraryId)&&token(b?.packId)&&integer(b?.packSlot,0,63)&&integer(b?.projectSlot,1,64);
const locatorOk=l=>typeof l?.name==="string"&&l.name.length>0&&l.name.length<=192&&
  !/[\\/:\x00-\x1f\x7f]/.test(l.name)&&l.name!=="."&&l.name!==".."&&
  (l.space==="pack"?l.slot===null:l.space==="pcm"?integer(l.slot,0,127):
    l.space==="project"&&integer(l.slot,1,64));
const tag=(bytes,at,text)=>Array.from(text).every((c,i)=>bytes[at+i]===c.charCodeAt(0));
const view=bytes=>new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
const fail=message=>{throw Error(message);};

function crc32(bytes){
  let state=-1;
  for(const byte of bytes){
    state^=byte;
    for(let bit=0;bit<8;bit++)state=(state>>>1)^(0xedb88320&-(state&1));
  }
  return (state^-1)>>>0;
}
async function digest(bytes,algorithm,crc){
  if(algorithm==="crc32")return {algorithm,value:(crc??crc32(bytes)).toString(16).padStart(8,"0")};
  const hash=await globalThis.crypto.subtle.digest("SHA-256",bytes);
  return {algorithm,value:Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,"0")).join("")};
}
function monoFmt(v,at,len){
  if(len<16||v.getUint16(at,true)!==1||v.getUint16(at+2,true)!==1||
    v.getUint16(at+12,true)!==2||v.getUint16(at+14,true)!==16)return false;
  const rate=v.getUint32(at+4,true);
  return rate>0&&v.getUint32(at+8,true)===rate*2;
}
function canonicalWave(bytes){
  if(bytes.length<44||!tag(bytes,0,"RIFF")||!tag(bytes,8,"WAVEfmt "))fail("noncanonical WAV");
  const v=view(bytes);
  if(v.getUint32(4,true)!==bytes.length-8||v.getUint32(16,true)!==16||
    !monoFmt(v,20,16)||v.getUint32(24,true)!==48000)fail("noncanonical 48 kHz mono WAV");
  return v;
}
function takeWrapper(bytes){
  const v=canonicalWave(bytes);
  if(!tag(bytes,36,"data")||v.getUint32(40,true)!==bytes.length-44||
    bytes.length<46||(bytes.length&1))fail("invalid take PCM");
}
export function sampleWrapper(bytes){
  // Rhythm's own recorder can leave RIFF size zero; the full data chunk and
  // independent file digest still have to match. Do not accept sidecar chunks
  // masquerading as a sample, duplicate fmt/data, or trailing partial chunks.
  if(bytes.length<44||!tag(bytes,0,"RIFF")||!tag(bytes,8,"WAVE"))fail("invalid sample RIFF");
  const v=view(bytes),size=v.getUint32(4,true);
  if(size&&size!==bytes.length-8)fail("invalid sample size");
  let fmt=false,data=false,at=12;
  while(at+8<=bytes.length){
    const len=v.getUint32(at+4,true),p=at+8,end=p+len+(len&1);
    if(end>bytes.length)fail("truncated sample chunk");
    if(tag(bytes,at,"fmt ")){
      if(fmt||!monoFmt(v,p,len))fail("invalid sample format");
      fmt=true;
    }else if(tag(bytes,at,"data")){
      if(data||!fmt||!len||(len&1))fail("invalid sample PCM");
      data=true;
    }else if(["cbpt","cbks","cbSQ","cbnm"].some(s=>tag(bytes,at,s)))fail("sidecar is not a sample");
    at=end;
  }
  if(at!==bytes.length||!fmt||!data)fail("incomplete sample");
}
function knobGeneration(bytes){
  const v=canonicalWave(bytes);
  // Version 2 adds a 12-byte Parts pairing record before the rows
  // (firmware/buddy-play-knob-file.h): flags, slot, generation, size, CRC-32.
  // Version 3 adds the saved Rhythm project's CRC-32 to it (16 bytes).
  if(bytes.length<52||!tag(bytes,36,"cbks")||!tag(bytes,44,"CBK1")||(bytes[48]<1||bytes[48]>3))
    fail("invalid knob sidecar");
  const head=bytes[48]===3?24:bytes[48]===2?20:8;
  const len=v.getUint32(40,true),generation=v.getUint16(50,true),rows=bytes[49],end=44+len+(len&1);
  if(len!==head+19*rows||!integer(generation,1,9999)||end+4808!==bytes.length||
    !tag(bytes,end,"data")||v.getUint32(end+4,true)!==4800)fail("invalid knob chunk or generation");
  const hashes=new Set();
  for(let i=0;i<rows;i++){
    const at=44+head+i*19,hash=v.getUint16(at,true);
    if(hashes.has(hash))fail("ambiguous knob hash");
    hashes.add(hash);
  }
  return generation;
}
function readFormat(kind,bytes){
  if(kind==="ncs"){
    if(bytes.length!==169092||!tag(bytes,0,"RUSE")||view(bytes).getUint32(4,true)!==bytes.length||
      view(bytes).getUint32(8,true)!==1)fail("unsupported or incomplete RUSE v1");
    return {sampleSlots:Array.from(bytes.subarray(RUSE_SAMPLE_SLOTS_AT,RUSE_SAMPLE_SLOTS_AT+8)),sampleFlips:storedSampleFlips(bytes)};
  }
  if(kind==="cbpt"){
    const parts=decodeStandaloneParts(bytes);
    return {generation:parts.generation,refs:parts.refs??[]};
  }
  if(kind==="cbks")return {generation:knobGeneration(bytes)};
  if(kind==="take"){takeWrapper(bytes);return {crc:crc32(bytes)};}
  if(kind==="sample"){sampleWrapper(bytes);return {};}
  return null;
}
// Allocation may use only a complete supported native reference observation.
export function nativeReferencedSampleSlots(bytes){
  const {sampleSlots,sampleFlips}=readFormat("ncs",bytes);
  const refs=new Set();
  for(const slot of [...sampleSlots,...sampleFlips.map(step=>step.slot)]){
    if(slot===255)continue;
    if(!integer(slot,0,127))fail("Unsupported native sample reference");
    refs.add(slot);
  }
  return refs;
}

// Offline Save As helper. Relocate only the known RUSE v1 base PCM and
// active Sample Flip fields; leave all other native project bytes intact.
// The caller owns a separately verified free-slot plan.
export function relocateNativeSampleSlots(bytes,slots){
  if(!(bytes instanceof Uint8Array)||!(slots instanceof Map)||
     [...slots].some(([from,to])=>!integer(from,0,127)||!integer(to,0,127))||
     new Set(slots.values()).size!==slots.size)fail("Invalid PCM relocation plan");
  const {sampleSlots,sampleFlips}=readFormat("ncs",bytes);
  const out=Uint8Array.from(bytes);
  for(const [i,slot] of sampleSlots.entries())if(slots.has(slot))out[RUSE_SAMPLE_SLOTS_AT+i]=slots.get(slot);
  for(const {track,pattern,step,slot} of sampleFlips)if(slots.has(slot))
    out[RUSE_PATTERN_AT+(track-1)*RUSE_TRACK_STRIDE+(pattern-1)*RUSE_PATTERN_STRIDE+(step-1)*8+5]=slots.get(slot);
  return out;
}
const supported=kind=>["ncs","cbpt","cbks","take","sample"].includes(kind);
// Match the actual recall listings in hub-parts-file.h and
// buddy-play-knob-file.h, including their optional numeric prefix. A slot
// with a noncanonical prefix can still compete in the device's read path.
function currentSidecar(row,project){
  if(row.space!=="pcm")return null;
  const m=/^(?:\d+_)?CB (Parts|Knobs) (\d{2})-(\d{4})\.wav$/i.exec(row.name);
  if(!m||Number(m[2])!==project||Number(m[3])===0)return null;
  return {row,kind:m[1].toLowerCase()==="parts"?"cbpt":"cbks",generation:Number(m[3])};
}
const newerGeneration=(a,b)=>{
  const delta=(a+9999-b)%9999;
  return delta>0&&delta<5000;
};

// Derive file identities, not semantic coverage, from an independently
// inventoried local copy. The caller explicitly supplies the proposed
// identity; nothing here establishes a durable card/pack/song identity.
export async function deriveSongDependencyDraft(identity,source){
  if(!identity||Object.keys(identity).length!==4||
    !["songId","revision","name","binding"].every(key=>Object.hasOwn(identity,key)))
    fail("Expected proposed song identity and binding only");
  const features=Object.fromEntries(SONG_FEATURES.map(key=>[key,{state:"unsupported",files:[]}]));
  features.project={state:"missing",files:[]};
  const manifest=validateSongManifest({version:1,route:"dock",...identity,files:[],features});
  if(!sameBinding(manifest.binding,source?.binding)||!source?.stillCurrent?.()||
    !Array.isArray(source.inventory)||!source.inventory.every(locatorOk)||
    typeof source.readFile!=="function")fail("Copied-pack inventory or proposed binding unverified");
  const inventory=structuredClone(source.inventory);
  const frozen={...source,inventory};
  const add=async(kind,space,slot,generation)=>{
    if(!source.stillCurrent())fail("Copied-pack inventory changed");
    const rows=inventory.filter(row=>row.space===space&&row.slot===slot);
    if(rows.length!==1)fail("Missing or ambiguous "+space+" slot "+slot);
    const row=rows[0],raw=await source.readFile(row,MAX_BYTES);
    if(!(raw instanceof Uint8Array)||!raw.length||raw.length>MAX_BYTES||!source.stillCurrent())
      fail("Invalid or changed copied file: "+row.name);
    const bytes=Uint8Array.from(raw),format=readFormat(kind,bytes);
    if(generation!==format.generation)fail("Archive generation/name mismatch: "+row.name);
    const file={id:kind+"-"+slot,kind,locator:row,size:bytes.length,
      checksum:await digest(bytes,"sha256"),...(generation===undefined?{}:{generation})};
    manifest.files.push(file);
    return {file,format};
  };
  const native=await add("ncs","project",manifest.binding.projectSlot);
  manifest.features.project={state:"present",files:[native.file.id]};
  const candidates=inventory.map(row=>currentSidecar(row,manifest.binding.projectSlot)).filter(Boolean);
  const newest=kind=>{
    const list=candidates.filter(c=>c.kind===kind);
    if(!list.length)return null;
    const winners=list.filter(a=>list.every(b=>a===b||newerGeneration(a.generation,b.generation)));
    if(winners.length!==1)fail("Ambiguous newest "+kind+" generation");
    return winners[0];
  };
  const parts=newest("cbpt"),knobs=newest("cbks");
  let part=null;
  if(parts){
    part=await add("cbpt","pcm",parts.row.slot,parts.generation);
    // The file is identified, but the draft cannot certify rack assignment
    // semantics (or any live module capability).
    manifest.features.engineAssignments={state:"missing",files:[part.file.id]};
  }
  if(knobs){
    const knob=await add("cbks","pcm",knobs.row.slot,knobs.generation);
    manifest.features.buddyPlayKnobs={state:"missing",files:[knob.file.id]};
  }
  const audio=new Map(),takeRefs=part?.format.refs?.filter(Boolean)??[];
  for(const ref of takeRefs){
    if(!audio.has(ref.slot))audio.set(ref.slot,await add("take","pcm",ref.slot));
    const take=audio.get(ref.slot);
    if(take.file.size!==ref.size||take.format.crc!==ref.crc32)
      fail("Assigned take reference differs at slot "+ref.slot);
  }
  if(takeRefs.length)manifest.features.takes={state:"present",files:[part.file.id,...Array.from(audio.values(),x=>x.file.id)]};
  const refs=[...new Set([...native.format.sampleSlots,...native.format.sampleFlips.map(x=>x.slot)])];
  for(const slot of refs){
    if(!integer(slot,0,127))fail("Unsupported native PCM slot "+slot);
    if(!audio.has(slot))audio.set(slot,await add("sample","pcm",slot));
  }
  manifest.features.samples={state:"present",files:refs.map(slot=>audio.get(slot).file.id)};
  const checked=validateSongManifest(manifest);
  // Use the normal observer on fresh reads. Recheck every byte, generation,
  // both kinds of references, and the caller's inventory lease.
  const evidence=await observeSongFiles(checked,frozen);
  if(evidence.state!=="observed"||evidence.files.some(file=>file.state!=="verified"))
    fail("Copied dependency draft failed readback: "+JSON.stringify(evidence.diagnostics));
  return {version:1,scope:"offline-copy-not-live",state:"dependency-draft",stage:"unpublished",
    manifest:checked,files:evidence.files,baseAssignments:evidence.baseAssignments,sampleFlips:evidence.sampleFlips};
}


export async function observeSongFiles(value,source){
  const manifest=validateSongManifest(value);
  const observedBinding=bindingOk(source?.binding)?{
    libraryId:source.binding.libraryId,packId:source.binding.packId,
    packSlot:source.binding.packSlot,projectSlot:source.binding.projectSlot
  }:null;
  const invalid=state=>({scope:"file-bytes-only",state,binding:observedBinding,
    files:manifest.files.map(f=>({id:f.id,state:"unverified"})),diagnostics:[],baseAssignments:[],sampleFlips:[]});
  const current=()=>{try{return source?.stillCurrent?.()===true;}catch{return false;}};
  if(!sameBinding(observedBinding,manifest.binding))return invalid("wrong-binding");
  if(!current())return invalid("retired");
  if(!Array.isArray(source.inventory)||!source.inventory.every(locatorOk)||
    typeof source.readFile!=="function")return invalid("inventory-unverified");
  const inventory=structuredClone(source.inventory),files=[],diagnostics=[],decoded=new Map();
  const status=(file,state,reason)=>{
    files.push({id:file.id,state});diagnostics.push({id:file.id,reason});
  };
  for(const file of manifest.files){
    if(!current())return invalid("retired");
    const matches=inventory.filter(row=>sameSlot(row,file.locator));
    if(!matches.length){status(file,"missing","slot-not-listed");continue;}
    if(matches.length!==1){status(file,"unverified","ambiguous-slot");continue;}
    const row=matches[0];
    if(!sameLocator(row,file.locator)){status(file,"changed","locator-changed");continue;}
    if(!supported(file.kind)||file.size>MAX_BYTES){status(file,"unsupported","unvalidated-format-or-size");continue;}
    // The read callback must enforce the bound before allocating/reading.
    let raw;
    try{raw=await source.readFile({space:row.space,slot:row.slot,name:row.name},MAX_BYTES);}
    catch{if(!current())return invalid("retired");status(file,"unverified","read-failed");continue;}
    if(!current())return invalid("retired");
    if(raw==null){status(file,"missing","file-not-read");continue;}
    if(!(raw instanceof Uint8Array)||!raw.length||raw.length>MAX_BYTES){status(file,"unverified","unbounded-or-invalid-read");continue;}
    // Detach from any borrowed transfer buffer before hashing asynchronously.
    const bytes=Uint8Array.from(raw);
    let format,checksum;
    try{format=readFormat(file.kind,bytes);}
    catch(error){status(file,"corrupt",error.message);continue;}
    try{checksum=await digest(bytes,file.checksum.algorithm,format.crc);}
    catch{if(!current())return invalid("retired");status(file,"unverified","digest-failed");continue;}
    if(!current())return invalid("retired");
    if(bytes.length!==file.size||checksum.value!==file.checksum.value||
      format.generation!==file.generation){status(file,"changed","byte-identity-or-generation-changed");continue;}
    const actual={id:file.id,kind:file.kind,locator:{space:row.space,slot:row.slot,name:row.name},
      size:bytes.length,checksum,...(format.generation===undefined?{}:{generation:format.generation}),state:"verified"};
    files.push(actual);decoded.set(file.id,format);
  }

  // A manifest can contain exact checksums for unrelated Parts and WAV files.
  // On dock, verify that the embedded assigned-take references really resolve
  // to these independently read WAVs. Do not confuse matching bytes with
  // unrelated/copied PCM or silently ignore an omitted reference.
  const unverify=(file,reason)=>{
    const i=files.findIndex(f=>f.id===file.id);
    if(i>=0&&files[i].state==="verified")files[i]={id:file.id,state:"unverified"};
    diagnostics.push({id:file.id,reason});
  };
  if(manifest.route==="dock"){
    // Exact old bytes are not the archive a fresh FM-1 would necessarily
    // select. Guard the full observed pack listing, not only manifest names.
    // A newer *listed* candidate may be corrupt; until independently proven
    // fallback, do not assume it will be skipped. An isolated retained export
    // deliberately contains only its own dependency files and is not live
    // application evidence.
    const candidates=inventory.map(row=>currentSidecar(row,manifest.binding.projectSlot)).filter(Boolean);
    for(const kind of ["cbpt","cbks"]){
      const expected=manifest.files.filter(file=>file.kind===kind);
      const listed=candidates.filter(c=>c.kind===kind);
      if(!expected.length&&listed.length){
        for(const native of manifest.files.filter(file=>file.kind==="ncs"))
          unverify(native,"project-sidecar-omitted");
      }
      for(const file of expected){
        if(listed.some(c=>!sameLocator(c.row,file.locator)&&
          (c.generation===file.generation||newerGeneration(c.generation,file.generation))))
          unverify(file,"sidecar-generation-shadowed");
      }
    }
    const referenced=new Set();
    for(const part of manifest.files.filter(f=>f.kind==="cbpt")){
      const parsed=decoded.get(part.id);
      if(!parsed)continue;
      for(const ref of parsed.refs.filter(Boolean)){
        const take=manifest.files.find(f=>f.kind==="take"&&f.locator.space==="pcm"&&f.locator.slot===ref.slot);
        if(take)referenced.add(take.id);
        if(!take||take.size!==ref.size||decoded.get(take.id)?.crc!==ref.crc32){
          unverify(part,"assigned-take-reference-unverified");
          if(take)unverify(take,"assigned-take-reference-mismatch");
        }
        if(manifest.features.takes.state!=="present"||!take||
          !manifest.features.takes.files.includes(take.id)||!manifest.features.takes.files.includes(part.id))
          unverify(part,"assigned-take-not-covered");
      }
    }
    for(const take of manifest.files.filter(f=>f.kind==="take"))
      if(!referenced.has(take.id))unverify(take,"no-verified-parts-reference");
  }
  // A perfectly hashed native project can still refer to an omitted or
  // unrelated sample. Resolve its actual eight base assignments after Parts
  // validation, so a take already refused by a ref mismatch cannot qualify.
  // Also inspect active stored Sample Flip slots, not full sample/region semantics.
  const baseAssignments=[],sampleFlips=[];
  if(["dock","bridge"].includes(manifest.route)){
    const samples=manifest.features.samples;
    for(const native of manifest.files.filter(f=>f.kind==="ncs")){
      const parsed=decoded.get(native.id);
      if(!parsed){
        baseAssignments.push({id:native.id,state:"unverified",tracks:[]});
        sampleFlips.push({id:native.id,state:"unverified",steps:[]});
        continue;
      }
      const resolveSlot=slot=>{
        const result=(state,fileId=null)=>({state,fileId});
        if(!integer(slot,0,127))return result("unknown-slot");
        if(samples.state==="absent"){
          // Absence is not established by seeing no row; an inventory can be
          // incomplete. But a listed assigned slot contradicts absence.
          return result(inventory.some(row=>row.space==="pcm"&&row.slot===slot)?
            "listed-assignment-contradicts-absence":"empty-or-unobserved");
        }
        if(samples.state!=="present")return result("feature-unverified");
        const file=manifest.files.find(f=>f.locator.space==="pcm"&&f.locator.slot===slot);
        if(!file)return result("missing-manifest-audio");
        if(!["sample","take"].includes(file.kind))return result("not-audio",file.id);
        if(!samples.files.includes(file.id))return result("not-covered",file.id);
        if(files.find(f=>f.id===file.id)?.state!=="verified")return result("unverified-audio",file.id);
        return result("verified",file.id);
      };
      const tracks=parsed.sampleSlots.map((slot,i)=>({track:i+1,slot,...resolveSlot(slot)}));
      const unresolved=tracks.filter(track=>track.state!=="verified"&&
        !["empty-or-unobserved","feature-unverified"].includes(track.state));
      if(unresolved.length){
        // File hashes alone cannot authorize the whole native revision with
        // a known inconsistent dependency tree.
        for(const track of unresolved)unverify(native,"base-track-"+track.track+"-"+track.state);
      }
      baseAssignments.push({id:native.id,state:unresolved.length?"incomplete":
        tracks.every(track=>track.state==="verified")?"verified-base-only":"unverified",tracks});
      // An explicit active override is a stored dependency. Even an unobserved
      // slot or absent/unverified feature cannot authorize dropping that file.
      // Inspect all stored patterns, not only the currently selected chain.
      const steps=parsed.sampleFlips.map(step=>({...step,...resolveSlot(step.slot)}));
      const missing=steps.filter(step=>step.state!=="verified");
      for(const step of missing)
        unverify(native,"flip-track-"+step.track+"-pattern-"+step.pattern+"-step-"+step.step+"-"+step.state);
      sampleFlips.push({id:native.id,state:missing.length?"incomplete":
        steps.length?"verified-flips-only":"none-stored",steps});
    }
  }
  if(!current())return invalid("retired");
  return {scope:"file-bytes-only",state:"observed",binding:observedBinding,files,diagnostics,baseAssignments,sampleFlips};
}
