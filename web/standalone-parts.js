// Read-only CB Parts decoder. This is the standalone FM-1 card format,
// not the browser's cbSQ JSON archive. See firmware/hub-parts-file.h.
// No device, storage, file-service or playback integration belongs here.
const tag=(wav,at,text)=>Array.from(text).every((c,i)=>wav[at+i]===c.charCodeAt(0));
const fail=message=>{throw Error("Invalid standalone CB Parts: "+message);};
const MAX_NOTES=384,MAX_BARS=16,MAX_TAKE_BYTES=44+2*Math.floor(32768*320/147);
const arpKind=kind=>kind===2 || (kind>=5 && kind<=7);

export const isStandalonePartsWave=wav=>wav instanceof Uint8Array && tag(wav,36,"cbpt");

export function decodeStandaloneParts(wav){
  if(!(wav instanceof Uint8Array) || wav.length<52 || !tag(wav,0,"RIFF") ||
     !tag(wav,8,"WAVEfmt ") || !tag(wav,36,"cbpt"))fail("missing RIFF/CB Parts header.");
  const v=new DataView(wav.buffer,wav.byteOffset,wav.byteLength);
  if(v.getUint32(4,true)!==wav.length-8 || v.getUint32(16,true)!==16 ||
     v.getUint16(20,true)!==1 || v.getUint16(22,true)!==1 ||
     v.getUint32(24,true)!==48000 || v.getUint32(28,true)!==96000 ||
     v.getUint16(32,true)!==2 || v.getUint16(34,true)!==16)fail("incomplete or unsupported WAV wrapper.");
  const size=v.getUint32(40,true),end=44+size,padded=end+(size&1);
  if(size<8 || size>65535 || padded+8> wav.length || !tag(wav,padded,"data") ||
     v.getUint32(padded+4,true)!==4800 || padded+8+4800!==wav.length)
    fail("invalid chunk size or missing 50 ms WAV data.");
  if(!tag(wav,44,"CBP1"))fail("unknown parts magic.");
  let at=48;
  const byte=()=>{if(at>=end)fail("truncated payload.");return wav[at++];};
  const u16=()=>{const low=byte();return low+256*byte();};
  const raw=n=>Array.from({length:n},byte);
  const version=byte(),flags=byte(),generation=u16();
  if(version!==1 && version!==2)fail("unsupported parts version.");
  // Bit 6 (#1280): the Buddy Play part, after the Bass record when there is one.
  if(flags&~127 || (version===1 && (flags&(4|16|32|64))) || ((flags&32) && !(flags&8)))fail("unsupported flags.");
  if(generation<1 || generation>9999)fail("invalid generation.");
  const readPart=(track,section)=>{
    const bars=byte(),count=u16();
    if(bars<1 || bars>MAX_BARS || count>MAX_NOTES)fail("invalid part dimensions.");
    if(section==="Fill" && !(flags&1) && count)fail("notes present in an absent Fill.");
    const notes=[];
    for(let i=0;i<count;i++){
      const step=byte(),pitch=byte(),velocity=byte(),gate=byte(),scan=(flags&4)?byte():0;
      // Buddy Play's keyboard reaches two octaves below the synth table's lowest pitch.
      if(step>=bars*16 || pitch<(section==="Buddy Play"?5:29) || pitch>103 || velocity<1 || velocity>127 || scan>128 ||
         ((section==="Bass" || section==="Buddy Play") && scan))fail("invalid note or Scan lock.");
      notes.push({step,pitch,velocity,gate,scan});
    }
    return {track,bars,notes};
  };
  const verse=[],fill=[];
  for(let track=version===1?3:2;track<=8;track++)verse.push(readPart(track,"Verse"));
  for(let track=version===1?3:2;track<=8;track++)fill.push(readPart(track,"Fill"));
  const bass=(flags&16)?readPart(2,"Bass"):null;
  const buddy=(flags&64)?readPart(null,"Buddy Play"):null;
  let layout=null,rack=null,refs=null;
  if(flags&2){
    const pads=raw(8),shape=byte();
    if(pads.some(p=>p>=32) || new Set(pads).size!==8 || shape>=5)fail("invalid kit layout.");
    layout={pads,shape};
  }
  if(flags&8){
    rack=Array.from({length:8},(_,i)=>{
      const bytes=raw(11),kind=bytes[0],track=i<2?2:i+1;
      if(bytes.some(b=>b>127) || (i===0?kind!==0 && kind!==4:i===1?kind!==2:kind>7))
        fail("invalid rack engine.");
      const hosted=i===7 && kind===0 && bytes[9]===8;
      const arp=i===0||kind===4?bytes[4]:arpKind(kind)||hosted?bytes[10]:null;
      // Fail closed for out-of-range patch fields instead of claiming a
      // patch valid when the native loader clamps it or ignores the edit.
      if((arp!==null && arp>3) || ((i===0||kind===4) && bytes[3]>1) ||
         (kind===2 && bytes[2]>3) || (kind===5 && (bytes[1]>=10 || bytes[2]>=4 || bytes[3]>=4)) ||
         (kind===6 && bytes[1]>=8) || (kind===7 && bytes[1]>=4))fail("invalid rack patch or ARP mode.");
      return {track,kind,hosted,arp,bytes};
    });
  }
  if(flags&32){
    refs=Array.from({length:6},(_,i)=>{
      const r=raw(8);
      if(r[0]===0){
        if(r.some(b=>b))fail("nonzero absent take reference.");
        return null;
      }
      const size=r[1]+256*r[2]+65536*r[3];
      if(r[0]>128 || size<46 || size>MAX_TAKE_BYTES || (size&1) || rack[i+2].kind!==3)
        fail("invalid Resample take reference.");
      const crc32=(r[4]|r[5]<<8|r[6]<<16|r[7]<<24)>>>0;
      return {track:i+3,slot:r[0]-1,size,crc32};
    });
  }
  if(at!==end)fail("unexpected trailing parts data.");
  return {format:"cbpt",version,flags,generation,verse,fill:(flags&1)?fill:null,bass,buddy,layout,rack,refs};
}
