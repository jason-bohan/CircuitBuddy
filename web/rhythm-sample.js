// Read one saved sample via Novation's pack/slot SysEx protocol.
// Request layout reference: github.com/ZuluPro/companion/blob/master/companion/rhythm.py
import {nativeReferencedSampleSlots} from "./song-file-evidence.js";
const prefix = [0xf0, 0, 0x20, 0x29, 1, 0x63, 3];
const nibbles = bytes => bytes.reduce((n,v) => v<16 ? n*16+v : NaN,0);
const crcTable=Uint32Array.from({length:256},(_,i)=>{
  let v=i;
  for(let bit=0;bit<8;bit++)v=(v>>>1)^((v&1)?0xedb88320:0);
  return v>>>0;
});
async function rhythmPorts(access, pair) {
  const find = ports => [...ports.values()].find(p => /Circuit Rhythm/i.test(p.name) && p.state === "connected");
  const input=pair?.input??find(access.inputs),output=pair?.output??find(access.outputs);
  if (input?.state!=="connected" || output?.state!=="connected") throw Error("Connect the Circuit Rhythm by USB.");
  await Promise.all([input.open(),output.open()]);
  return {input,send:body=>output.send([...prefix,...body,0xf7])};
}
const withRhythm = operation => navigator.locks.request("circuitbuddy-rhythm-files", operation);
export const rhythmDirectory = (access, pack, options) => withRhythm(()=>readDirectory(access, pack, undefined, options));
export const rhythmProjects = (access, pack, options) => withRhythm(()=>readDirectory(access, pack, 3, options));
async function readDirectory(access, pack, type = pack===undefined ? 2 : 5, {pair,permit=()=>true,strict=false}={}) {
  const guard=()=>{if(!permit())throw Error("Stop the Rhythm before refreshing packs.");};
  guard();
  const packs=pack===undefined;
  const {input,send}=await rhythmPorts(access,pair);
  guard();
  const entries=new Map(); let receive,timer,expected=-1,opened=false,started=false,refused=false;
  const limit=packs?32:type===3?64:128;
  try {
    return await new Promise((resolve,reject)=>{
      const timeout=()=>{clearTimeout(timer);timer=setTimeout(()=>reject(Error("Incomplete Rhythm directory")),3500);};
      receive=({data})=>{
        if(refused)return;
        if(!permit()){reject(Error("Stop the Rhythm before refreshing packs."));return;}
        if(!prefix.every((b,i)=>data[i]===b))return;
        // The stock Begin refusal identifies an unacquired session, not silence.
        // Keep the numeric code; it does not establish why the guest refused.
        if(!opened && data.length===21 && data[7]===5 && data[19]===3 &&
           data[20]===247 && data.slice(8,19).every(byte=>byte===0)){
          refused=true;
          reject(Object.assign(Error("Rhythm refused to open the file browser (code 03)."),
            {code:"RHYTHM_DIRECTORY_BEGIN_REFUSED",reasonCode:3}));
          return;
        }
        if(data[7]===4&&!opened){opened=true;send(packs?[11,type]:[11,type,pack,2]);return;}
        if(!opened||data[8]!==type||(!packs && data[9]!==pack))return;
        if(data[7]===11){
          const count=packs?data[9]:data[10]+128*data[11];
          if(strict&&(expected!==-1||data.at(-1)!==247||data.length!==(packs?11:13)||
              !Number.isInteger(count)||count<0||count>limit)){
            reject(Error("Unverified Rhythm directory count"));return;
          }
          expected=count;
        }
        else if(data[7]===12){
          const id=data[packs?9:10];
          const name=String.fromCharCode(...data.slice(packs?10:11,-1)).replace(/\0+$/,"");
          if(strict&&(expected<0||entries.size>=expected||entries.has(id)||id>=limit||
              !name||data.at(-1)!==247||Array.from(name).some(c=>c.charCodeAt(0)<32||c.charCodeAt(0)>=127))){
            reject(Error("Unverified Rhythm directory entry"));return;
          }
          if(!name||id>=(packs?32:128))return;
          entries.set(id,{id,name});
        }else return;
        timeout();
        if(entries.size===expected)resolve([...entries.values()].sort((a,b)=>a.id-b.id));
      };
      input.addEventListener("midimessage",receive);timeout();guard();send([64]);started=true;
    });
  } finally { clearTimeout(timer);input.removeEventListener("midimessage",receive);if(started&&!refused)send([65]); }
}
const unpack = bytes => {
  const out = [];
  for (let i = 0; i < bytes.length; i += 8) {
    for (let j = 1; j <= 7 && i + j < bytes.length; j++)
      out.push(bytes[i + j] | (((bytes[i] >> (j - 1)) & 1) << 7));
  }
  return Uint8Array.from(out);
};

export const fetchRhythmProject = (access,pack,slot,options) => withRhythm(()=>readSample(access,pack,slot,3,44,options));
export const fetchRhythmSample = (access, pack, slot, {allowShortFile=false,...options}={}) =>
  withRhythm(()=>readSample(access,pack,slot,5,allowShortFile?0:44,options));
async function readSample(access, pack, slot, type=5, minimumSize=44,
    {pair,permit=()=>true,maximumSize=12*1024*1024}={}) {
  if (!Number.isInteger(pack) || pack < 0 || pack > 31 ||
      !Number.isInteger(slot) || slot < 0 || slot > 127) throw Error("Choose a valid pack and slot.");
  const guard=()=>{if(!permit())throw Error("Rhythm file read interrupted. Stop and scan again.");};
  guard();
  const {input,send}=await rhythmPorts(access,pair);
  guard();
  let receive, timer,session=false;
  try {
    return await new Promise((resolve, reject) => {
      const chunks = [];
      let started = false, size = 0, declared = 0, acknowledged = false;
      function watchdog() {
        clearTimeout(timer);
        timer = setTimeout(() => reject(Error("The Rhythm stopped responding. Check the pack and slot, then retry.")), 3500);
      }
      receive = ({data}) => {
        if(!permit()){reject(Error("Rhythm file read interrupted. Stop and scan again."));return;}
        if (!prefix.every((b,i) => data[i] === b) || data.at(-1) !== 0xf7) return;
        const kind = data[7];
        if (kind === 4 && !acknowledged) {
          acknowledged = true;
          send([1,0,0,0,0,0,0,0,0,type,pack,slot,2]);
          return;
        }
        if (!acknowledged || data[16] !== type || data[17] !== pack || data[18] !== slot) return;
        if (kind === 1 && !started) {
          declared=nibbles(data.slice(20,-1));
          if(data.length!==29 || data[19]!==1 || !(declared>=minimumSize && declared<=Math.min(maximumSize,12*1024*1024))){
            reject(Error("Invalid sample size from the Rhythm."));return;
          }
          started = true; watchdog(); return;
        }
        if (!started || (kind !== 2 && kind !== 3)) return;
        // The transfer counter is eight nibbles, starting at one for the first data packet.
        const counter = nibbles(data.slice(8,16));
        if (counter !== chunks.length + 1) { reject(Error("Missing or repeated sample packet. Retry the read.")); return; }
        watchdog();
        if (kind === 2) {
          const chunk = unpack(data.subarray(19, data.length - 1));
          size += chunk.length;
          if (size > declared) { reject(Error("Invalid sample size.")); return; }
          chunks.push(chunk);
          return;
        }
        const wav = new Uint8Array(size);
        let offset = 0;
        for (const chunk of chunks) { wav.set(chunk, offset); offset += chunk.length; }
        let crc=0xffffffff;
        for(const byte of wav)crc=(crc>>>8)^crcTable[(crc^byte)&255];
        if(size!==declared || data.length!==28 || ((~crc)>>>0)!==nibbles(data.slice(19,-1))){
          reject(Error("Incomplete sample or checksum mismatch. Retry the read."));return;
        }
        resolve(wav);
      };
      input.addEventListener("midimessage", receive);
      watchdog();guard();session=true;
      send([0x40]);
    });
  } finally {
    clearTimeout(timer);
    input.removeEventListener("midimessage", receive);
    if(session)send([0x41]);
  }
}

const hexDigits = n => Array.from({length:8},(_,i)=>(n>>>(28-4*i))&15);
function encodeBlock(bytes) {
  const encoded=[];
  for(let i=0;i<bytes.length;i+=7){
    const start=encoded.length;encoded.push(0);
    for(let j=0;j<7 && i+j<bytes.length;j++){
      encoded[start]|=(bytes[i+j]>>7)<<j;
      encoded.push(bytes[i+j]&127);
    }
  }
  return encoded;
}

// A failed write is left in place for inspection. Never erase a slot or retry a write blindly.
export async function saveRhythmTake(access, pack, stem, wav, stillCurrent) {
  const {rate,count}=wavePreview(wav,1);
  if(rate!==48000||count>rate*30)throw Error("Expected a 48 kHz take up to 30 seconds.");
  return saveRhythmFile(access,pack,stem,wav,5,".wav",128,stillCurrent);
}

// The markers use the same 14-bit coordinates as the physical editor.
export async function cropRhythmWave(wav, start, end) {
  if(!Number.isInteger(start)||!Number.isInteger(end)||start<0||end>16383||end<=start)
    throw Error("Invalid crop markers.");
  const {rate,count,pcmOffset}=wavePreview(wav,1);
  const first=Math.floor(count*start/16383),last=Math.ceil(count*end/16383);
  const frames=Math.max(1,Math.round((last-first)*48000/rate));
  if(frames>30*48000)throw Error("Crop exceeds 30 seconds.");
  const result=new Uint8Array(44+frames*2),v=new DataView(result.buffer);
  const tag=(at,s)=>result.set(Array.from(s,c=>c.charCodeAt(0)),at);
  tag(0,"RIFF");v.setUint32(4,result.length-8,true);tag(8,"WAVEfmt ");
  v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
  v.setUint32(24,48000,true);v.setUint32(28,96000,true);v.setUint16(32,2,true);
  v.setUint16(34,16,true);tag(36,"data");v.setUint32(40,frames*2,true);
  if(rate===48000)result.set(wav.subarray(pcmOffset+first*2,pcmOffset+last*2),44);
  else{
    const ctx=new OfflineAudioContext(1,frames,48000),src=ctx.createBufferSource();
    src.buffer=ctx.createBuffer(1,last-first,rate);
    const data=src.buffer.getChannelData(0),input=new DataView(wav.buffer,wav.byteOffset,wav.byteLength);
    for(let i=0;i<data.length;i++)data[i]=input.getInt16(pcmOffset+2*(first+i),true)/32768;
    src.connect(ctx.destination);src.start();
    const pcm=(await ctx.startRendering()).getChannelData(0);
    for(let i=0;i<frames;i++)v.setInt16(44+2*i,Math.max(-32768,Math.min(32767,Math.round(pcm[i]*32768))),true);
  }
  return result;
}

export async function saveRhythmProject(access, pack, stem, image) {
  const size=169092;
  if(!(image instanceof Uint8Array) || image.length!==size ||
     String.fromCharCode(...image.subarray(0,4))!=="RUSE" ||
     new DataView(image.buffer,image.byteOffset,size).getUint32(4,true)!==size)
    throw Error("Expected a native Circuit Rhythm user project.");
  return saveRhythmFile(access,pack,stem,image,3,".ncs",64);
}

const sameDirectory=(a,b)=>a.length===b.length&&a.every((row,i)=>row.id===b[i].id&&row.name===b[i].name);
async function protectedPcmSlots(access,pack,rows,checkDestination){
  const projects=await readDirectory(access,pack,3,{strict:true});
  checkDestination();
  const protectedSlots=new Set(rows.map(row=>row.id));
  for(const {id} of projects){
    const image=await readSample(access,pack,id,3);
    checkDestination();
    for(const ref of nativeReferencedSampleSlots(image))protectedSlots.add(ref);
  }
  const again=await readDirectory(access,pack,3,{strict:true});
  checkDestination();
  if(!sameDirectory(projects,again))throw Error("Project directory changed before save.");
  const pcm=await readDirectory(access,pack,5,{strict:true});
  checkDestination();
  if(!sameDirectory(rows,pcm))throw Error("Sample directory changed before save.");
  return protectedSlots;
}

function saveRhythmFile(access, pack, stem, payload, type, extension, slots, stillCurrent) {
  return withRhythm(async()=>{
    function checkDestination(){
      if(stillCurrent && !stillCurrent())throw Error("Project or pad changed before save.");
    }
    checkDestination();
    if(!Number.isInteger(pack)||pack<1||pack>31)throw Error("Choose an SD pack.");
    if(!/^[A-Za-z0-9][A-Za-z0-9 _-]{0,23}$/.test(stem)||stem!==stem.trim())
      throw Error("Use 1–24 letters, digits, spaces, hyphens or underscores.");
    if(!(await readDirectory(access)).some(row=>row.id===pack))throw Error("SD pack unavailable.");
    const rows=await readDirectory(access,pack,type,{strict:type===5});
    checkDestination();
    const matchesFile=async slot=>{
      const saved=await readSample(access,pack,slot,type);
      return saved.length===payload.length && saved.every((v,i)=>v===payload[i]);
    };
    const existing=rows.find(row=>row.name.replace(/^\d+_/,"").toLowerCase()===(stem+extension).toLowerCase());
    if(existing){
      const matches=await matchesFile(existing.id);
      checkDestination();
      if(matches)return existing;
      throw Error("That name is already in this pack. Choose another name.");
    }
    const occupied=type===5?await protectedPcmSlots(access,pack,rows,checkDestination):new Set(rows.map(row=>row.id));
    let slot=0;while(occupied.has(slot))slot++;
    if(slot>=slots)throw Error(type===5?"No safe slot: all slots are occupied or referenced by saved projects.":"All "+slots+" slots are in use.");
    const filename=String(slot).padStart(2,"0")+"_"+stem+extension, file=[type,pack,slot];
    const {input,send}=await rhythmPorts(access);
    function acknowledged(payload, address){
      return new Promise((resolve,reject)=>{
        const finish=error=>{clearTimeout(timer);input.removeEventListener("midimessage",receive);error?reject(error):resolve();};
        function receive({data}){
          if(!prefix.every((v,i)=>data[i]===v)||data.at(-1)!==247)return;
          if(data[7]===5){finish(Error("Rhythm rejected the transfer at "+payload[0]+" (code "+data[19]+")."));return;}
          if(data[7]!==4 || (address && ![...address,...file].every((v,i)=>data[8+i]===v)))return;
          finish();
        }
        const timer=setTimeout(()=>finish(Error("Rhythm did not acknowledge command "+payload[0]+".")),4500);
        input.addEventListener("midimessage",receive);
        try{send(payload);}catch(e){finish(e);}
      });
    }
    checkDestination();
    try{
      await acknowledged([64]);
      const start=hexDigits(0);
      // This header starts writing the slot. Once sent, finish and verify the file.
      checkDestination();
      await acknowledged([1,...start,...file,1,...hexDigits(payload.length)],start);
      let block=1,crc=0xffffffff;
      for(let i=0;i<payload.length;i+=8192){
        const bytes=payload.subarray(i,i+8192),address=hexDigits(block++);
        for(const value of bytes)crc=(crc>>>8)^crcTable[(crc^value)&255];
        await acknowledged([2,...address,...file,...encodeBlock(bytes)],address);
      }
      const end=hexDigits(block);
      await acknowledged([3,...end,...file,...hexDigits(~crc)],end);
      await acknowledged([7,...file,...Array.from(filename,c=>c.charCodeAt(0))]);
    }finally{send([65]);}
    const result=(await readDirectory(access,pack,type)).find(row=>row.id===slot && row.name===filename);
    if(!result||!await matchesFile(slot))throw Error("Save could not be verified. Check slot "+(slot+1)+" before retrying.");
    return result;
  });
}

export function wavePreview(wav, width = 200, from = 0, to = 16383) {
  const v = new DataView(wav.buffer, wav.byteOffset, wav.byteLength);
  const tag = i => String.fromCharCode(...wav.subarray(i, i + 4));
  // Some Rhythm-recorded WAVs leave RIFF size zero. Their data chunk and transfer CRC are populated.
  if (wav.length < 44 || tag(0) !== "RIFF" || tag(8) !== "WAVE" ||
      (v.getUint32(4,true)!==0 && v.getUint32(4,true) + 8 !== wav.length))
    throw Error("Incomplete WAV file.");
  let rate, pcm, count;
  for (let i = 12; i + 8 <= wav.length;) {
    const len = v.getUint32(i + 4,true), p = i + 8;
    if (p + len > wav.length) throw Error("Incomplete WAV chunk.");
    if (tag(i) === "fmt ") {
      if (len < 16 || v.getUint16(p,true) !== 1 || v.getUint16(p+2,true) !== 1 ||
          v.getUint16(p+14,true) !== 16) throw Error("Expected mono 16-bit Rhythm audio.");
      rate = v.getUint32(p+4,true);
    } else if (tag(i) === "data") { pcm = p; count = len / 2; }
    i = p + len + (len % 2);
  }
  if (!rate || !Number.isInteger(count) || !count) throw Error("No PCM audio in this slot.");
  if (!Number.isInteger(from) || !Number.isInteger(to) || from < 0 || from >= to || to > 16383)
    throw Error("Invalid peak range.");
  const first = Math.floor(count * from / 16383), end = Math.ceil(count * to / 16383);
  const length = end - first, columns = Math.min(width,length), peaks = [];
  for (let x = 0; x < columns; x++) {
    let low = 32767, high = -32768;
    for (let i = first + Math.floor(x*length/columns); i < first + Math.floor((x+1)*length/columns); i++) {
      const s = v.getInt16(pcm+i*2,true); low = Math.min(low,s); high = Math.max(high,s);
    }
    peaks.push([low, high]);
  }
  return {rate, count, peaks, pcmOffset:pcm};
}
