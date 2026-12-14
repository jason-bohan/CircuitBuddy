// Inspect a local copy of a Buddy archive. No project, device or card is changed.
import {closeSync, constants, fstatSync, openSync, readSync} from "node:fs";
import {decodePhraseWave} from "../web/jacquard-live.js";
import {ENGINES} from "../web/mixer-feed.js";

const MAX_ARCHIVE=16*1024*1024;
const usage="Usage: node tools/inspect_buddy_archive.mjs <copied-archive.wav>";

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
  lines.push("Not checked: native Rhythm project, referenced samples or audio playback.");
  return lines.join("\n");
}

const args=process.argv.slice(2);
if(args.length===1&&args[0]==="--help")console.log(usage);
else if(args.length!==1||args[0].startsWith("-")){
  console.error(usage);
  process.exitCode=2;
}else try{
  console.log(inspect(readLocalFile(args[0])));
}catch(error){
  const message=error instanceof SyntaxError?"Malformed archive JSON.":error.message;
  console.error("Cannot inspect Buddy archive: "+message.replace(/[\x00-\x1f\x7f]/g," "));
  process.exitCode=1;
}
