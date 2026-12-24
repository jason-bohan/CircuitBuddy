// Inspect a local copy of a Buddy archive. No project, device or card is changed.
import {closeSync, constants, fstatSync, openSync, readSync} from "node:fs";
import {isDeepStrictEqual as same} from "node:util";
import {decodePhraseWave} from "../web/jacquard-live.js";
import {ENGINES} from "../web/mixer-feed.js";
import {isStandalonePartsWave, decodeStandaloneParts} from "../web/standalone-parts.js";

const MAX_ARCHIVE=16*1024*1024;
const usage="Usage: node tools/inspect_buddy_archive.mjs <copied-archive.wav>\n"+
  "       node tools/inspect_buddy_archive.mjs compare <first-copy.wav> <second-copy.wav>";
const limits="Not checked: native Rhythm project, referenced samples or audio playback.";

function readLocalFile(path){
  // O_NONBLOCK prevents waiting for a FIFO. Reject all non-regular inputs.
  const fd=openSync(path,constants.O_RDONLY|constants.O_NONBLOCK);
  try{
    const stat=fstatSync(fd),{size}=stat;
    if(!stat.isFile())throw Error("Use a regular local file copied off the card.");
    if(size>MAX_ARCHIVE)throw Error("This offline inspector accepts archives up to 16 MiB.");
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
  for(let i=0;i<6;i++)if(!same(first.refs?.[i],second.refs?.[i]))edits.push("Track "+(i+3)+": take reference changed.");
  return {status:edits.length?3:0,report:[edits.length?"Different decoded contents.":"Same decoded contents.",
    `Generation: ${first.generation} → ${second.generation} (not project content).`,...edits,limits].join("\n")};
}

function readSide(path,side){
  try{return decode(readLocalFile(path));}
  catch(error){throw Error(side+" archive: "+errorMessage(error));}
}
function errorMessage(error){
  return error instanceof SyntaxError?"Malformed archive JSON.":error.message;
}

const args=process.argv.slice(2);
const comparative=args[0]==="compare";
const validPath=path=>!path.startsWith("-");
if(args.length===1&&args[0]==="--help")console.log(usage);
else if(!(comparative?args.length===3&&args.slice(1).every(validPath):args.length===1&&validPath(args[0]))){
  console.error(usage);
  process.exitCode=2;
}else try{
  if(comparative){
    const first=readSide(args[1],"First"),second=readSide(args[2],"Second");
    if(first.format!==second.format)throw Error("Cannot compare standalone cbpt and bridge cbSQ as equivalent projects; inspect each separately.");
    const {status,report}=first.format==="cbpt"?compareStandalone(first.saved,second.saved):compare(first.saved,second.saved);
    console.log(report);
    process.exitCode=status;
  }else console.log(inspect(readLocalFile(args[0])));
}catch(error){
  console.error("Cannot inspect Buddy archive: "+errorMessage(error).replace(/[\x00-\x1f\x7f]/g," "));
  process.exitCode=1;
}
