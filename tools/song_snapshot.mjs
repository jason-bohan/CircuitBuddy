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
import {deriveSongDependencyDraft,observeSongFiles} from "../web/song-file-evidence.js";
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
function readRegular(path,limit){
  const before=lstatSync(path);
  if(!before.isFile()||before.size<=0||before.size>limit)fail("Invalid or oversized regular file: "+basename(path));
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
  }else if(command==="gridfx-evidence"&&args.length===2){
    const [pack,manifestPath]=args,expected=decodeSongManifest(readRegular(manifestPath,1024*1024));
    console.log(JSON.stringify(observeCopiedGridFx(expected,pack)));
  }else fail("Usage: node tools/song_snapshot.mjs draft-copy <LOCAL-COPIED-pack> <proposed-identity.json>\n"+
    "       node tools/song_snapshot.mjs retain-copy <LOCAL-COPIED-pack> <expected-manifest.json> <new-local-folder>\n"+
    "       node tools/song_snapshot.mjs verify <expected-manifest.json> <snapshot-folder>\n"+
    "       node tools/song_snapshot.mjs export-recovery <expected-manifest.json> <snapshot-folder> <new-local-folder>\n"+
    "       node tools/song_snapshot.mjs gridfx-evidence <LOCAL-COPIED-pack> <expected-manifest.json>");
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
  try{await main();}catch(error){console.error(error.message);process.exitCode=1;}
}
