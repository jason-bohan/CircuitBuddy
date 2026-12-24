// SM5 isolated progress gate. It never writes, selects, deletes or restores.
// Adapters supply independent evidence; a permit is only a bounded next step.
import {SONG_FEATURES,validateSongManifest,verifySongRevision} from "./song-manifest.js";
const token=value=>typeof value==="string"&&/^[A-Za-z0-9_-]{1,96}$/.test(value);
const counter=value=>Number.isSafeInteger(value)&&value>=0;
const canonical=value=>Array.isArray(value)?value.map(canonical):
  value!==null&&typeof value==="object"?Object.fromEntries(Object.keys(value).sort().map(key=>[key,canonical(value[key])])):value;
function same(a,b){try{return JSON.stringify(canonical(a))===JSON.stringify(canonical(b));}catch{return false;}}
const native=manifest=>manifest.files.find(file=>file.kind==="ncs");
const audio=manifest=>manifest.files.filter(file=>["sample","take"].includes(file.kind));
const sidecars=manifest=>manifest.files.filter(file=>!["ncs","sample","take"].includes(file.kind));
const fileIdentity=({id,...file})=>file;
const observedFiles=(expected,observed)=>Array.isArray(observed)&&observed.length===expected.length&&
  expected.every(file=>{
    const candidates=observed.filter(x=>x?.id===file.id);
    if(candidates.length!==1||candidates[0].state!=="verified")return false;
    const {state,...identity}=candidates[0];return same(file,identity);
  });
function payloadVerified(manifest,record){
  // This validates the staged payload, never synthesizes a committed marker.
  try{
    return record?.stage==="staged"&&same(validateSongManifest(record.manifest),manifest)&&
      same(validateSongManifest(record.readback),manifest)&&same(record.evidence?.binding,manifest.binding)&&
      observedFiles(manifest.files,record.evidence.files)&&
      SONG_FEATURES.every(key=>record.evidence.features?.[key]===manifest.features[key].state);
  }catch{return false;}
}
function completeTree(manifest){
  return ["dock","bridge"].includes(manifest.route)&&manifest.features.project.state==="present"&&
    manifest.files.some(file=>file.kind==="ncs")&&
    SONG_FEATURES.every(key=>["present","absent"].includes(manifest.features[key].state));
}
export function verifyRetainedSongSnapshot(expected,candidate){
  // Retained storage keys are deliberately distinct from any live PCM/NCS
  // locator. Independent readback proves this COPY, never live application.
  const unverified={state:"unverified",scope:"offline-copy-not-live"};
  try{
    const manifest=validateSongManifest(expected),archive=candidate?.archive;
    if(!completeTree(manifest)||archive?.kind!=="retained-snapshot"||!token(archive.snapshotId)||
       !same(validateSongManifest(archive.manifest),manifest)||!same(archive,candidate.readback)||
       !Array.isArray(archive.entries)||archive.entries.length!==manifest.files.length||
       candidate.observedSnapshotId!==archive.snapshotId||candidate.observedScope!=="retained-snapshot"||
       !Array.isArray(candidate.observed)||candidate.observed.length!==manifest.files.length)return unverified;
    const keys=new Set();
    for(const file of manifest.files){
      const matches=archive.entries.filter(e=>e?.file?.id===file.id);
      if(matches.length!==1||!same(matches[0].file,file)||!token(matches[0].key)||keys.has(matches[0].key))
        return unverified;
      const key=matches[0].key;keys.add(key);
      const obs=candidate.observed.filter(e=>e?.key===key);
      if(obs.length!==1||!same(obs[0],{key,size:file.size,checksum:file.checksum,state:"verified"}))return unverified;
    }
    return {state:"retained-verified",scope:"offline-copy-not-live",snapshotId:archive.snapshotId,
      songId:manifest.songId,revision:manifest.revision};
  }catch{return unverified;}
}
function inventoryPlan(files,inventory,rename){
  if(!Array.isArray(inventory))return null;
  const writes=[];
  for(const file of files){
    const locator=file.locator;
    const matches=inventory.filter(row=>locator.space==="pcm"?row?.slot===locator.slot&&(!row.space||row.space==="pcm"):
      row?.space==="pack"&&row.name===locator.name);
    if(matches.length!==1)return null;
    const found=matches[0];
    if(found.state==="verified"&&found.file&&same(fileIdentity(found.file),fileIdentity(file)))continue;
    // No implicit overwrite even if a destination slot contains another CB
    // generation. Metadata and take slots must be truly free or exact reuse.
    // A pack engine is not a file this transaction may install/replace.
    if(rename||locator.space!=="pcm"||found.state!=="empty")return null;
    writes.push(file.id);
  }
  return writes;
}
function contextOk(ctx,manifest,epoch,sequence,editVersion){
  return ctx?.connected===true&&counter(epoch)&&epoch>0&&ctx.linkEpoch===epoch&&counter(sequence)&&ctx.sequence===sequence&&
    ctx.libraryId===manifest.binding.libraryId&&ctx.bindingVerified===true&&same(ctx.binding,manifest.binding)&&ctx.transport==="stopped"&&
    ctx.queued===false&&ctx.recording===false&&ctx.capture===false&&counter(editVersion)&&ctx.editVersion===editVersion;
}
function sameNative(ctx,prior,copy){
  if(!prior||copy)return ctx.destination==="empty"&&ctx.nativeObservation?.state==="empty";
  return ctx.destination==="current"&&ctx.nativeObservation?.state==="verified"&&
    same(ctx.nativeObservation.file,native(prior));
}
function sameSlot(a,b){return a.libraryId===b.libraryId&&a.packSlot===b.packSlot&&a.projectSlot===b.projectSlot;}
function conflictsWithPrior(prior,manifest){
  if(!prior||prior.binding.libraryId!==manifest.binding.libraryId)return false;
  const a=prior.binding,b=manifest.binding;
  if((a.packId===b.packId)!==(a.packSlot===b.packSlot))return true;
  if(a.packId!==b.packId)return false;
  // Cross-check the retained source record against the claimed free slots.
  // Even a contradictory "empty" listing cannot authorize shared PCM reuse.
  return manifest.files.some(file=>file.locator.space==="pcm"&&prior.files.some(old=>
    old.locator.space==="pcm"&&old.locator.slot===file.locator.slot&&!same(fileIdentity(old),fileIdentity(file))));
}
export function createSongSaveTransaction(){
  let serial=0,manifest=null,prior=null,epoch=null,sequence=null,editVersion=null,intent=null;
  let steps=[],offset=0,outstanding=false;
  let view={requestId:0,state:"idle",step:null,reason:null,complete:false,retained:null};
  const snapshot=()=>structuredClone(view);
  function fail(reason,state="incomplete"){
    outstanding=false;view={...view,state,reason,step:null,complete:false};return snapshot();
  }
  function begin(plan,ctx){
    if(view.state==="pending")return snapshot();
    if(serial===Number.MAX_SAFE_INTEGER)throw Error("Song save counter exhausted");
    ++serial;outstanding=false;
    view={requestId:serial,state:"blocked",step:null,reason:null,complete:false,retained:null};
    try{
      manifest=validateSongManifest(plan?.candidate);
      prior=plan.previous?validateSongManifest(plan.previous.manifest):null;
      intent=plan.intent;
      if(!completeTree(manifest)||!["save","rename","save-as","duplicate"].includes(intent)||
         !counter(plan.highWater)||plan.inventoryComplete!==true||!Array.isArray(plan.knownSongIds))return fail("invalid-plan","blocked");
      if(prior&&(!completeTree(prior)||verifySongRevision(plan.previous).state!=="verified"))
        return fail("prior-live-revision-unverified","blocked");
      const copy=["save-as","duplicate"].includes(intent);
      if(copy&&(!prior||manifest.route!==prior.route||manifest.binding.libraryId!==prior.binding.libraryId||sameSlot(manifest.binding,prior.binding)))
        return fail("copy-destination-unverified","blocked");
      if(!prior||copy){
        if(intent==="rename"||manifest.revision!==1||plan.highWater!==0||
           plan.knownSongIds.includes(manifest.songId)||prior?.songId===manifest.songId)
          return fail("new-identity-or-revision-unverified","blocked");
      }else{
        if(prior.songId!==manifest.songId||!same(prior.binding,manifest.binding)||prior.route!==manifest.route||
           !plan.knownSongIds.includes(manifest.songId)||plan.highWater<prior.revision||manifest.revision<=plan.highWater)
          return fail("revision-or-binding-unverified","blocked");
        if(intent==="rename"&&(!same(prior.files,manifest.files)||!same(prior.features,manifest.features)))
          return fail("rename-must-preserve-exact-bytes","blocked");
      }
      if(conflictsWithPrior(prior,manifest))return fail("prior-slot-or-pack-conflict","blocked");
      epoch=ctx?.linkEpoch;sequence=ctx?.sequence;editVersion=ctx?.editVersion;
      if(!contextOk(ctx,manifest,epoch,sequence,editVersion)||!sameNative(ctx,prior,copy))
        return fail("destination-or-context-unverified","blocked");
      if(!inventoryPlan([...audio(manifest),...sidecars(manifest)],ctx.inventory,intent==="rename"))
        return fail("occupied-or-unverified-destination","blocked");
      // Copy uses an independently verified source and a distinct empty
      // project; no mutation of the source slot or its occupied PCM.
      steps=[...(prior&&!copy?["retain-previous"]:[]),"stage-manifest","audio","sidecars","native","verify-payload","publish"];
      offset=0;
      view={...view,state:"pending",step:steps[0],reason:null};
      return snapshot();
    }catch{return fail("invalid-plan","blocked");}
  }
  function permit(ctx){
    if(view.state!=="pending"||outstanding)return null;
    if(!contextOk(ctx,manifest,epoch,sequence,editVersion)){fail("context-changed");return null;}
    let files=[],writes=[];
    if(view.step==="audio"||view.step==="sidecars"){
      files=view.step==="audio"?audio(manifest):sidecars(manifest);
      writes=inventoryPlan(files,ctx.inventory,intent==="rename");
      if(!writes){fail("occupied-or-unverified-destination");return null;}
    }
    if(view.step==="native"){
      if(!sameNative(ctx,prior,["save-as","duplicate"].includes(intent))){fail("native-destination-changed");return null;}
      files=[native(manifest)];
      if(intent!=="rename")writes=files.map(f=>f.id);
    }
    if(view.step==="retain-previous")files=prior.files;
    outstanding=true;
    return structuredClone({requestId:serial,step:view.step,linkEpoch:epoch,sequence,files,writes,
      candidate:manifest,prior:view.step==="retain-previous"?prior:null});
  }
  function accept(receipt,ctx){
    if(view.state!=="pending"||receipt?.requestId!==serial)return snapshot();
    if(!outstanding||receipt.step!==view.step||receipt.sequence!==sequence+1||
       !contextOk(ctx,manifest,epoch,receipt.sequence,editVersion))return fail("stale-or-changed-step");
    const proof=receipt.proof;outstanding=false;sequence=receipt.sequence;
    let ok=false;
    try{
      switch(view.step){
        case "retain-previous":{
          const retained=verifyRetainedSongSnapshot(prior,proof);
          if(retained.state==="retained-verified"){view={...view,retained};ok=true;}
          break;
        }
        case "stage-manifest":
          ok=proof?.stage==="staged"&&same(validateSongManifest(proof.readback),manifest);break;
        case "audio":
          ok=observedFiles(audio(manifest),proof?.files);break;
        case "sidecars":
          ok=observedFiles(sidecars(manifest),proof?.files);break;
        case "native":
          ok=proof?.native===(intent==="rename"?"unchanged":"saved-and-observed")&&
            observedFiles([native(manifest)],proof.files);break;
        case "verify-payload":
          ok=payloadVerified(manifest,proof);break;
        case "publish":
          ok=same(validateSongManifest(proof?.manifest),manifest)&&verifySongRevision(proof).state==="verified";break;
      }
    }catch{ok=false;}
    if(!ok)return fail(view.step+"-not-verified");
    offset++;
    if(offset===steps.length){view={...view,state:"complete",step:null,complete:true};return snapshot();}
    view={...view,step:steps[offset]};return snapshot();
  }
  function abort(reason="cancelled"){
    return view.state==="pending"?fail(reason):snapshot();
  }
  return {begin,permit,accept,abort,snapshot};
}
