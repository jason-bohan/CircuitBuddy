// SM2: pure logical song tree and read-only index rebuild. Adapters supply
// verified readback/identity evidence; this module never opens a project or writes.
export const SONG_MANIFEST_VERSION=1;
export const SONG_FEATURES=Object.freeze([
  "project","samples","regions","engineAssignments","patches","patterns",
  "verseFill","arrangement","mixer","fx","arp","kit","buddyPlayKnobs","takes"
]);
const routes={
  dock:["ncs","cbpt","cbks","engine","sample","take"],
  bridge:["ncs","cbSQ","cbks","engine","sample","take"],
  simulator:["simulator","ncs","engine","sample","take"],
  desktop:["desktop","sample","take"]
};
const projectKind={dock:"ncs",bridge:"ncs",simulator:"simulator",desktop:"desktop"};
// File kinds that can actually contain each feature. Data coverage still
// requires independent adapter observation: a format name alone is not proof.
const featureOwners={
  samples:["ncs","cbpt","cbSQ","sample","take","simulator","desktop"],
  regions:["ncs","cbpt","cbSQ","sample","take","simulator","desktop"],
  engineAssignments:["cbpt","cbSQ","engine","simulator","desktop"],
  patches:["ncs","cbpt","cbSQ","engine","simulator","desktop"],
  patterns:["ncs","cbpt","cbSQ","simulator","desktop"],
  verseFill:["ncs","cbpt","cbSQ","simulator","desktop"],
  arrangement:["ncs","cbpt","cbSQ","simulator","desktop"],
  mixer:["ncs","cbpt","cbSQ","simulator","desktop"],
  fx:["ncs","cbpt","cbSQ","simulator","desktop"],
  arp:["ncs","cbpt","cbSQ","simulator","desktop"],
  kit:["ncs","cbpt","cbSQ","sample","take","simulator","desktop"],
  buddyPlayKnobs:["cbks","simulator","desktop"],
  takes:["cbpt","take","cbSQ","simulator","desktop"]
};
const featureStates=["present","absent","unsupported","missing","corrupt"];
const observationStates=["verified","missing","corrupt","unsupported","unverified","changed"];
const own=(value,key)=>Object.hasOwn(value,key);
const plain=value=>value!==null && typeof value==="object" &&
  (Object.getPrototypeOf(value)===Object.prototype || Object.getPrototypeOf(value)===null);
const integer=(n,min,max)=>Number.isSafeInteger(n)&&n>=min&&n<=max;
const token=value=>typeof value==="string" && /^[A-Za-z0-9_-]{1,96}$/.test(value);
const uuid=value=>typeof value==="string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value);
const nameOk=value=>typeof value==="string" && value===value.trim() && value.length>0 &&
  !/[\x00-\x1f\x7f]/.test(value) && new TextEncoder().encode(value).length<=64;
const fileNameOk=value=>typeof value==="string" && value.length>0 && value.length<=192 &&
  value!=="." && value!==".." && !/[\\/:\x00-\x1f\x7f]/.test(value);
const fail=message=>{throw Error("Invalid song manifest: "+message);};
function keys(value,want,label){
  if(!plain(value) || Object.keys(value).length!==want.length || want.some(key=>!own(value,key)))fail(label);
}
const canonical=value=>Array.isArray(value)?value.map(canonical):
  plain(value)?Object.fromEntries(Object.keys(value).sort().map(key=>[key,canonical(value[key])])):value;
const signature=value=>JSON.stringify(canonical(value));
const same=(a,b)=>signature(a)===signature(b);
function bindingOk(value){
  return plain(value) && Object.keys(value).length===4 && token(value.libraryId) && token(value.packId) &&
    integer(value.packSlot,0,63) && integer(value.projectSlot,1,64);
}
function checksumOk(value){
  return plain(value) && Object.keys(value).length===2 && typeof value.value==="string" &&
    (value.algorithm==="sha256"?/^[0-9a-f]{64}$/.test(value.value):
      value.algorithm==="crc32" && /^[0-9a-f]{8}$/.test(value.value));
}
function nameMatchesArchive(file,binding){
  const prefix=String(file.locator.slot).padStart(2,"0");
  const project=String(binding.projectSlot).padStart(2,"0");
  const generation=String(file.generation).padStart(4,"0");
  const label=file.kind==="cbpt"?"Parts":"Knobs";
  return file.locator.name.toLowerCase()===`${prefix}_CB ${label} ${project}-${generation}.wav`.toLowerCase();
}
function validateFile(file,manifest){
  const sidecar=plain(file)&&["cbpt","cbks"].includes(file.kind);
  keys(file,["id","kind","locator","size","checksum",...(sidecar?["generation"]:[])],"file fields");
  if(!token(file.id)||!routes[manifest.route].includes(file.kind)||!integer(file.size,1,Number.MAX_SAFE_INTEGER)||
    !checksumOk(file.checksum))fail("file ID, kind, size or checksum");
  const loc=file.locator;
  keys(loc,["space","slot","name"],"file locator");
  if(!fileNameOk(loc.name))fail("file locator name");
  if(file.kind==="ncs"){
    if(loc.space!=="project"||loc.slot!==manifest.binding.projectSlot||!/\.ncs$/i.test(loc.name))fail("native project locator");
  }else if(file.kind==="engine"){
    if(loc.space!=="pack"||loc.slot!==null||!/\.dse$/i.test(loc.name))fail("pack engine locator");
  }else if(["cbpt","cbks","cbSQ"].includes(file.kind)||
           (["sample","take"].includes(file.kind)&&["dock","bridge"].includes(manifest.route))){
    if(loc.space!=="pcm"||!integer(loc.slot,0,127)||
       !loc.name.startsWith(String(loc.slot).padStart(2,"0")+"_")||!/\.wav$/i.test(loc.name))fail("PCM locator");
    if(sidecar&&(!integer(file.generation,1,9999)||!nameMatchesArchive(file,manifest.binding)))fail("sidecar generation/name mismatch");
  }else{
    if(loc.space!==manifest.route||loc.slot!==null)fail("local store locator");
  }
}
export function validateSongManifest(value){
  keys(value,["version","songId","revision","name","route","binding","files","features"],"manifest fields");
  if(value.version!==SONG_MANIFEST_VERSION)fail("unsupported version");
  if(!uuid(value.songId)||!integer(value.revision,1,Number.MAX_SAFE_INTEGER)||!nameOk(value.name))fail("song identity, revision or name");
  if(typeof value.route!=="string"||!own(routes,value.route)||!bindingOk(value.binding))fail("route or binding");
  if(!Array.isArray(value.files)||value.files.length>256)fail("file list");
  const ids=new Map(),locations=new Set();
  for(const file of value.files){
    validateFile(file,value);
    const l=file.locator,loc=l.space+":"+(l.slot===null?l.name:l.slot);
    if(ids.has(file.id)||locations.has(loc))fail("duplicate file ID or location");
    ids.set(file.id,file);locations.add(loc);
  }
  keys(value.features,SONG_FEATURES,"feature tree");
  const used=new Set();
  for(const key of SONG_FEATURES){
    const f=value.features[key];
    keys(f,["state","files"],"feature "+key);
    if(!featureStates.includes(f.state)||!Array.isArray(f.files)||new Set(f.files).size!==f.files.length||
       f.files.some(id=>!ids.has(id))||(f.state==="present"?f.files.length===0:
         ["absent","unsupported"].includes(f.state)&&f.files.length))fail("feature "+key+" dependencies");
    for(const id of f.files)used.add(id);
    if(key==="project"){
      if(f.state==="absent"||f.state==="unsupported"||
         (f.state==="present"&&(f.files.length!==1||ids.get(f.files[0]).kind!==projectKind[value.route])))
        fail("project owner");
    }
    if(key!=="project"&&f.files.some(id=>!featureOwners[key].includes(ids.get(id).kind)))
      fail("feature "+key+" owner");
    if(key==="samples"&&f.state==="present"&&!f.files.some(id=>["sample","take","cbSQ","simulator","desktop"].includes(ids.get(id).kind)))
      fail("sample audio dependency");
    if(key==="takes"&&f.state==="present"&&
       (!f.files.some(id=>["take","cbSQ","simulator","desktop"].includes(ids.get(id).kind))||
        (value.route==="dock"&&!f.files.some(id=>ids.get(id).kind==="cbpt"))))
      fail("take audio and reference dependency");
  }
  if(used.size!==ids.size)fail("unlinked file dependency");
  return structuredClone(value);
}
function fileObservation(file,observed){
  const candidates=Array.isArray(observed)?observed.filter(f=>plain(f)&&f.id===file.id):[];
  if(!candidates.length)return "missing";
  if(candidates.length!==1)return "ambiguous";
  const obs=candidates[0];
  if(!observationStates.includes(obs.state))return "unverified";
  if(obs.state!=="verified")return obs.state;
  const {state,...identity}=obs;
  return same(file,identity)?"verified":"changed";
}
// A committed publication requires a matching independently read manifest, not
// merely a write ACK. Evidence is an adapter result, not a persisted claim.
export function verifySongRevision(record){
  const manifest=validateSongManifest(record.manifest);
  if(record.stage!=="committed")return {state:"unpublished",files:[],features:{}};
  try{
    if(!same(manifest,validateSongManifest(record.readback)))return {state:"unpublished",files:[],features:{}};
  }catch{return {state:"unpublished",files:[],features:{}};}
  if(!bindingOk(record.evidence?.binding)||!same(manifest.binding,record.evidence.binding))
    return {state:"wrong-binding",files:[],features:{}};
  const files=manifest.files.map(file=>({id:file.id,state:fileObservation(file,record.evidence?.files)}));
  const states=new Map(files.map(f=>[f.id,f.state]));
  const features=Object.fromEntries(SONG_FEATURES.map(key=>{
    const f=manifest.features[key];
    const observed=plain(record.evidence?.features)&&own(record.evidence.features,key)?record.evidence.features[key]:null;
    // The manifest's 'absent' is not proof that the feature was absent in the
    // independently observed project. Require explicit coverage for both cases.
    if(f.state==="present")return [key,observed==="present"&&f.files.every(id=>states.get(id)==="verified")?"verified":"incomplete"];
    if(f.state==="absent")return [key,observed==="absent"?"absent":"unverified"];
    return [key,f.state];
  }));
  const complete=files.every(f=>f.state==="verified")&&Object.values(features).every(s=>["verified","absent"].includes(s));
  return {state:complete?"verified":"incomplete",files,features};
}
// No global mutable index: rebuild from the records seen on THIS library.
// Retain failure details; a partial later save never becomes the selected revision.
export function rebuildSongIndex(records,{libraryId}={}){
  if(!Array.isArray(records)||!token(libraryId))throw Error("Expected records and observed library ID");
  const groups=new Map(),legacy=[],rejected=[];
  for(const record of records){
    if(record?.stage==="legacy"){
      if(nameOk(record.name)&&bindingOk(record.binding)&&record.binding.libraryId===libraryId)
        legacy.push({name:record.name,binding:structuredClone(record.binding),state:"unverified"});
      continue;
    }
    try{
      const manifest=validateSongManifest(record?.manifest);
      if(manifest.binding.libraryId!==libraryId){rejected.push({id:manifest.songId,revision:manifest.revision,state:"wrong-library"});continue;}
      const proof=verifySongRevision(record);
      if(proof.state==="unpublished"){rejected.push({id:manifest.songId,revision:manifest.revision,state:"unpublished"});continue;}
      const entry={id:manifest.songId,revision:manifest.revision,name:manifest.name,binding:manifest.binding,manifest,...proof};
      if(!groups.has(entry.id))groups.set(entry.id,[]);
      groups.get(entry.id).push(entry);
    }catch{rejected.push({state:"invalid-manifest"});}
  }
  const songs=[];
  for(const [id,entries] of groups){
    const revisions=[];
    let ambiguous=false;
    for(const revision of [...new Set(entries.map(e=>e.revision))].sort((a,b)=>b-a)){
      const copies=entries.filter(e=>e.revision===revision);
      // Identical duplicate observations are harmless; differing records or
      // evidence for the same revision are ambiguous, never silently selected.
      const unique=new Set(copies.map(signature));
      if(unique.size!==1){
        ambiguous=true;revisions.push({id,revision,state:"ambiguous-revision"});continue;
      }
      revisions.push(copies[0]);
    }
    const latest=ambiguous?null:revisions.find(r=>r.state==="verified")??null;
    songs.push({id,latest,revisions,state:ambiguous?"ambiguous-revision":latest?"verified":"incomplete"});
  }
  // Different logical IDs cannot independently claim the same live native slot.
  // Ambiguity is reported even if both contents happened to match the bytes.
  const active=songs.filter(song=>song.latest);
  const conflicts=new Set();
  for(const a of active)for(const b of active){
    if(a.id===b.id)continue;
    const x=a.latest.binding,y=b.latest.binding;
    if((x.packSlot===y.packSlot&&x.packId!==y.packId) ||
      (x.packId===y.packId&&x.packSlot!==y.packSlot) ||
      (x.packSlot===y.packSlot&&x.projectSlot===y.projectSlot))conflicts.add(a.id);
  }
  for(const s of songs)if(conflicts.has(s.id)){s.latest=null;s.state="ambiguous-binding";}
  const bySignature=(a,b)=>signature(a)<signature(b)?-1:signature(a)>signature(b)?1:0;
  songs.sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0);
  legacy.sort(bySignature);rejected.sort(bySignature);
  return {libraryId,songs,legacy,rejected};
}
