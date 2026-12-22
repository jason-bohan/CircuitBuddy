// SPDX-License-Identifier: MPL-2.0
// Bench check for #662: can the Rhythm replace a file in place?
//
// Buddy Play's knob settings are to live in one small file in the loaded pack.
// saveRhythmFile (rhythm-sample.js) only writes into an empty slot, and no
// overwrite or delete command is known. This check writes one tiny test WAV into
// the first slot of a pack that holds no samples, then sends a second
// and a third write to that same, now occupied, slot and records what the Rhythm
// answers and what reads back. A pack that already holds samples is refused.
import {rhythmDirectory, fetchRhythmSample} from "./rhythm-sample.js";

const prefix=[0xf0,0,0x20,0x29,1,0x63,3];
const crcTable=Uint32Array.from({length:256},(_,i)=>{
  let v=i;for(let b=0;b<8;b++)v=(v>>>1)^((v&1)?0xedb88320:0);return v>>>0;
});
const hexDigits=n=>Array.from({length:8},(_,i)=>(n>>>(28-4*i))&15);
export const TEST_STEM="CB Replace Test";

export function encodeBlock(bytes){
  const out=[];
  for(let i=0;i<bytes.length;i+=7){
    const at=out.length;out.push(0);
    for(let j=0;j<7&&i+j<bytes.length;j++){out[at]|=(bytes[i+j]>>7)<<j;out.push(bytes[i+j]&127);}
  }
  return out;
}

// A 48 kHz mono 16-bit WAV with a `cbks` chunk, the shape of the settings file.
export function testWave(frames, mark){
  const tag=new TextEncoder().encode("CBKS"+mark), pad=tag.length%2;
  const size=44+8+tag.length+pad+frames*2, out=new Uint8Array(size), v=new DataView(out.buffer);
  const put=(at,s)=>out.set(Array.from(s,c=>c.charCodeAt(0)),at);
  put(0,"RIFF");v.setUint32(4,size-8,true);put(8,"WAVEfmt ");
  v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
  v.setUint32(24,48000,true);v.setUint32(28,96000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);
  put(36,"cbks");v.setUint32(40,tag.length,true);out.set(tag,44);
  const data=44+tag.length+pad;
  put(data,"data");v.setUint32(data+4,frames*2,true);
  for(let i=0;i<frames;i++)v.setInt16(data+8+2*i,(i*37+mark.charCodeAt(0)*101)%2000-1000,true);
  return out;
}

function ports(access){
  const find=list=>[...list.values()].find(p=>/Circuit Rhythm/i.test(p.name)&&p.state==="connected");
  const input=find(access.inputs),output=find(access.outputs);
  if(!input||!output)throw Error("Connect the Circuit Rhythm by USB.");
  return {input,output,send:body=>output.send([...prefix,...body,0xf7])};
}

// One write session to any slot. Each step resolves to "ack", "refused NN" or "silent";
// a refusal or silence ends the session without retrying.
export async function writeSlot(access, pack, slot, payload, filename, {wait=4500}={}){
  const {input,output,send}=ports(access), file=[5,pack,slot], steps={};
  await Promise.all([input.open?.(),output.open?.()]);
  const step=(name,body,address)=>new Promise(resolve=>{
    const done=r=>{clearTimeout(timer);input.removeEventListener("midimessage",receive);steps[name]=r;resolve(r);};
    function receive({data}){
      if(!prefix.every((b,i)=>data[i]===b)||data.at(-1)!==0xf7)return;
      if(data[7]===5){done("refused "+String(data[19]).padStart(2,"0"));return;}
      if(data[7]!==4||(address&&![...address,...file].every((b,i)=>data[8+i]===b)))return;
      done("ack");
    }
    const timer=setTimeout(()=>done("silent"),wait);
    input.addEventListener("midimessage",receive);send(body);
  });
  try{
    if(await step("begin",[64])!=="ack")return steps;
    const start=hexDigits(0);
    if(await step("header",[1,...start,...file,1,...hexDigits(payload.length)],start)!=="ack")return steps;
    let block=1,crc=0xffffffff;
    for(let i=0;i<payload.length;i+=8192){
      const part=payload.subarray(i,i+8192),address=hexDigits(block);
      for(const b of part)crc=(crc>>>8)^crcTable[(crc^b)&255];
      if(await step("block"+block++,[2,...address,...file,...encodeBlock(part)],address)!=="ack")return steps;
    }
    const end=hexDigits(block);
    if(await step("crc",[3,...end,...file,...hexDigits(~crc>>>0)],end)!=="ack")return steps;
    await step("name",[7,...file,...Array.from(filename,c=>c.charCodeAt(0))]);
    return steps;
  }finally{send([65]);}
}

const same=(a,b)=>a&&b&&a.length===b.length&&a.every((v,i)=>v===b[i]);
async function readBack(access,pack,slot){
  try{return await fetchRhythmSample(access,pack,slot);}catch{return null;}
}

export async function runReplaceCheck(access, pack, {log=()=>{},
    directory=rhythmDirectory, write=writeSlot, read=readBack}={}){
  const result={pack,started:new Date().toISOString()};
  const before=await directory(access,pack);
  result.samples_before=before.length;
  const existing=before.find(r=>r.name.replace(/^\d+_/,"").replace(/\.wav$/i,"")===TEST_STEM);
  // Only an empty pack (or one holding nothing but this check's own file) is used.
  if(before.some(r=>r!==existing))throw Error("This pack already holds samples. Choose an empty pack, such as a default NN_PACK.");
  let slot=existing?.id ?? 0;
  if(!existing){while(before.some(r=>r.id===slot))slot++;}
  if(slot>=128)throw Error("This pack has no empty sample slot.");
  result.slot=slot;
  const name=String(slot).padStart(2,"0")+"_"+TEST_STEM+".wav";
  const first=testWave(4800,"A"), second=testWave(4800,"B"), longer=testWave(9600,"C");
  const classify=(back,cands)=>back?(Object.entries(cands).find(([,w])=>same(back,w))?.[0]??"other"):"unreadable";

  if(existing){
    log(`Slot ${slot+1} already holds ${existing.name} from an earlier run; using it.`);
    result.new_file="reused";
  }else{
    log(`Writing a 0.1 s test WAV to empty slot ${slot+1}…`);
    result.new_file=await write(access,pack,slot,first,name);
    const listed=(await directory(access,pack)).find(r=>r.id===slot);
    result.new_listed_as=listed?.name??null;
    result.new_reads_back=classify(await read(access,pack,slot),{first});
    if(result.new_reads_back!=="first"){log("The first write did not verify; stopping.");return result;}
  }
  const start=existing?await read(access,pack,slot):first;
  log("Writing different bytes, same length, to the same slot…");
  const target=same(start,second)?first:second;
  result.same_length=await write(access,pack,slot,target,name);
  const backSame=await read(access,pack,slot);
  result.after_same_length=same(backSame,target)?"new":same(backSame,start)?"old":backSame?"other":"unreadable";
  log("Writing a longer file to the same slot…");
  result.longer=await write(access,pack,slot,longer,name);
  result.after_longer=classify(await read(access,pack,slot),{first,second,longer});
  const after=await directory(access,pack);
  result.samples_after=after.length;
  result.slot_name_after=after.find(r=>r.id===slot)?.name??null;
  result.others_unchanged=before.filter(r=>r.id!==slot).every(r=>after.some(a=>a.id===r.id&&a.name===r.name));
  result.replace_in_place=result.after_longer==="longer"?"yes":result.after_same_length==="new"?"same length only":"no";
  log("Done.");
  return result;
}
