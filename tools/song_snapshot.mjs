// Portable retained-song snapshot from an owner-selected LOCAL COPY of a pack.
// No physical card writes, live restore, device selection or live identity claims.
import {closeSync,constants,fstatSync,fsyncSync,lstatSync,mkdirSync,openSync,
  readSync,readdirSync,realpathSync,writeFileSync} from "node:fs";
import {createHash,randomUUID} from "node:crypto";
import {crc32} from "node:zlib";
import {basename,dirname,isAbsolute,join,relative,resolve,sep} from "node:path";
import {fileURLToPath} from "node:url";
import {isDeepStrictEqual as same} from "node:util";
import {SONG_FEATURES,validateSongManifest} from "../web/song-manifest.js";
import {decodeSongManifest} from "../web/song-publication.js";
import {deriveSongDependencyDraft,observeSongFiles,nativeReferencedSampleSlots,relocateNativeSampleSlots} from "../web/song-file-evidence.js";
import {songTitleLocator} from "../web/song-title-record.js";
import {decodeStandaloneParts} from "../web/standalone-parts.js";
import {verifyRetainedSongSnapshot} from "../web/song-save-transaction.js";

const MAX_FILE=16*1024*1024,MAX_ARCHIVE=2*1024*1024;
const fail=message=>{throw Error(message);};
function directory(path){
  if(!lstatSync(path).isDirectory())fail("Use an ordinary local directory (not a symlink).");
  return realpathSync(path);
}
function unchanged(a,b){
  return a.dev===b.dev&&a.ino===b.ino&&a.size===b.size&&a.mtimeMs===b.mtimeMs&&a.ctimeMs===b.ctimeMs;
}
function readRegular(path,limit,allowEmpty=false){
  const before=lstatSync(path);
  if(!before.isFile()||(!allowEmpty&&before.size<=0)||before.size>limit)fail("Invalid or oversized regular file: "+basename(path));
  const fd=openSync(path,constants.O_RDONLY|(constants.O_NONBLOCK??0)|(constants.O_NOFOLLOW??0));
  try{
    const start=fstatSync(fd);
    if(!start.isFile()||!unchanged(before,start))fail("File changed before read.");
    const bytes=Buffer.alloc(start.size);
    let at=0;
    while(at<bytes.length){
      const length=readSync(fd,bytes,at,bytes.length-at,at);
      if(!length)fail("File changed during read.");
      at+=length;
    }
    if(!unchanged(start,fstatSync(fd)))fail("File changed during read.");
    return bytes;
  }finally{closeSync(fd);}
}
function writeExclusive(path,bytes){
  const fd=openSync(path,"wx",0o600);
  try{writeFileSync(fd,bytes);fsyncSync(fd);}
  finally{closeSync(fd);}
}
function checksum(bytes,algorithm){
  if(algorithm==="sha256")return {algorithm,value:createHash("sha256").update(bytes).digest("hex")};
  if(algorithm==="crc32")return {algorithm,value:crc32(bytes).toString(16).padStart(8,"0")};
  return fail("Unknown checksum algorithm.");
}
const inside=(parent,child)=>{
  const rel=relative(parent,child);
  return rel===""||(!isAbsolute(rel)&&rel!==".."&&!rel.startsWith(".."+sep));
};
const depKey=i=>"dep-"+String(i).padStart(3,"0");
function listFolder(folder,space,extension){
  return readdirSync(folder).flatMap(name=>{
    const match=/^(\d+)_.+\.(wav|ncs)$/i.exec(name);
    if(!match||match[2].toLowerCase()!==extension)return [];
    return [{space,slot:Number(match[1])+(space==="project"?1:0),name}];
  });
}
function copySource(pack){
  const root=directory(pack),sessions=directory(join(root,"Sessions")),pcm=directory(join(root,"PCM"));
  const inventory=[...listFolder(sessions,"project","ncs"),...listFolder(pcm,"pcm","wav"),
    ...readdirSync(root).filter(name=>/\.dse$/i.test(name)).map(name=>({space:"pack",slot:null,name}))];
  function readFile(locator,limit){
    // Locator names come from an actual independent directory listing. No
    // recursion or arbitrary path escapes from the selected local copy.
    if(!inventory.some(row=>same(row,locator)))fail("Unknown copied-pack locator.");
    const parent=locator.space==="project"?sessions:locator.space==="pcm"?pcm:root;
    return readRegular(join(parent,locator.name),limit);
  }
  return {root,inventory,readFile};
}
function requireComplete(manifest){
  if(manifest.route!=="dock"||manifest.features.project.state!=="present"||
    !SONG_FEATURES.every(key=>["present","absent"].includes(manifest.features[key].state)))
    fail("Use a complete expected standalone song manifest; unsupported feature coverage cannot be retained as complete.");
}
function readArchive(path){
  const bytes=readRegular(path,MAX_ARCHIVE);
  const archive=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes));
  // The writer uses exact compact JSON; refuse duplicate keys, trailing data,
  // noncanonical escape variants or other readback ambiguity.
  if(!bytes.equals(Buffer.from(JSON.stringify(archive))))fail("Invalid snapshot metadata bytes.");
  return {archive,bytes};
}
export async function observeRetainedSong(expected,destination){
  const manifest=validateSongManifest(expected);
  requireComplete(manifest);
  const root=directory(destination),metadata=join(root,"archive.json");
  const first=readArchive(metadata),archive=first.archive;
  if(archive?.kind!=="retained-snapshot"||!Array.isArray(archive.entries)||archive.entries.length!==manifest.files.length||
    !same(archive.manifest,manifest)||typeof archive.snapshotId!=="string"||
    !/^[A-Za-z0-9_-]{1,96}$/.test(archive.snapshotId))fail("Snapshot does not match independently expected manifest.");
  const names=["archive.json",...manifest.files.map((_,i)=>depKey(i))].sort();
  if(!same(readdirSync(root).sort(),names))fail("Missing or unexpected snapshot object.");
  for(const [i,entry] of archive.entries.entries())
    if(entry?.key!==depKey(i)||!same(entry.file,manifest.files[i]))fail("Ambiguous or mismatched retained object.");
  // Archive locators come from the validated mapping of the actual opaque
  // object inventory. This is not a live pack listing: it cannot prove
  // absent physical files, but it must resolve every stored dependency.
  // Re-run the format and cross-file observer even for an old snapshot whose
  // prior writer might have checked only hashes or used older format rules.
  const evidence=await observeSongFiles(manifest,{
    binding:manifest.binding,inventory:archive.entries.map(entry=>entry.file.locator),
    stillCurrent:()=>true,
    readFile:(locator,limit)=>{
      const entry=archive.entries.find(e=>same(e.file.locator,locator));
      if(!entry)fail("Unknown retained locator.");
      return readRegular(join(root,entry.key),limit);
    }
  });
  if(evidence.state!=="observed"||evidence.files.some(file=>file.state!=="verified"))
    fail("Retained dependency evidence failed: "+JSON.stringify(evidence.diagnostics));
  const observed=archive.entries.map((entry,i)=>{
    const file=evidence.files[i];
    if(file.id!==entry.file.id)fail("Mismatched retained evidence.");
    return {key:entry.key,size:file.size,checksum:file.checksum,state:file.state};
  });
  const second=readArchive(metadata);
  if(!first.bytes.equals(second.bytes)||!same(readdirSync(root).sort(),names))
    fail("Snapshot metadata or inventory changed during verified readback.");
  const receipt={archive,readback:second.archive,observedSnapshotId:second.archive.snapshotId,
    observedScope:"retained-snapshot",observed};
  if(verifyRetainedSongSnapshot(manifest,receipt).state!=="retained-verified")fail("Retained file bytes do not match expected revision.");
  return receipt;
}
// The draft is a read-only preparation step. It cannot be installed or
// retained as a complete song, and the proposed binding is owner input.
export async function draftCopiedSong(identity,pack){
  const source=copySource(pack);
  return deriveSongDependencyDraft(identity,{binding:identity?.binding,
    inventory:source.inventory,readFile:source.readFile,
    stillCurrent:()=>{
      try{
        const now=copySource(pack);
        return now.root===source.root&&same(now.inventory,source.inventory);
      }catch{return false;}
    }});
}
export async function retainCopiedSong(expected,pack,destination){
  const manifest=validateSongManifest(expected);requireComplete(manifest);
  const source=copySource(pack);
  const output=join(directory(dirname(resolve(destination))),basename(resolve(destination)));
  if(inside(source.root,output)||inside(output,source.root))fail("Backup directory must be outside the copied pack.");
  // The owner chooses the offline copy and the expected binding. This is
  // only byte verification in the copy's selected scope, never live identity.
  const evidence=await observeSongFiles(manifest,{binding:manifest.binding,inventory:source.inventory,
    stillCurrent:()=>true,readFile:source.readFile});
  if(evidence.state!=="observed"||evidence.files.some(file=>file.state!=="verified"))
    fail("Copied pack does not match expected dependencies: "+JSON.stringify(evidence.diagnostics));
  // Only after all refs and format checks pass, create a distinct *new* folder.
  // An interrupted write leaves a partial folder, never an overwrite or
  // silently repaired backup. Caller can choose another destination.
  mkdirSync(output,{mode:0o700});
  const archive={kind:"retained-snapshot",snapshotId:randomUUID(),manifest,
    entries:manifest.files.map((file,i)=>({file,key:depKey(i)}))};
  for(const {file,key} of archive.entries){
    const bytes=source.readFile(file.locator,MAX_FILE);
    if(bytes.length!==file.size||!same(checksum(bytes,file.checksum.algorithm),file.checksum))
      fail("Copied-pack source changed before retention: "+file.id);
    const retained=join(output,key);
    writeExclusive(retained,bytes);
    const reread=readRegular(retained,MAX_FILE);
    if(reread.length!==file.size||!same(checksum(reread,file.checksum.algorithm),file.checksum))
      fail("Retained object readback mismatch: "+file.id);
  }
  // Publish exactly once, after every object has been independently reread.
  writeExclusive(join(output,"archive.json"),Buffer.from(JSON.stringify(archive)));
  return observeRetainedSong(manifest,output);
}
// Export only the independently expected song dependencies into a new
// ordinary local directory. This is a recovery work copy, not a full pack,
// a native Save, a committed live revision or an installable card image.
export async function exportRetainedSong(expected,snapshot,destination){
  const manifest=validateSongManifest(expected);requireComplete(manifest);
  const root=directory(snapshot);
  const output=join(directory(dirname(resolve(destination))),basename(resolve(destination)));
  if(inside(root,output)||inside(output,root))fail("Recovery directory must be outside the snapshot.");
  const receipt=await observeRetainedSong(manifest,root);
  // The retained object mapping uses opaque names. Before materializing
  // anything, require an unambiguous portable Sessions/PCM filename with
  // the same numeric slot as the independently expected manifest.
  const paths=receipt.archive.entries.map(({file,key})=>{
    const {space,slot,name}=file.locator;
    const match=/^(\d+)_.+\.(ncs|wav)$/i.exec(name);
    const project=space==="project";
    if(!["project","pcm"].includes(space)||!match||Number(match[1])+(project?1:0)!==slot||
      match[2].toLowerCase()!==(project?"ncs":"wav")||/[<>|?*"\\:]/.test(name))
      fail("Unsafe or unsupported recovery locator: "+file.id);
    return {file,key,folder:project?"Sessions":"PCM",name};
  });
  if(new Set(paths.map(p=>p.folder+"/"+p.name.toLowerCase())).size!==paths.length)
    fail("Ambiguous recovery filenames.");
  mkdirSync(output,{mode:0o700});
  for(const folder of ["Sessions","PCM"])mkdirSync(join(output,folder),{mode:0o700});
  for(const {file,key,folder,name} of paths){
    const bytes=readRegular(join(root,key),MAX_FILE);
    if(bytes.length!==file.size||!same(checksum(bytes,file.checksum.algorithm),file.checksum))
      fail("Retained object changed before export: "+file.id);
    writeExclusive(join(output,folder,name),bytes);
  }
  // Inspect the actual new directory rather than reusing expected metadata.
  // The observer checks complete byte identities plus native/Parts/take
  // cross-file references. The original archive is read again independently.
  const copied=copySource(output);
  if(copied.inventory.length!==paths.length)fail("Unexpected recovery inventory.");
  const evidence=await observeSongFiles(manifest,{binding:manifest.binding,
    inventory:copied.inventory,stillCurrent:()=>true,readFile:copied.readFile});
  if(evidence.state!=="observed"||evidence.files.length!==manifest.files.length||evidence.files.some(file=>file.state!=="verified"))
    fail("Recovery copy dependency evidence failed: "+JSON.stringify(evidence.diagnostics));
  const again=await observeRetainedSong(manifest,root);
  if(!same(receipt.archive,again.archive))fail("Snapshot metadata changed during export.");
  return {version:1,state:"recovery-copy-verified",scope:"offline-copy-not-live",
    snapshotId:receipt.archive.snapshotId,songId:manifest.songId,revision:manifest.revision,
    binding:manifest.binding,files:evidence.files};
}
// Offline Save As preparation, not a whole-pack clone or native SAVE.
// Reserve new slots from the actual source inventory, even though the
// fresh output directory holds only A and B's dependency subset.
function duplicateInventory(pack){
  const source=copySource(pack),slots=new Set();
  for(const [folder,ext,space,max] of [["Sessions","ncs","project",64],["PCM","wav","pcm",127]]){
    const names=readdirSync(join(source.root,folder)).filter(name=>name.toLowerCase().endsWith("."+ext));
    const rows=source.inventory.filter(row=>row.space===space);
    if(names.length!==rows.length)fail("Unrecognized "+space+" filename in source inventory.");
    for(const row of rows){
      const key=space+":"+row.slot;
      if(!Number.isInteger(row.slot)||row.slot<(space==="project"?1:0)||row.slot>max||slots.has(key)||
         !lstatSync(join(source.root,folder,row.name)).isFile())fail("Ambiguous or unsafe source inventory.");
      slots.add(key);
    }
  }
  if(source.inventory.some(row=>row.space==="pack"))fail("Hosted engine dependencies are not supported by offline Save As.");
  return source;
}
function portableSongPath(file){
  const {space,slot,name}=file.locator,project=space==="project";
  const match=/^(\d+)_.+\.(ncs|wav)$/i.exec(name);
  if(!["project","pcm"].includes(space)||!match||Number(match[1])+(project?1:0)!==slot||
     match[2].toLowerCase()!==(project?"ncs":"wav")||/[<>|?*"\\:]/.test(name))
    fail("Unsafe or unsupported copy locator: "+file.id);
  return {folder:project?"Sessions":"PCM",name};
}
const numberPrefix=n=>String(n).padStart(2,"0");
function relocateTakeRefs(bytes,slots){
  const parsed=decodeStandaloneParts(bytes),out=Buffer.from(bytes);
  if(parsed.refs){
    const at=44+out.readUInt32LE(40)-48;
    for(const [i,ref] of parsed.refs.entries())if(ref&&slots.has(ref.slot))out[at+i*8]=slots.get(ref.slot)+1;
  }
  decodeStandaloneParts(out);
  return out;
}
async function verifyCopiedSong(manifest,source,stillCurrent){
  const evidence=await observeSongFiles(manifest,{binding:manifest.binding,inventory:source.inventory,
    stillCurrent,readFile:source.readFile});
  if(evidence.state!=="observed"||evidence.files.length!==manifest.files.length||
     evidence.files.some(file=>file.state!=="verified"))fail("Copied song dependencies unverified: "+JSON.stringify(evidence.diagnostics));
  return evidence;
}
function exactSourceBytes(source,file){
  const bytes=source.readFile(file.locator,MAX_FILE);
  if(bytes.length!==file.size||!same(checksum(bytes,file.checksum.algorithm),file.checksum))fail("Copied source bytes changed: "+file.id);
  return bytes;
}
// Whole-pack copying is opt-in; unknown ordinary assets are preserved as
// opaque bytes, never interpreted as verified song features. A bounded tree
// preflight also rejects aliases that would collide on a portable filesystem.
function portableComponent(name){
  return name.normalize("NFC")===name&&!/[<>|?*"\\:/\x00-\x1f]/.test(name)&&
    !/[. ]$/.test(name)&&!/^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)/i.test(name);
}
function wholePackInventory(root){
  const entries=[];
  function walk(parent,parts){
    if(parts.length>16||directory(parent)!==parent)fail("Unsafe copied-pack directory.");
    const names=readdirSync(parent).sort(),seen=new Set();
    for(const name of names){
      const key=name.toLowerCase();
      if(!portableComponent(name)||seen.has(key)||entries.length>=4096)fail("Unsafe, ambiguous or oversized copied-pack tree: "+name);
      seen.add(key);
      const path=join(parent,name),components=[...parts,name],stat=lstatSync(path);
      if(stat.isDirectory()){
        entries.push({components,kind:"directory"});
        walk(path,components);
      }else if(stat.isFile()){
        const bytes=readRegular(path,MAX_FILE,true);
        entries.push({components,kind:"file",size:bytes.length,digest:checksum(bytes,"sha256").value});
      }else fail("Nonregular copied-pack entry: "+name);
    }
  }
  walk(root,[]);
  return entries;
}
function clonePackTree(source,output,entries){
  for(const entry of entries){
    const target=join(output,...entry.components);
    if(entry.kind==="directory"){mkdirSync(target,{mode:0o700});continue;}
    const bytes=readRegular(join(source,...entry.components),MAX_FILE,true);
    if(bytes.length!==entry.size||checksum(bytes,"sha256").value!==entry.digest)
      fail("Copied-pack entry changed before clone.");
    writeExclusive(target,bytes);
  }
}
function sortedTree(entries){
  return [...entries].sort((a,b)=>{
    const left=JSON.stringify(a.components),right=JSON.stringify(b.components);
    return left<right?-1:left>right?1:0;
  });
}
export async function duplicateCopiedSong(expected,proposal,pack,destination,{wholePack=false,previous=null}={}){
  const original=validateSongManifest(expected);requireComplete(original);
  if(!proposal||Object.keys(proposal).length!==3||
     !["songId","name","projectSlot"].every(key=>Object.hasOwn(proposal,key))||
     proposal.songId===original.songId||!Number.isInteger(proposal.projectSlot)||
     proposal.projectSlot<1||proposal.projectSlot>64||proposal.projectSlot===original.binding.projectSlot||
     typeof proposal.name!=="string"||! /^[A-Za-z0-9][A-Za-z0-9 _-]{0,15}$/.test(proposal.name)||
     proposal.name!==proposal.name.trim())fail("Use a distinct proposed song ID, portable 1–16 character title and project slot.");
  const root=directory(pack),output=join(directory(dirname(resolve(destination))),basename(resolve(destination)));
  let template=original,receipt=null,snapshotRoot=null,snapshotTree=null;
  if(previous){
    if(!wholePack)fail("Previous version requires a whole local pack copy.");
    template=validateSongManifest(previous.manifest);requireComplete(template);
    if(template.songId!==original.songId||!same(template.binding,original.binding)||template.revision>=original.revision)
      fail("Expected an older retained revision of the same bound song.");
    snapshotRoot=directory(previous.snapshot);
    if(inside(root,snapshotRoot)||inside(snapshotRoot,root)||inside(snapshotRoot,output)||inside(output,snapshotRoot))
      fail("Current pack, retained snapshot and destination must be separate.");
    snapshotTree=wholePackInventory(snapshotRoot);
    receipt=await observeRetainedSong(template,snapshotRoot);
  }
  const originalTree=wholePack?wholePackInventory(root):null;
  const source=duplicateInventory(pack);
  if(source.root!==root)fail("Copied-pack root changed.");
  if(inside(source.root,output)||inside(output,source.root))fail("Duplicate directory must be outside the copied pack.");
  const current=()=>{
    try{
      const next=duplicateInventory(pack);
      return next.root===source.root&&same(next.inventory,source.inventory);
    }catch{return false;}
  };
  // Empty native slot with leftover Parts/Knobs/title is not safely empty.
  const target=numberPrefix(proposal.projectSlot);
  const orphan=new RegExp("^(?:\\d+_)?CB (?:Parts|Knobs) "+target+"-\\d{4}\\.wav$","i");
  const bridgeOrphan=new RegExp("^(?:\\d+_)?JQ"+proposal.projectSlot+"-[a-z0-9]+\\.wav$","i");
  if(source.inventory.some(row=>row.space==="project"&&row.slot===proposal.projectSlot||
                                row.space==="pcm"&&(orphan.test(row.name)||bridgeOrphan.test(row.name)||
                                  songTitleLocator({id:row.slot,name:row.name})?.project===proposal.projectSlot-1)))
    fail("Proposed project slot is occupied or has orphan archives.");
  original.files.forEach(portableSongPath);
  template.files.forEach(portableSongPath);
  await verifyCopiedSong(original,source,current);
  const templateSource=receipt?{readFile(locator,limit){
    const entry=receipt.archive.entries.find(e=>same(e.file.locator,locator));
    if(!entry)fail("Unknown retained copy locator.");
    return readRegular(join(snapshotRoot,entry.key),limit);
  }}:source;
  const occupied=new Set(source.inventory.filter(row=>row.space==="pcm").map(row=>row.slot));
  // Even a missing PCM file can belong to another saved project. A
  // complete reference observation is required for all native sessions,
  // not just the expected manifest. Retain byte evidence across the plan.
  const nativeProof=source.inventory.filter(row=>row.space==="project").map(row=>{
    const bytes=source.readFile(row,MAX_FILE);
    for(const slot of nativeReferencedSampleSlots(bytes))occupied.add(slot);
    return {row,digest:checksum(bytes,"sha256").value};
  });
  const nativeCurrent=()=>{
    try{
      const next=duplicateInventory(pack);
      return next.root===source.root&&same(next.inventory,source.inventory)&&
        nativeProof.every(({row,digest})=>checksum(next.readFile(row,MAX_FILE),"sha256").value===digest);
    }catch{return false;}
  };
  const reserve=()=>{
    for(let slot=0;slot<128;slot++)if(!occupied.has(slot)){occupied.add(slot);return slot;}
    return fail("No free PCM slot for independent song copy.");
  };
  const relocated=new Map(),replacements=new Map(),modified=new Map();
  // Give assigned audio an independent slot before rewriting any Parts
  // references; ordinary native samples remain shared exactly.
  for(const file of template.files.filter(file=>file.kind==="take"||(receipt&&file.kind==="sample"))){
    // For a recovered revision, share an ordinary sample only if the
    // current exact name, slot and entire bytes match. Changed or absent
    // samples get a free slot; retained takes are always independent.
    if(file.kind==="sample"&&source.inventory.some(row=>same(row,file.locator))&&
       exactSourceBytes(templateSource,file).equals(source.readFile(file.locator,MAX_FILE)))continue;
    const slot=reserve();relocated.set(file.locator.slot,slot);
    replacements.set(file.id,{...file,locator:{space:"pcm",slot,
      name:numberPrefix(slot)+"_"+file.locator.name.slice(file.locator.name.indexOf("_")+1)}});
  }
  for(const file of template.files.filter(file=>["cbpt","cbks","ncs"].includes(file.kind))){
    let bytes=exactSourceBytes(templateSource,file),locator;
    if(file.kind==="ncs"){
      bytes=Buffer.from(relocateNativeSampleSlots(bytes,relocated));
      locator={space:"project",slot:proposal.projectSlot,name:numberPrefix(proposal.projectSlot-1)+"_"+proposal.name+".ncs"};
    }else{
      const slot=reserve();
      locator={space:"pcm",slot,name:numberPrefix(slot)+"_CB "+(file.kind==="cbpt"?"Parts":"Knobs")+" "+target+
        "-"+String(file.generation).padStart(4,"0")+".wav"};
      if(file.kind==="cbpt")bytes=relocateTakeRefs(bytes,relocated);
    }
    replacements.set(file.id,{...file,locator,size:bytes.length,checksum:checksum(bytes,file.checksum.algorithm)});
    modified.set(file.id,bytes);
  }
  const candidate=validateSongManifest({...template,songId:proposal.songId,name:proposal.name,revision:1,
    binding:{...template.binding,projectSlot:proposal.projectSlot},
    files:template.files.map(file=>replacements.get(file.id)??file)});
  const rows=original.files.map(file=>({file,source:file,bytes:null})).concat(
    candidate.files.filter(file=>replacements.has(file.id)).map(file=>({file,
      source:template.files.find(old=>old.id===file.id),bytes:modified.get(file.id)??null})));
  const names=rows.map(row=>{const path=portableSongPath(row.file);return (path.folder+"/"+path.name).toLowerCase();});
  if(new Set(names).size!==names.length||!current())fail("Ambiguous or changed copy plan.");
  const newRows=rows.slice(original.files.length);
  const addedEntries=[];
  if(wholePack){
    // Include all original opaque files, not just manifest dependencies.
    // Refuse a colliding portable name before the destination exists.
    if(originalTree.length+newRows.length>4096)fail("Oversized duplicate pack tree.");
    const occupiedPaths=new Set(originalTree.map(entry=>entry.components.join("/").toLowerCase()));
    for(const row of newRows){
      const {folder,name}=portableSongPath(row.file);
      if(!portableComponent(name)||occupiedPaths.has((folder+"/"+name).toLowerCase()))
        fail("Duplicate name collides with copied-pack content.");
      const bytes=row.bytes??exactSourceBytes(templateSource,row.source);
      addedEntries.push({components:[folder,name],kind:"file",size:bytes.length,digest:checksum(bytes,"sha256").value});
    }
    if(!current()||!same(originalTree,wholePackInventory(source.root))||
       (receipt&&!same(snapshotTree,wholePackInventory(snapshotRoot))))fail("Copied-pack or retained tree changed before clone.");
  }
  // No source or existing destination is touched. A partially written
  // new folder cannot count as success; retry only to a new folder.
  if(!nativeCurrent())fail("Native sample reference evidence changed before clone.");
  mkdirSync(output,{mode:0o700});
  if(wholePack)clonePackTree(source.root,output,originalTree);
  else for(const folder of ["Sessions","PCM"])mkdirSync(join(output,folder),{mode:0o700});
  for(const row of wholePack?newRows:rows){
    const bytes=exactSourceBytes(wholePack?templateSource:source,row.source);
    const {folder,name}=portableSongPath(row.file);
    writeExclusive(join(output,folder,name),row.bytes??bytes);
  }
  const copied=duplicateInventory(output);
  const copyCurrent=()=>{
    try{const next=duplicateInventory(output);return next.root===copied.root&&same(next.inventory,copied.inventory);}catch{return false;}
  };
  if(copied.inventory.length!==(wholePack?source.inventory.length+newRows.length:rows.length))fail("Unexpected duplicate work-copy inventory.");
  const a=await verifyCopiedSong(original,copied,copyCurrent);
  const b=await verifyCopiedSong(candidate,copied,copyCurrent);
  await verifyCopiedSong(original,source,current);
  if(!nativeCurrent())fail("Native sample reference evidence changed during copy.");
  if(wholePack&&(!same(originalTree,wholePackInventory(source.root))||
     !same(sortedTree([...originalTree,...addedEntries]),sortedTree(wholePackInventory(output)))))
    fail("Whole copied-pack tree readback mismatch.");
  if(receipt){
    const again=await observeRetainedSong(template,snapshotRoot);
    if(!same(receipt.archive,again.archive)||!same(snapshotTree,wholePackInventory(snapshotRoot)))
      fail("Retained revision changed during recovery.");
  }
  return {version:1,state:receipt?"previous-version-copy-verified":wholePack?"duplicate-pack-copy-verified":"duplicate-copy-verified",
    ...(receipt?{recoveredFrom:{songId:template.songId,revision:template.revision,snapshotId:receipt.archive.snapshotId}}:{}),
    scope:"offline-copy-not-live",stage:"unpublished",
    ...(wholePack?{originalTreeEntries:originalTree.length,addedFiles:addedEntries.length}:{}),
    original,candidate,originalFiles:a.files,candidateFiles:b.files};
}

// This supplemental observation is deliberately separate from v1's retained
// snapshot receipt. Grid FX also exist in a pack-wide file. A match between
// bytes is not proof which bank the actual Rhythm applies or that all FX
// semantics are supported. The repository-authored known layout is 16*7
// bytes, also embedded in RUSE v1 (tools/afterglow_pack.py).
const RUSE_SIZE=169092,GRIDFX_AT=0x2909c,GRIDFX_SIZE=112;
const sha256=bytes=>checksum(bytes,"sha256").value;
function readGridFxBank(root){
  try{
    const dirs=readdirSync(root).filter(n=>n.toLowerCase()==="gridfx");
    if(!dirs.length)return {state:"bank-missing"};
    if(dirs.length!==1)return {state:"bank-ambiguous"};
    const path=directory(join(root,dirs[0]));
    const names=readdirSync(path).filter(n=>/\.ncg$/i.test(n));
    if(!names.length)return {state:"bank-missing"};
    if(names.length!==1)return {state:"bank-ambiguous"};
    const name=names[0];
    if(name.toLowerCase()!=="00_gridfx.ncg")return {state:"bank-unsupported"};
    const candidate=join(path,name),stat=lstatSync(candidate);
    if(!stat.isFile())return {state:"bank-unverified"};
    if(stat.size!==GRIDFX_SIZE)return {state:"bank-unsupported"};
    const bytes=readRegular(candidate,GRIDFX_SIZE);
    return bytes.length===GRIDFX_SIZE?{state:"bank-observed",name,path,bytes}:{state:"bank-unverified"};
  }catch{return {state:"bank-unverified"};}
}
function readGridFxProject(manifest,pack){
  const source=copySource(pack);
  const files=manifest.files.filter(f=>f.kind==="ncs"&&manifest.features.project.files.includes(f.id));
  if(files.length!==1)return null;
  const file=files[0],matches=source.inventory.filter(row=>row.space==="project"&&row.slot===file.locator.slot);
  if(matches.length!==1||!same(matches[0],file.locator)||file.size!==RUSE_SIZE)return null;
  const bytes=source.readFile(matches[0],RUSE_SIZE);
  if(bytes.length!==RUSE_SIZE||!bytes.subarray(0,4).equals(Buffer.from("RUSE"))||
     bytes.readUInt32LE(4)!==RUSE_SIZE||bytes.readUInt32LE(8)!==1||
     !same(checksum(bytes,file.checksum.algorithm),file.checksum))return null;
  return {root:source.root,file,bytes};
}
export function observeCopiedGridFx(expected,pack){
  const manifest=validateSongManifest(expected);
  if(manifest.route!=="dock"||manifest.features.project.state!=="present")
    fail("Use an independently expected native dock project manifest.");
  const report={version:1,scope:"gridfx-bank-bytes-only",state:"project-unverified",
    hardwarePrecedence:"unverified",binding:manifest.binding,songId:manifest.songId,
    revision:manifest.revision,project:null,embedded:null,packBank:null};
  let first,second;
  try{first=readGridFxProject(manifest,pack);}catch{return report;}
  if(!first)return report;
  const bank=readGridFxBank(first.root);
  // Re-resolve the actual selected slot and the independent bank after
  // reading. Do not trust prior directory names or a manifest's digest alone.
  try{second=readGridFxProject(manifest,pack);}catch{return report;}
  if(!second||first.root!==second.root||!first.bytes.equals(second.bytes))return report;
  const again=readGridFxBank(second.root);
  const embedded=first.bytes.subarray(GRIDFX_AT,GRIDFX_AT+GRIDFX_SIZE);
  report.project={locator:first.file.locator,size:first.bytes.length,sha256:sha256(first.bytes)};
  report.embedded={offset:GRIDFX_AT,size:embedded.length,sha256:sha256(embedded)};
  report.state=bank.state;
  if(bank.state!==again.state||bank.name!==again.name||bank.path!==again.path||
     (bank.bytes&&!bank.bytes.equals(again.bytes))){
    report.state="bank-unverified";return report;
  }
  if(bank.state!=="bank-observed")return report;
  report.packBank={name:bank.name,size:bank.bytes.length,sha256:sha256(bank.bytes)};
  report.state=embedded.equals(bank.bytes)?"exact-bank-byte-match":"bank-byte-mismatch";
  return report;
}
async function main(){
  const [command,...args]=process.argv.slice(2);
  if(command==="draft-copy"&&args.length===2){
    const [pack,identityPath]=args;
    const identity=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(readRegular(identityPath,1024*1024)));
    console.log(JSON.stringify(await draftCopiedSong(identity,pack)));
  }else if(command==="retain-copy"&&args.length===3){
    const [pack,manifestPath,dest]=args,expected=decodeSongManifest(readRegular(manifestPath,1024*1024));
    const receipt=await retainCopiedSong(expected,pack,dest);
    console.log(JSON.stringify(verifyRetainedSongSnapshot(expected,receipt)));
  }else if(command==="verify"&&args.length===2){
    const [manifestPath,dest]=args,expected=decodeSongManifest(readRegular(manifestPath,1024*1024));
    const receipt=await observeRetainedSong(expected,dest);
    console.log(JSON.stringify(verifyRetainedSongSnapshot(expected,receipt)));
  }else if(command==="export-recovery"&&args.length===3){
    const [manifestPath,snapshot,dest]=args,expected=decodeSongManifest(readRegular(manifestPath,1024*1024));
    console.log(JSON.stringify(await exportRetainedSong(expected,snapshot,dest)));
  }else if(["duplicate-copy","duplicate-pack-copy"].includes(command)&&args.length===4){
    const [pack,manifestPath,identityPath,dest]=args;
    const expected=decodeSongManifest(readRegular(manifestPath,1024*1024));
    const identity=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(readRegular(identityPath,1024*1024)));
    console.log(JSON.stringify(await duplicateCopiedSong(expected,identity,pack,dest,{wholePack:command==="duplicate-pack-copy"})));
  }else if(command==="recover-previous-copy"&&args.length===6){
    const [pack,currentPath,previousPath,snapshot,identityPath,dest]=args;
    const current=decodeSongManifest(readRegular(currentPath,1024*1024));
    const manifest=decodeSongManifest(readRegular(previousPath,1024*1024));
    const identity=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(readRegular(identityPath,1024*1024)));
    console.log(JSON.stringify(await duplicateCopiedSong(current,identity,pack,dest,{wholePack:true,previous:{manifest,snapshot}})));
  }else if(command==="gridfx-evidence"&&args.length===2){
    const [pack,manifestPath]=args,expected=decodeSongManifest(readRegular(manifestPath,1024*1024));
    console.log(JSON.stringify(observeCopiedGridFx(expected,pack)));
  }else fail("Usage: node tools/song_snapshot.mjs draft-copy <LOCAL-COPIED-pack> <proposed-identity.json>\n"+
    "       node tools/song_snapshot.mjs retain-copy <LOCAL-COPIED-pack> <expected-manifest.json> <new-local-folder>\n"+
    "       node tools/song_snapshot.mjs verify <expected-manifest.json> <snapshot-folder>\n"+
    "       node tools/song_snapshot.mjs export-recovery <expected-manifest.json> <snapshot-folder> <new-local-folder>\n"+
    "       node tools/song_snapshot.mjs duplicate-copy <LOCAL-COPIED-pack> <expected-manifest.json> <new-identity.json> <new-local-folder>\n"+
    "       node tools/song_snapshot.mjs duplicate-pack-copy <LOCAL-COPIED-pack> <expected-manifest.json> <new-identity.json> <new-local-folder>\n"+
    "       node tools/song_snapshot.mjs recover-previous-copy <LOCAL-COPIED-pack> <current-manifest.json> <previous-manifest.json> <snapshot-folder> <new-identity.json> <new-local-folder>\n"+
    "       node tools/song_snapshot.mjs gridfx-evidence <LOCAL-COPIED-pack> <expected-manifest.json>");
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
  try{await main();}catch(error){console.error(error.message);process.exitCode=1;}
}
