// SM6 manual selection gate for currently supported Rhythm firmware.
// No MIDI, SD service, transport, load, restore or selection side effects.
import {validateSongManifest,verifySongRevision} from "./song-manifest.js";
const token=value=>typeof value==="string"&&/^[A-Za-z0-9_-]{1,96}$/.test(value);
const counter=value=>Number.isSafeInteger(value)&&value>=0;
const canonical=value=>Array.isArray(value)?value.map(canonical):
  value!==null&&typeof value==="object"?Object.fromEntries(Object.keys(value).sort().map(key=>[key,canonical(value[key])])):value;
function same(a,b){
  try{return JSON.stringify(canonical(a))===JSON.stringify(canonical(b));}
  catch{return false;}
}

function packError(packs,binding){
  if(!Array.isArray(packs))return "pack-identity-unverified";
  const ids=new Set(),slots=new Set();
  let match=false;
  for(const pack of packs){
    if(!token(pack?.packId)||!counter(pack?.packSlot)||pack.packSlot>63)return "pack-identity-unverified";
    // A native Duplicate Pack may copy a proposed identity marker: never
    // equate it with a unique identity just because a desired slot matches.
    if(ids.has(pack.packId)||slots.has(pack.packSlot))return "ambiguous-pack-identity";
    ids.add(pack.packId);slots.add(pack.packSlot);
    if(pack.packId===binding.packId&&pack.packSlot===binding.packSlot)match=true;
  }
  return match?null:"pack-identity-unverified";
}
function contextError(context,binding,linkEpoch,sequence,requireBinding=false){
  if(context?.connected!==true||!counter(context.linkEpoch)||!context.linkEpoch||context.linkEpoch!==linkEpoch)
    return "link-unverified";
  if(!token(context.libraryId)||context.libraryId!==binding.libraryId)return "wrong-or-unknown-library";
  if(!counter(context.sequence)||context.sequence!==sequence)return "observation-sequence-unverified";
  if(context.transport!=="stopped"||context.queued!==false)return "stop-and-confirm-no-queued-project";
  if(!["clean","preserved"].includes(context.edits))return "preserve-unsaved-edits-first";
  const pack=packError(context.packInventory,binding);
  if(pack)return pack;
  if(requireBinding&&!same(context.binding,binding))return "project-binding-unverified";
  return null;
}
function pick(index,selection){
  // Use only the exact verified revision chosen by the ID-based index.
  // No title lookup, fallback to a different revision, or legacy auto-open.
  const rows=Array.isArray(index?.songs)?index.songs.filter(song=>song.id===selection?.songId):[];
  if(rows.length!==1||rows[0].state!=="verified"||rows[0].latest?.state!=="verified")return null;
  try{
    const manifest=validateSongManifest(rows[0].latest.manifest);
    if(!["dock","bridge"].includes(manifest.route)||manifest.songId!==selection.songId||
      manifest.revision!==selection.revision||manifest.binding.libraryId!==index.libraryId)return null;
    return manifest;
  }catch{return null;}
}
const instruct=binding=>[
  "Stop the Rhythm and preserve any unsaved work.",
  `Select card pack index ${binding.packSlot} (pack ID ${binding.packId}) on the Rhythm, then project slot ${binding.projectSlot}.`,
  "Verify the selected project is active, not queued, then explicitly confirm.",
  "Wait for fresh revision and dependency verification; no automatic project selection."
];

export function createSongSelectionGate(){
  let serial=0,manifest=null,linkEpoch=null,sequence=null,confirmationSequence=null;
  let view={state:"idle",reason:null,target:null,instructions:[],requestId:0,automatic:false,authority:"none"};
  const snapshot=()=>structuredClone(view);
  function resetProof(state,reason){
    confirmationSequence=null;
    view={...view,state,reason,authority:"none"};
    return snapshot();
  }
  const retire=reason=>resetProof("retired",reason);
  const waitForOwner=reason=>resetProof("await-owner-selection",reason);
  function begin(index,selection,context){
    if(serial===Number.MAX_SAFE_INTEGER)throw Error("Song selection request counter exhausted");
    ++serial;
    manifest=pick(index,selection);
    linkEpoch=context?.linkEpoch;
    sequence=context?.sequence;
    confirmationSequence=null;
    const target=manifest?{songId:manifest.songId,revision:manifest.revision,name:manifest.name,binding:manifest.binding}:null;
    view={state:"blocked",reason:null,target,instructions:manifest?instruct(manifest.binding):[],
      requestId:serial,automatic:false,authority:"none"};
    if(!manifest){view.reason="exact-verified-revision-unavailable";return snapshot();}
    const error=contextError(context,manifest.binding,linkEpoch,sequence);
    if(error){view.reason=error;return snapshot();}
    return waitForOwner("manual-selection-required");
  }
  function observe(event){
    if(!["await-owner-selection","await-readback","manual-ready"].includes(view.state)||
       event?.requestId!==serial)return snapshot();
    if(event.linkEpoch!==linkEpoch)return retire("link-changed");
    if(!counter(event.sequence)||event.sequence<=sequence)return snapshot(); // stale event
    if(event.sequence!==sequence+1)return retire("observation-gap");
    sequence=event.sequence;
    switch(event.kind){
      case "program-change":
      case "project-queued":
      case "project-applied":
      case "pack-changed":
      case "stop":
        // Even a same-slot request/announcement or Stop can cross a reload.
        // None is authoritative on the supported manual route.
        return waitForOwner("confirm-active-project-again");
      case "link-lost":
      case "library-changed":
      case "transport-start":
      case "transport-unknown":
      case "edits-changed":
      case "cancel":
      case "timeout":
        return retire(event.kind);
      case "browse":
      case "directory":
      case "file-read":
      case "midi-echo":
        return snapshot(); // never substitutes for applied identity
      case "owner-confirmed":{
        const error=contextError(event.context,manifest.binding,linkEpoch,sequence,true);
        if(error && ["link-unverified","wrong-or-unknown-library","pack-identity-unverified",
          "ambiguous-pack-identity","observation-sequence-unverified"].includes(error))return retire(error);
        if(error||event.settled!==true||!same(event.binding,manifest.binding))
          return waitForOwner(error??"confirm-exact-active-not-queued-project");
        confirmationSequence=sequence;
        view={...view,state:"await-readback",reason:"fresh-revision-proof-required",authority:"owner-confirmed"};
        return snapshot();
      }
      case "revision-verified":{
        if(view.state!=="await-readback"||event.confirmationSequence!==confirmationSequence)return snapshot();
        const error=contextError(event.context,manifest.binding,linkEpoch,sequence,true);
        if(error)return retire(error);
        try{
          if(!same(validateSongManifest(event.record?.manifest),manifest)||
             verifySongRevision(event.record).state!=="verified")return retire("revision-changed-or-incomplete");
        }catch{return retire("revision-changed-or-incomplete");}
        view={...view,state:"manual-ready",reason:null,authority:"owner-confirmed-not-device-verified"};
        return snapshot();
      }
      default:return retire("unrecognized-observation");
    }
  }
  function takeHandoff(context){
    if(view.state!=="manual-ready")return null;
    const error=contextError(context,manifest.binding,linkEpoch,sequence,true);
    if(error){retire(error);return null;}
    const result={requestId:serial,linkEpoch,sequence,target:view.target,manifest,
      authority:"owner-confirmed-not-device-verified",automatic:false};
    resetProof("consumed","manual-handoff-consumed");
    // No load/write is performed here. The receiving adapter must preserve
    // this lease and recheck context before applying any permitted action.
    return structuredClone(result);
  }
  return {begin,observe,takeHandoff,snapshot};
}
