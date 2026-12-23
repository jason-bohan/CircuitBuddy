import {CB_SYSEX_HEADER, cbSysex, encodeAsciiLabel} from "./sysex.js";
// Display-only FM-1 Packs protocol v1. No messages until the FM-1 requests a
// page. Operation 0 reads settings and the cached directory; operation 1 can
// also open the directory, but only during the same observed Stop interval.
// Reply op 2: echo tag, page, flags, active (127 unknown), count, 5×7-bit
// occupancy, then up to four [slot, length, printable name bytes] records.
const header=[...CB_SYSEX_HEADER,113];
const settingsHeader=[240,0,32,41,1,99,9];
const settingsQuery=[240,0,32,41,1,99,73,247];
const validSlot=n=>Number.isInteger(n)&&n>=0&&n<32;
const online=pair=>pair?.input?.state==="connected"&&pair?.output?.state==="connected";

export async function readRhythmPackActive(pair,valid=()=>true){
  if(!online(pair)||!valid())return null;
  const {input,output}=pair;
  await input.open();
  if(!online(pair)||!valid())return null;
  return new Promise(resolve=>{
    const finish=value=>{clearTimeout(timer);input.removeEventListener("midimessage",receive);resolve(value);};
    function receive({data}){
      if(!online(pair)||!valid()){finish(null);return;}
      if(data.length>=27 && data.at(-1)===247 && validSlot(data[25]) &&
         settingsHeader.every((byte,i)=>data[i]===byte))finish(data[25]);
    }
    const timer=setTimeout(()=>finish(null),1100);
    input.addEventListener("midimessage",receive);
    try{output.send(settingsQuery);}catch{finish(null);}
  });
}

function catalogue(value){
  if(!Array.isArray(value)||value.length>32)throw Error("Invalid pack directory");
  const names=new Map();
  for(const {id,name} of value){
    if(!validSlot(id)||names.has(id)||typeof name!=="string"||!name.trim())throw Error("Invalid pack row");
    names.set(id,encodeAsciiLabel(name,40));
  }
  return [...names.entries()].sort(([a],[b])=>a-b);
}

export function rhythmPacksBridge({readCatalogue,readActive=readRhythmPackActive,send,canScan=()=>true}){
  let link=null,stop=null,saved=null,pending=null;
  function attach(input,output){
    if(online({input,output})&&link?.input===input&&link?.output===output)return;
    link=online({input,output})?{input,output}:null;
    stop=saved=pending=null;
  }
  function observe(input,d){
    if(!online(link)||input!==link.input||d.length!==1)return;
    if(d[0]===252)stop={}; // a Stop on this actual port, not elapsed inactivity
    else if(d[0]===250||d[0]===251)stop=null;
  }
  async function reply(d,context,ticket){
    const current=()=>ticket===pending&&context===link&&online(context);
    let flags=0,active=null;
    try{
      if(d[5]===1){
        const interval=stop,allowed=()=>current()&&interval!==null&&stop===interval&&canScan();
        if(!allowed())flags|=2;
        else try{
          const rows=catalogue(await readCatalogue(context,allowed));
          if(allowed())saved=rows;else flags|=4;
        }catch{flags|=4;}
      }
      if(!current())return;
      try{active=await readActive(context,current);}catch{/* unknown */}
      if(!current())return;
      const rows=saved??[],occupancy=[0,0,0,0,0],page=d[11];
      for(const [id] of rows)occupancy[Math.floor(id/7)]|=1<<(id%7);
      if(saved!==null)flags|=1;
      const payload=rows.slice(page*4,page*4+4).flatMap(([id,name])=>[id,name.length,...name]);
      send(cbSysex(113,2,1,...d.slice(7,11),page,flags,validSlot(active)?active:127,rows.length,...occupancy,...payload));
    }finally{if(ticket===pending)pending=null;}
  }
  function packet(d){
    if(!header.every((byte,i)=>d[i]===byte))return false;
    if(d.length!==13||d[12]!==247||d[6]!==1||(d[5]!==0&&d[5]!==1)||
       !Array.from(d.slice(7,11)).every(n=>Number.isInteger(n)&&n>=0&&n<=127)||
       !Number.isInteger(d[11])||d[11]<0||d[11]>=8||pending||!online(link))return true;
    const ticket=pending={};
    reply(Array.from(d),link,ticket).catch(()=>{/* stale or failed FM-1 send */});
    return true;
  }
  return {attach,observe,packet};
}
