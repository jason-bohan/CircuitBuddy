// Inspect a local copy of a Buddy archive. No project, device or card is changed.
import {closeSync, constants, fstatSync, lstatSync, openSync, readdirSync, readSync} from "node:fs";
import {basename, dirname, join, resolve} from "node:path";
import {isDeepStrictEqual as same} from "node:util";
import {decodePhraseWave} from "../web/jacquard-live.js";
import {ENGINES} from "../web/mixer-feed.js";
import {isStandalonePartsWave, decodeStandaloneParts} from "../web/standalone-parts.js";

const MAX_ARCHIVE=16*1024*1024;
const usage="Usage: node tools/inspect_buddy_archive.mjs <copied-archive.wav>\n"+
  "       node tools/inspect_buddy_archive.mjs compare <first-copy.wav> <second-copy.wav>\n"+
  "       node tools/inspect_buddy_archive.mjs verify-takes <archive-in-copied-PCM-folder.wav>\n"+
  "       node tools/inspect_buddy_archive.mjs verify-pack <copied-pack/PCM>";
const limits="Not checked: native Rhythm project, referenced samples or audio playback.";

function readLocalFile(path,expectedSize=null){
  // O_NONBLOCK prevents waiting for a FIFO. Reject all non-regular inputs.
  const fd=openSync(path,constants.O_RDONLY|constants.O_NONBLOCK);
  try{
    const stat=fstatSync(fd),{size}=stat;
    if(!stat.isFile())throw Error("Use a regular local file copied off the card.");
    if(size>MAX_ARCHIVE)throw Error("This offline inspector accepts archives up to 16 MiB.");
    if(expectedSize!==null && size!==expectedSize)throw Error("File size changed during inspection.");
    const bytes=Buffer.alloc(size);
    let offset=0;
    while(offset<size){
      const n=readSync(fd,bytes,offset,size-offset,offset);
      if(!n)throw Error("File changed during inspection.");
      offset+=n;
    }
    if(fstatSync(fd).size!==size)throw Error("File changed during inspection.");
    return bytes;
  }finally{closeSync(fd);}
}

const count=(n,label)=>n+" "+label+(n===1?"":"s");

function phraseSummary(phrase){
  const notes=Object.keys(phrase.notes).length+
    Object.values(phrase.chords??{}).reduce((total,chord)=>total+chord.length,0);
  return [count(phrase.bars,"bar"),count(notes,"note"),
    count(Object.keys(phrase.automation).length,"automation point")].join(", ");
}
function decode(bytes){
  return isStandalonePartsWave(bytes)?{format:"cbpt",saved:decodeStandaloneParts(bytes)}:
    {format:"cbSQ",saved:decodePhraseWave(bytes)};
}
const arpNames=["Off","Up","Down","Up/down"];
const patchLabels={2:["Scan","Chorus","Tone"],4:["Cutoff","Resonance","Poly","ARP","Env Mod","Decay","Accent","Drive","Wave","Slide"],
  5:["Quality","Voicing","Strum","Tone"],6:["Ratio","Depth","Feedback","Decay"],7:["Stops","Rotor"]};
function describeEntry(entry,bass=false){
  const kind=entry.hosted?8:bass?4:entry.kind;
  const fields=(patchLabels[kind]??[]).map((label,i)=>label==="ARP"?null:label+" "+entry.bytes[i+1]).filter(Boolean);
  if(entry.arp!==null)fields.push("ARP "+arpNames[entry.arp]);
  return (ENGINES[kind]??"Unknown")+(bass?(entry.kind===4?" (selected)":" (parked)"):entry.hosted?" (stored hosted marker)":"")+
    (fields.length?" · "+fields.join(", "):"");
}
function partSummary(part){
  const locks=part.notes.filter(n=>n.scan).length;
  return [count(part.bars,"bar"),count(part.notes.length,"note"),...(locks?[count(locks,"Scan lock")]:[])].join(", ");
}
function inspectStandalone(saved,bytes){
  const lines=[`Standalone CB Parts (cbpt): ${bytes.length} bytes`,`Version: ${saved.version}`,`Generation: ${saved.generation}`];
  if(saved.rack){
    lines.push("Track 2 Bass: "+describeEntry(saved.rack[0],true),"Track 2 WTS: "+describeEntry(saved.rack[1]));
    for(const entry of saved.rack.slice(2))lines.push("Track "+entry.track+": "+describeEntry(entry));
  }else lines.push("Engine assignments: not stored");
  if(saved.version===1)lines.push("Track 2 WTS part: not stored (legacy v1)");
  for(const part of saved.verse)lines.push("Verse Track "+part.track+": "+partSummary(part));
  if(saved.fill)for(const part of saved.fill)lines.push("Fill Track "+part.track+": "+partSummary(part));
  else lines.push("Fill: not stored");
  lines.push(saved.bass?"Track 2 Bass part: "+partSummary(saved.bass):"Track 2 Bass part: not stored");
  if(saved.buddy)lines.push("Buddy Play part: "+partSummary(saved.buddy));
  lines.push(saved.layout?`Kit layout: pads ${saved.layout.pads.join(", ")}, shape ${saved.layout.shape}`:"Kit layout: not stored");
  for(const ref of saved.refs??[])if(ref)
    lines.push(`Track ${ref.track}: saved take reference · slot ${ref.slot}, ${ref.size} bytes, CRC32 ${ref.crc32.toString(16).padStart(8,"0")}`);
  lines.push(limits,"Standalone take references are metadata only; their audio files and CRCs are not checked.");
  return lines.join("\n");
}
function inspect(bytes){
  const {format,saved}=decode(bytes);
  if(format==="cbpt")return inspectStandalone(saved,bytes);
  const lines=[`Archive: ${bytes.length} bytes`,`Phrase version: ${saved.version}`,
    saved.rackOnly===true?"Primary WTS: not stored (rack-only archive)":"Primary WTS: "+phraseSummary(saved)];
  if(saved.engineSlots===undefined)lines.push("Engine assignments: not stored");
  else for(let i=0;i<8;i++){
    const s=saved.engineSlots[i];
    let text=s?ENGINES[s.type]:"No saved assignment";
    if(s?.phrase)text+=" · "+phraseSummary(s.phrase);
    if(s?.clip)text+=" · "+count(Buffer.from(s.clip,"base64").length/2,"embedded PCM frame");
    lines.push(`Track ${i+1}: ${text}`);
  }
  lines.push(limits);
  return lines.join("\n");
}

const primaryFields=["version","bars","notes","chords","automation"];
const slotFields={type:"assignment",patch:"patch",phrase:"phrase",samples:"sample references",
  kit:"kit",clip:"embedded PCM"};
const otherFields=(entry,known)=>Object.fromEntries(
  Object.entries(entry).filter(([field])=>!known.includes(field)));

function compare(first,second){
  if(same(first,second))return {status:0,report:["Same decoded contents.",limits].join("\n")};
  const edits=[];
  if(first.rackOnly!==second.rackOnly)edits.push("Archive mode changed.");
  if(primaryFields.some(field=>!same(first[field],second[field])))
    edits.push(first.rackOnly===true&&second.rackOnly===true?
      "Stored primary phrase fields differ (rack-only archives).":"Primary WTS phrase changed.");

  const a=first.engineSlots,b=second.engineSlots;
  if((a===undefined)!==(b===undefined))
    edits.push("Engine assignments: stored only in the "+(a===undefined?"second":"first")+" archive.");
  else if(a!==undefined){
    if(a.length!==b.length)edits.push("Saved engine slot list length changed.");
    for(let i=0;i<Math.max(a.length,b.length);i++){
      const left=a[i],right=b[i];
      if(same(left,right))continue;
      if(left==null&&right==null){edits.push(`Track ${i+1}: saved slot entry changed.`);continue;}
      if(left==null||right==null){
        edits.push(`Track ${i+1}: ${left==null?"assignment added":"assignment removed"}.`);
        continue;
      }
      const fields=Object.entries(slotFields).filter(([key])=>!same(left[key],right[key])).map(([,label])=>label);
      const known=Object.keys(slotFields);
      if(!same(otherFields(left,known),otherFields(right,known)))fields.push("other decoded slot fields");
      edits.push(`Track ${i+1}: ${fields.join(", ")} changed.`);
    }
  }
  const known=[...primaryFields,"rackOnly","engineSlots"];
  if(!same(otherFields(first,known),otherFields(second,known)))edits.push("Other decoded archive fields changed.");
  return {status:3,report:["Different decoded contents.",...edits,limits].join("\n")};
}

function compareStandalone(first,second){
  const edits=[];
  if(first.version!==second.version || first.flags!==second.flags)edits.push("Parts format version or flags changed.");
  if(!same(first.layout,second.layout))edits.push("Kit layout changed.");
  for(let i=0;i<8;i++)if(!same(first.rack?.[i],second.rack?.[i])){
    const track=i<2?2:i+1;
    edits.push("Track "+track+(i===0?" Bass":i===1?" WTS":"")+": rack changed.");
  }
  for(const section of ["verse","fill"])for(let track=2;track<=8;track++){
    if(!same(first[section]?.find(p=>p.track===track),second[section]?.find(p=>p.track===track)))
      edits.push(section[0].toUpperCase()+section.slice(1)+" Track "+track+": part changed.");
  }
  if(!same(first.bass,second.bass))edits.push("Track 2 Bass part changed.");
  if(!same(first.buddy??null,second.buddy??null))edits.push("Buddy Play part changed.");
  for(let i=0;i<6;i++)if(!same(first.refs?.[i],second.refs?.[i]))edits.push("Track "+(i+3)+": take reference changed.");
  return {status:edits.length?3:0,report:[edits.length?"Different decoded contents.":"Same decoded contents.",
    `Generation: ${first.generation} → ${second.generation} (not project content).`,...edits,limits].join("\n")};
}

// CRC of the complete original WAV, including its header, as in the
// firmware's verified SD SAVE. No audio decoding or output.
function savedTakeCrc(bytes){
  let state=-1;
  for(const byte of bytes){
    state^=byte;
    for(let bit=0;bit<8;bit++)state=(state>>>1)^(0xedb88320&-(state&1));
  }
  return (state^-1)>>>0;
}
function savedTakeWrapper(bytes){
  // Exact canonical 44-byte PCM wrapper emitted by rs_file_byte().
  return bytes.length>=46 && !(bytes.length&1) &&
    bytes.toString("latin1",0,4)==="RIFF" && bytes.readUInt32LE(4)===bytes.length-8 &&
    bytes.toString("latin1",8,16)==="WAVEfmt " && bytes.readUInt32LE(16)===16 &&
    bytes.readUInt16LE(20)===1 && bytes.readUInt16LE(22)===1 &&
    bytes.readUInt32LE(24)===48000 && bytes.readUInt32LE(28)===96000 &&
    bytes.readUInt16LE(32)===2 && bytes.readUInt16LE(34)===16 &&
    bytes.toString("latin1",36,40)==="data" && bytes.readUInt32LE(40)===bytes.length-44;
}
const packLimits="Not checked: native Rhythm project, other pack samples, live hardware or audio playback.";
const slotPrefix=name=>{const m=/^(\d+)_/.exec(name);return m===null?null:Number(m[1]);};
const slotMatches=(names,slot)=>names.filter(name=>slotPrefix(name)===slot);
const partsCandidate=name=>/(?:^|_)CB Parts\b/i.test(name);
function partsName(name){
  const m=/^(\d{2,3})_CB Parts (\d{2})-(\d{4})\.wav$/i.exec(name);
  if(!m)return null;
  const [slot,project,generation]=m.slice(1).map(Number);
  return slot<128 && m[1]===String(slot).padStart(2,"0") && project>=1 && project<=64 && generation>0
    ?{slot,project,generation}:null;
}
function copiedPCM(folder){
  if(basename(folder).toUpperCase()!=="PCM" || !lstatSync(folder).isDirectory())
    throw Error("Use the copied pack PCM directory, not a loose archive or a live card.");
  return readdirSync(folder).sort();
}
function readNamedParts(path,names,identity){
  if(!lstatSync(path).isFile())throw Error("Use a regular archive file, not a link.");
  const {format,saved}=decode(readLocalFile(path));
  if(format!=="cbpt")throw Error("Expected standalone CB Parts (cbpt), not a bridge archive.");
  if(!identity)throw Error("INVALID · expected canonical CB Parts filename.");
  if(slotMatches(names,identity.slot).length!==1)throw Error("AMBIGUOUS · duplicate slot prefix.");
  if(names.filter(name=>{
    const other=partsName(name);
    return other && other.project===identity.project && other.generation===identity.generation;
  }).length!==1)throw Error("AMBIGUOUS · duplicate project/generation.");
  if(saved.generation!==identity.generation)throw Error("INVALID · header generation differs from filename.");
  return saved;
}
function takeChecks(folder,names,saved){
  const refs=(saved.refs??[]).filter(Boolean),lines=[];
  let ok=true;
  for(const ref of refs){
    const label=`Track ${ref.track} · slot ${ref.slot}: `;
    // Slot numbers are zero-based native PCM filename prefixes (00–127).
    // Count aliases too: a duplicate slot is ambiguous even if one is correct.
    const matches=slotMatches(names,ref.slot);
    let status;
    if(!matches.length)status="MISSING";
    else if(matches.length!==1)status="AMBIGUOUS · duplicate slot prefix";
    else if(!matches[0].startsWith(String(ref.slot).padStart(2,"0")+"_") ||
            !/\.wav$/i.test(matches[0]))status="INVALID · noncanonical slot filename";
    else try{
      const candidate=join(folder,matches[0]),stat=lstatSync(candidate);
      if(!stat.isFile())status="INVALID · expected a regular WAV file";
      else if(stat.size!==ref.size)status="CHANGED · byte size differs";
      else{
        const wav=readLocalFile(candidate,ref.size);
        if(savedTakeCrc(wav)!==ref.crc32)status="CHANGED · CRC32 differs";
        else if(!savedTakeWrapper(wav))status="INVALID · saved-take WAV wrapper";
        else status="OK · size and CRC32 match";
      }
    }catch{status="INVALID · WAV unreadable";}
    lines.push(label+status);
    if(!status.startsWith("OK"))ok=false;
  }
  if(!refs.length)lines.push("No saved take references in this archive; no WAVs verified.");
  else lines.push(ok?"All referenced takes verified in this copied PCM directory.":"Referenced takes incomplete or changed.");
  return {ok,lines};
}
function verifyTakes(archive){
  const path=resolve(archive),folder=dirname(path),names=copiedPCM(folder);
  const saved=readNamedParts(path,names,partsName(basename(path)));
  const {ok,lines}=takeChecks(folder,names,saved);
  return {status:ok?0:1,report:[`Standalone CB Parts generation ${saved.generation}: copied PCM take checks`,...lines,packLimits].join("\n")};
}
function verifyPack(directory){
  const folder=resolve(directory),names=copiedPCM(folder),candidates=names.filter(partsCandidate);
  const lines=["Copied pack: standalone CB Parts audit"],projects=new Set();
  let ok=candidates.length>0;
  if(!ok)lines.push("No named CB Parts found; no save generations verified.");
  let count=0;
  for(const name of candidates){
    const id=partsName(name);
    if(!id){lines.push(`INVALID · CB Parts filename: ${safeName(name)}`);ok=false;continue;}
    projects.add(id.project);count++;
    lines.push(`Project ${String(id.project).padStart(2,"0")} · generation ${String(id.generation).padStart(4,"0")} · slot ${id.slot}`);
    try{
      const saved=readNamedParts(join(folder,name),names,id);
      const checks=takeChecks(folder,names,saved);
      lines.push("  Archive: decoded, matching generation",...checks.lines.map(line=>"  "+line));
      if(!checks.ok)ok=false;
    }catch(error){lines.push("  Archive: "+safeName(errorMessage(error)));ok=false;}
  }
  lines.push(`${count} present CB Parts generation${count===1?"":"s"} in ${projects.size} project${projects.size===1?"":"s"} (filename inventory).`);
  lines.push(ok?"All present named CB Parts decoded; all recorded take references matched.":"Some present generations or saved take references could not be verified.");
  lines.push("Not established: absent projects or generations, recall order, or whether a copy is complete.");
  lines.push(packLimits);
  return {status:ok?0:1,report:lines.join("\n")};
}

function readSide(path,side){
  try{return decode(readLocalFile(path));}
  catch(error){throw Error(side+" archive: "+errorMessage(error));}
}
function errorMessage(error){
  return error instanceof SyntaxError?"Malformed archive JSON.":error.message;
}

const args=process.argv.slice(2);
const comparative=args[0]==="compare",verify=args[0]==="verify-takes",pack=args[0]==="verify-pack";
const safeName=text=>text.replace(/[\x00-\x1f\x7f]/g," ");
const validPath=path=>!path.startsWith("-");
if(args.length===1&&args[0]==="--help")console.log(usage);
else if(!(comparative?args.length===3&&args.slice(1).every(validPath):(verify||pack)?args.length===2&&validPath(args[1]):args.length===1&&validPath(args[0]))){
  console.error(usage);
  process.exitCode=2;
}else try{
  if(comparative){
    const first=readSide(args[1],"First"),second=readSide(args[2],"Second");
    if(first.format!==second.format)throw Error("Cannot compare standalone cbpt and bridge cbSQ as equivalent projects; inspect each separately.");
    const {status,report}=first.format==="cbpt"?compareStandalone(first.saved,second.saved):compare(first.saved,second.saved);
    console.log(report);
    process.exitCode=status;
  }else if(verify||pack){
    const {status,report}=pack?verifyPack(args[1]):verifyTakes(args[1]);
    console.log(report);
    process.exitCode=status;
  }else console.log(inspect(readLocalFile(args[0])));
}catch(error){
  console.error("Cannot inspect Buddy archive: "+errorMessage(error).replace(/[\x00-\x1f\x7f]/g," "));
  process.exitCode=1;
}
