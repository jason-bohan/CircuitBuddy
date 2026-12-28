// Read-only diagnostic frames over the FM-1's existing BLE MIDI service.
export const MIDI_SERVICE="03b80e5a-ede8-4b33-a751-6ce34ec4c700";
export const MIDI_CHAR="7772e5db-3868-4112-a1a9-f2669d106bf3";
const prefix=[0xf0,0x7d,0x46,0x53,0x36];
export function traceRequest(enabled,t=0){
  const lo=0x80|(t&127);
  return Uint8Array.of(0x80|((t>>7)&63),lo,0xf0,0x7d,0x46,0x53,enabled?3:4,lo,0xf7);
}
const number=(a,i,n)=>{let value=0;for(let j=0;j<n;j++)value+=a[i+j]*128**j;return value;};
export function decodeTrace(a){
  if(a.length<13 || !prefix.every((b,i)=>a[i]===b) || a.at(-1)!==247 ||
      a.slice(5,-1).some(b=>b>127))return null;
  const count=a[11];if(count>4 || a.length!==13+10*count)return null;
  const events=[];
  for(let i=0;i<count;i++){
    const at=12+10*i,ms=number(a,at,5),kind=a[at+5],mask=a[at+6];
    if(ms>0xffffffff || mask>7 || !kind || kind>11)return null;
    events.push({ms,kind,a:a[at+7]+((mask&1)?128:0),b:a[at+8]+((mask&2)?128:0),c:a[at+9]+((mask&4)?128:0)});
  }
  return {session:number(a,5,2),frame:number(a,7,2),dropped:number(a,9,2),events};
}
// FM-1 BLE encoder sends a timestamp before every status octet and none
// before SysEx continuation data. Each notification has a timestamp header.
// Ignore channel messages and realtime; reject incomplete/oversize SysEx.
export class BleTraceDecoder{
  constructor(onFrame){this.onFrame=onFrame;this.reset();}
  reset(){this.sysex=null;}
  receive(packet){
    if(packet.length<2 || (packet[0]&0xc0)!==0x80){this.reset();return;}
    for(let i=1;i<packet.length;i++){
      let byte=packet[i];
      if(byte&0x80){
        if(++i===packet.length){this.reset();return;}
        byte=packet[i];
        if(byte===0xf0)this.sysex=[byte];
        else if(byte===0xf7 && this.sysex){
          this.sysex.push(byte);const frame=decodeTrace(this.sysex);this.reset();
          if(frame)this.onFrame(frame);
        }else if(byte<0xf8 && byte&0x80)this.reset();
        else if(byte<128 && this.sysex)this.reset(); // unexpected running-status data inside SysEx
      }else if(this.sysex){
        if(this.sysex.length>=57){this.reset();continue;}
        this.sysex.push(byte);
      }
    }
  }
}
const jobs=["idle","settings","project list","project read","sample names","wave read","Buddy settings","Buddy preset list","kit names","knobs read","knobs list","knobs write","take settings","take list","take write","parts settings","parts list","parts read","parts write","library packs","library files","library read","swap settings","take verify","song packs","song projects","song project","song PCM list","song PCM read","song guide settings","pack ref list","pack ref read","knob native"];
const job=n=>jobs[n]??`job ${n}`,hex=n=>n.toString(16).toUpperCase().padStart(2,"0");
export function describeEvent(e){
  const {kind,a,b,c}=e;
  switch(kind){
    case 1:case 2:return `${kind===1?"RX":"TX submitted"} ${hex(a)} ${hex(b)} ${hex(c)}`;
    case 3:return `USB host ${a} · Rhythm ${b?"confirmed":"not confirmed"} · raw ${c?"on":"off"}`;
    case 4:return `Pack ${a===255?"unknown":a+1} · Project ${b===255?"unknown":b+1} · beacon ${c}`;
    case 5:return `Buddy Play voices 0x${hex(a)} · preset index ${b} · ready ${c&3} · auto ${c>>2}`;
    case 6:return `${job(a)} · file flags 0x${hex(b)} · transport flags 0x${hex(c)}`;
    case 7:return "Start job: "+job(a);
    case 8:return `End job: ${job(a)} · open ${b} · pending close ${c}`;
    case 9:return `Failed: ${job(a)} · ${["other","SD timeout","SD refused","checksum","USB busy","packet lost"][b]??b}`;
    case 10:return `File TX op 0x${hex(a)} · ${b?"queued":"busy"}${c?" · settings":""}`;
    case 11:return `File RX op 0x${hex(a)}${a===5?" · refusal 0x"+hex(b):""}`;
    default:return "Unknown event";
  }
}
