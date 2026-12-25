// Read the FM-1's bounded CBN1/CBN2 title record, matching song-title-record.h.
// This verifies only the saved title/native-file binding, not the whole song.
export const SONG_TITLE_BYTES=4932;
export const NATIVE_PROJECT_BYTES=169092;
const tag=(bytes,at,text)=>Array.from(text).every((c,i)=>bytes[at+i]===c.charCodeAt(0));
const view=bytes=>new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
function crc32(bytes){
  let c=0xffffffff;
  for(const b of bytes){
    c^=b;
    for(let i=0;i<8;i++)c=(c>>>1)^(0xedb88320&-(c&1));
  }
  return (~c)>>>0;
}

// A malformed member of a title family still competes with a valid locator,
// as on the FM-1. Do not simply filter to the names that look valid.
export function songTitleLocator(row){
  const m=/^(?:(\d+)_)?CB Title (\d{2})(.*)$/i.exec(row.name);
  if(!m||+m[2]<1||+m[2]>64)return null;
  const prefixOk=m[1]===undefined||(m[1].length<=3&&+m[1]===row.id);
  const generation=Number(/^-([0-9]{4})\.wav$/i.exec(m[3])?.[1]);
  return {project:+m[2]-1,slot:row.id,generation,valid:prefixOk&&generation>=1&&generation<=128};
}

export function decodeSongTitleRecord(bytes,native,pack,project,generation=1){
  if(!(bytes instanceof Uint8Array)||bytes.length!==SONG_TITLE_BYTES||
     !(native instanceof Uint8Array)||native.length!==NATIVE_PROJECT_BYTES||
     !tag(native,0,"RUSE")||view(native).getUint32(4,true)!==native.length||
     view(native).getUint32(8,true)!==1)return null;
  const v=view(bytes),n=bytes[51];
  const fmt=[1,0,1,0,128,187,0,0,0,119,1,0,2,0,16,0];
  if(!tag(bytes,0,"RIFF")||v.getUint32(4,true)!==bytes.length-8||
     !tag(bytes,8,"WAVEfmt ")||v.getUint32(16,true)!==16||
     !fmt.every((b,i)=>bytes[20+i]===b)||!tag(bytes,36,"cbnm")||
     v.getUint32(40,true)!==80||generation<1||generation>128||
     !tag(bytes,44,generation===1?"CBN1":"CBN2")||bytes[48]!==generation||
     bytes[49]!==pack||bytes[50]!==project||n<1||n>64||
     v.getUint32(52,true)!==crc32(native)||
     bytes.subarray(56+n,120).some(Boolean)||
     v.getUint32(120,true)!==crc32(bytes.subarray(44,120))||
     !tag(bytes,124,"data")||v.getUint32(128,true)!==4800||
     bytes.subarray(132).some(Boolean))return null;
  try{
    const name=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bytes.subarray(56,56+n));
    return name&&name.trim()===name&&!/[\x00-\x1f\x7f]/.test(name)?name:null;
  }catch{return null;}
}
