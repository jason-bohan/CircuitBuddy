// SM5 durable metadata byte contract. Storage adapters own observed locations,
// independent readback, exclusive writes, the transaction lease and file proof.
// No filesystem/card/MIDI calls or physical container/slot allocation here.
import {validateSongManifest} from "./song-manifest.js";

const MAX_MANIFEST=1024*1024,MAX_MARKER=2048;
const canonical=value=>Array.isArray(value)?value.map(canonical):
  value!==null&&typeof value==="object"?Object.fromEntries(Object.keys(value).sort().map(key=>[key,canonical(value[key])])):value;
const jsonBytes=value=>new TextEncoder().encode(JSON.stringify(canonical(value)));
const validBytes=(bytes,max)=>bytes instanceof Uint8Array&&bytes.length>0&&bytes.length<=max;
const exact=(a,b)=>a.length===b.length&&a.every((byte,i)=>byte===b[i]);
const overlaps=(a,b)=>a.buffer===b.buffer&&a.byteOffset<b.byteOffset+b.byteLength&&
  b.byteOffset<a.byteOffset+a.byteLength;
const current=lease=>{try{return typeof lease==="function"&&lease()===true;}catch{return false;}};
const counter=(value,min)=>Number.isSafeInteger(value)&&value>=min;
const sameBinding=(a,b)=>a?.libraryId===b.libraryId&&a?.packId===b.packId&&
  a?.packSlot===b.packSlot&&a?.projectSlot===b.projectSlot;

export function encodeSongManifest(manifest){
  const bytes=jsonBytes(validateSongManifest(manifest));
  if(bytes.length>MAX_MANIFEST)throw Error("Song manifest exceeds byte limit");
  return bytes;
}
export function decodeSongManifest(bytes){
  if(!validBytes(bytes,MAX_MANIFEST))throw Error("Missing or oversized song manifest");
  const manifest=validateSongManifest(JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes)));
  // Re-encoding also refuses duplicate keys, ambiguous spelling, BOM, whitespace
  // or trailing bytes that JSON.parse might otherwise normalize or discard.
  if(!exact(bytes,encodeSongManifest(manifest)))throw Error("Noncanonical song manifest bytes");
  return manifest;
}
async function markerFor(manifest,bytes){
  const hash=await globalThis.crypto.subtle.digest("SHA-256",bytes);
  const digest=Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,"0")).join("");
  return jsonBytes({format:"cb-song-commit",version:1,songId:manifest.songId,revision:manifest.revision,
    route:manifest.route,binding:manifest.binding,manifestLength:bytes.length,manifestSha256:digest});
}
// This is a byte encoder for an actual outstanding publish permit supplied by
// createSongSaveTransaction after verify-payload. It cannot confer a permit;
// the caller must enforce the same live request/epoch/sequence and not write
// a marker merely because a valid manifest or source file happens to exist.
export async function createSongCommitMarker(permit,stagedReadback,stillCurrent){
  if(permit?.step!=="publish"||!counter(permit.requestId,1)||!counter(permit.linkEpoch,1)||
    !counter(permit.sequence,0)||!Array.isArray(permit.files)||permit.files.length||
    !Array.isArray(permit.writes)||permit.writes.length||permit.prior!==null||!current(stillCurrent))return null;
  try{
    const expected=encodeSongManifest(permit.candidate);
    if(!validBytes(stagedReadback,MAX_MANIFEST))return null;
    const bytes=Uint8Array.from(stagedReadback),manifest=decodeSongManifest(bytes);
    if(!exact(bytes,expected)||!current(stillCurrent))return null;
    const marker=await markerFor(manifest,bytes);
    return current(stillCurrent)&&validBytes(marker,MAX_MARKER)?marker:null;
  }catch{return null;}
}

// Cold read: the candidate bytes and exactly one independent manifest reread
// belong to the same listed immutable revision. Zero marker reads means the
// adapter actually observed no marker. Uncertain inventory/read failure is
// not absence: supply null, not an empty list. Never invent either readback.
// Both objects must be derived from the actual observed storage inventory,
// using a current lease; matching bytes do not establish applied identity.
export async function observeSongPublication(source){
  let manifest=null,readback=null;
  const result=(stage,reason)=>({stage,reason,manifest,readback});
  if(!current(source?.stillCurrent))return result("unpublished","lease-retired");
  const {manifestBytes,manifestReadbacks,markerReadbacks,observedBinding,stillCurrent}=source;
  if(!validBytes(manifestBytes,MAX_MANIFEST)||!Array.isArray(manifestReadbacks)||
    manifestReadbacks.length!==1||!validBytes(manifestReadbacks[0],MAX_MANIFEST)||
    overlaps(manifestBytes,manifestReadbacks[0]))return result("unpublished","manifest-readback-unverified");
  try{
    const first=Uint8Array.from(manifestBytes),second=Uint8Array.from(manifestReadbacks[0]);
    manifest=decodeSongManifest(first);readback=decodeSongManifest(second);
    if(!exact(first,second))return result("unpublished","manifest-readback-mismatch");
    if(!sameBinding(observedBinding,manifest.binding))return result("unpublished","wrong-or-unknown-binding");
    if(!current(stillCurrent))return result("unpublished","lease-retired");
    if(!Array.isArray(markerReadbacks))return result("unpublished","marker-inventory-unverified");
    if(!markerReadbacks.length)return result("staged","marker-absent");
    if(markerReadbacks.length!==1||!validBytes(markerReadbacks[0],MAX_MARKER))
      return result("unpublished","marker-readback-ambiguous-or-invalid");
    const actual=Uint8Array.from(markerReadbacks[0]);
    const expected=await markerFor(readback,second);
    if(!current(stillCurrent))return result("unpublished","lease-retired");
    if(!exact(actual,expected))return result("unpublished","marker-mismatch");
    return result("committed",null);
  }catch{return result("unpublished","invalid-publication-bytes");}
}
