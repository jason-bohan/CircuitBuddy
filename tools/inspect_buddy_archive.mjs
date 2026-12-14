// Inspect a local copy of a Buddy archive. No project, device or card is changed.
import {closeSync, constants, fstatSync, openSync, readSync} from "node:fs";
import {isDeepStrictEqual as same} from "node:util";
import {decodePhraseWave} from "../web/jacquard-live.js";
import {ENGINES} from "../web/mixer-feed.js";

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
function inspect(bytes){
  const saved=decodePhraseWave(bytes);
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

function readSide(path,side){
  try{return decodePhraseWave(readLocalFile(path));}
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
    const {status,report}=compare(readSide(args[1],"First"),readSide(args[2],"Second"));
    console.log(report);
    process.exitCode=status;
  }else console.log(inspect(readLocalFile(args[0])));
}catch(error){
  console.error("Cannot inspect Buddy archive: "+errorMessage(error).replace(/[\x00-\x1f\x7f]/g," "));
  process.exitCode=1;
}
