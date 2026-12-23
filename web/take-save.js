import {CB_SYSEX_HEADER, cbSysex, encode7bit21} from "./sysex.js";
// CircuitBuddy RAM takes are signed mono PCM at 22.05 kHz. The SD pack uses 48 kHz.
export async function takeWave(pcm) {
  const frames=Math.round(pcm.length*48000/22050);
  const ctx=new OfflineAudioContext(1,frames,48000);
  const src=ctx.createBufferSource();src.buffer=ctx.createBuffer(1,pcm.length,22050);
  const samples=src.buffer.getChannelData(0);
  for(let i=0;i<pcm.length;i++)samples[i]=pcm[i]/32768;
  src.connect(ctx.destination);src.start();
  const rendered=(await ctx.startRendering()).getChannelData(0);
  return rhythmPhraseWave([rendered]);
}
export function rhythmPhraseWave(channels){
  const frames=channels[0]?.length;
  if(!frames || frames>48000*30 || channels.length>2 || channels.some(ch=>ch.length!==frames))
    throw Error("Choose a mono or stereo phrase up to 30 seconds.");
  const wav=new Uint8Array(44+2*frames),v=new DataView(wav.buffer);
  const tag=(i,s)=>wav.set(Array.from(s,c=>c.charCodeAt(0)),i);
  tag(0,"RIFF");v.setUint32(4,wav.length-8,true);tag(8,"WAVE");tag(12,"fmt ");
  v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
  v.setUint32(24,48000,true);v.setUint32(28,96000,true);v.setUint16(32,2,true);
  v.setUint16(34,16,true);tag(36,"data");v.setUint32(40,2*frames,true);
  for(let i=0;i<frames;i++){
    const sample=channels.length===2?(channels[0][i]+channels[1][i])*.5:channels[0][i];
    v.setInt16(44+2*i,Math.max(-32768,Math.min(32767,Math.round(sample*32768))),true);
  }
  return wav;
}

export async function filePhraseWave(file){
  const ctx=new OfflineAudioContext(1,1,48000);
  const decoded=await ctx.decodeAudioData(await file.arrayBuffer());
  if(decoded.numberOfChannels>2 || decoded.duration>30)throw Error("Choose a mono or stereo phrase up to 30 seconds.");
  return rhythmPhraseWave(Array.from({length:decoded.numberOfChannels},(_,i)=>decoded.getChannelData(i)));
}
export async function readTake(input,output,rev,count) {
  return takeWave(await readPCM(input,output,rev,count));
}

export async function readPCM(input,output,rev,count,slot) {
  if(!count||count>32768)throw Error("Invalid take length.");
  const pcm=new Int16Array(count);
  for(let start=0;start<count;start+=160){
    const block=start/160,address=[...rev,block&127,block>>7,...(slot===undefined?[]:[slot])],header=[...CB_SYSEX_HEADER,slot===undefined?50:77,...address];
    const length=Math.min(160,count-start);
    await new Promise((resolve,reject)=>{
      let timer,attempt=0;
      const clean=()=>{clearTimeout(timer);input.removeEventListener("midimessage",receive);};
      function receive({data}){
        if(data.length!==header.length+1+3*length || !header.every((v,i)=>data[i]===v)||data.at(-1)!==247)return;
        for(let i=0;i<length;i++){
          const j=header.length+3*i;pcm[start+i]=data[j]|(data[j+1]<<7)|(data[j+2]<<14);
        }
        clean();resolve();
      }
      function send(){
        if(++attempt>3){clean();reject(Error("Take changed or FM-1 disconnected. Press SAVE again."));return;}
        timer=setTimeout(send,650);
        try{output.send(cbSysex(slot===undefined?49:76,...address));}
        catch(e){clean();reject(e);}
      }
      input.addEventListener("midimessage",receive);send();
    });
  }
  return pcm;
}

// Exact 22.05 kHz signed little-endian PCM. A clip is immutable in a project snapshot.
export function encodeClip(pcm){
  let bytes="";
  for(const value of pcm)bytes+=String.fromCharCode(value&255,(value>>8)&255);
  return btoa(bytes);
}
export function decodeClip(encoded){
  if(typeof encoded!=="string" || !encoded.length || encoded.length>87384)throw Error("Invalid track take.");
  const bytes=atob(encoded);
  if(bytes.length%2 || bytes.length>65536 || btoa(bytes)!==encoded)throw Error("Invalid track take.");
  return Int16Array.from({length:bytes.length/2},(_,i)=>bytes.charCodeAt(2*i)|(bytes.charCodeAt(2*i+1)<<8));
}

export async function writeTrackPCM(input,output,slot,id,pcm,current){
  const idBytes=[id&127,id>>7];
  async function packet(seq,body){
    const address=[slot,...idBytes,seq&127,seq>>7];
    for(let attempt=0;attempt<3;attempt++){
      if(!current())return false;
      const status=await new Promise((resolve,reject)=>{
        const finish=value=>{clearTimeout(timer);input.removeEventListener("midimessage",receive);resolve(value);};
        const ack=[...CB_SYSEX_HEADER,79,...address];
        function receive({data}){
          if(data.length===12 && data[11]===247 && ack.every((v,i)=>data[i]===v))finish(data[10]);
        }
        const timer=setTimeout(()=>finish(-1),650);
        input.addEventListener("midimessage",receive);
        try{output.send(cbSysex(78,...address,...body));}
        catch(e){clearTimeout(timer);input.removeEventListener("midimessage",receive);reject(e);}
      });
      if(status===1)return true;
      if(status===2)return false;
      if(status===0)throw Error("FM-1 could not load track "+(slot+1)+". Check its available take RAM.");
    }
    throw Error("FM-1 timed out loading track "+(slot+1)+".");
  }
  if(!await packet(0,encode7bit21(pcm.length)))return;
  for(let i=0;i<pcm.length;i+=160){
    const data=pcm.subarray(i,i+160),body=[data.length&127,data.length>>7];
    for(const value of data)body.push(value&127,(value>>7)&127,(value>>14)&3);
    if(!await packet(i/160+1,body))return;
  }
}
