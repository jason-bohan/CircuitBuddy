import {CB_SYSEX_HEADER} from "./sysex.js";
// Publishes the Buddy Mixer state the bridge really has, for web/mixer.html.
// Read-only: it never changes a level, routing or audio path. Everything it reports
// comes from either the FM-1 mixer or observed Rhythm CCs (native send amounts).
// Missing reads are null, never guesses.
export const MIXER_CHANNEL="circuitbuddy-mixer";
export const ENGINES=["Empty","Drum kit","WTS","Resample","Bass","Chord","FM","Organ","Formant"];

function openChannel(){
  if(typeof BroadcastChannel==="undefined")return null;
  const channel=new BroadcastChannel(MIXER_CHANNEL);
  channel.unref?.();   // Node: a bridge test must still be able to exit.
  return channel;
}

// request(): asks the FM-1 for one 107/7 snapshot. Polled only while a mixer view says
// hello, so a bridge with no mixer open sends nothing new to the FM-1.
// trims(): asks once for the 107/9 report of all eight slot trims and FM-1 Out. The FM-1
// also sends it unasked when its mixer opens and after any trim change (rate-limited).
export function mixerFeed({request=()=>{},trims=()=>{},trim=()=>{},onLineIn=()=>{},channel=openChannel(),now=()=>Date.now(),pollMs=250,watchMs=3000}={}){
  const state={connected:true,mixerOpen:false,types:Array(8).fill(0),focus:-1,mask:0,
    levels:Array(8).fill(null),selected:null,output:null,meter:null,meterAt:0,
    rhythmSends:{source:"rhythm-midi-cc",active:false,tracks:Array.from({length:8},(_,i)=>({track:i+1,delay:null,reverb:null}))},
    lineIn:{available:false,source:"External line-in",level:null,monitor:null,dryWet:null,meter:null,
      controls:{level:false,monitor:false,dryWet:false}}};
  let watchedAt=-Infinity,timer=null,closed=false,project=-1;
  const publish=()=>{if(channel && !closed)channel.postMessage(snapshot());};
  const hasFader=slot=>{
    const type=state.types[slot];
    return (type>=2 && type<=7) || ((type===1 || type===8) && !!(state.mask>>slot&1));
  };
  function snapshot(){
    const li=state.lineIn;
    return {kind:"buddy-mixer",connected:state.connected,mixerOpen:state.mixerOpen,
      slots:state.types.map((type,i)=>({type,engine:ENGINES[type]??"Unknown",focused:state.focus===i,
        native:!!(state.mask>>i&1),level:state.levels[i]})),
      selected:state.selected,output:state.output,
      rhythmSends:{...state.rhythmSends,tracks:state.rhythmSends.tracks.map(t=>({...t}))},
      lineIn:{...li,controls:{...(li.controls||{})},
        meter:Array.isArray(li.meter)?li.meter.slice(0,2):null},
      meter:state.meter && now()-state.meterAt<1000?state.meter.slice():null};
  }
  function poll(){
    if(closed)return;
    if(now()-watchedAt>watchMs){clearInterval(timer);timer=null;return;}
    request();
  }
  if(channel)channel.onmessage=({data})=>{
    if(closed)return;
    if(data?.kind==="buddy-mixer-hello"){
      watchedAt=now();publish();
      if(!timer){timer=setInterval(poll,pollMs);timer.unref?.();request();trims();}
      return;
    }
    if(data?.kind==="buddy-mixer-trim" && state.connected && state.mixerOpen){
      const {slot,level}=data;
      if(!Number.isInteger(slot) || slot<0 || slot>=8)return;
      if(!Number.isInteger(level) || level<0 || level>100)return;
      if(!hasFader(slot) || !Number.isInteger(state.levels[slot]))return;
      let rem=level-state.levels[slot];
      if(!rem)return;
      state.levels[slot]=level;
      publish();
      while(rem!==0){
        const step=Math.max(-64,Math.min(63,rem));
        trim(slot,step);
        rem-=step;
      }
      return;
    }
    if(data?.kind==="buddy-mixer-line-in" && state.connected && state.lineIn?.available===true){
      const li=state.lineIn,ctrl=li.controls||{};
      let changed=false;
      if(typeof data.monitor==="boolean" && ctrl.monitor && typeof li.monitor==="boolean" && li.monitor!==data.monitor){
        li.monitor=data.monitor;changed=true;
      }
      if(Number.isInteger(data.dryWet) && data.dryWet>=0 && data.dryWet<=100 && ctrl.dryWet && Number.isInteger(li.dryWet) && li.dryWet!==data.dryWet){
        li.dryWet=data.dryWet;changed=true;
      }
      if(Number.isInteger(data.level) && data.level>=0 && data.level<=100 && ctrl.level && Number.isInteger(li.level) && li.level!==data.level){
        li.level=data.level;changed=true;
      }
      if(changed){onLineIn(snapshot().lineIn);publish();}
    }
  };
  return {
    snapshot,
    sends(value){state.rhythmSends=value;publish();},
    lineIn(value){
      state.lineIn=value?{
        available:value.available===true,
        source:typeof value.source==="string" && value.source?value.source:"External line-in",
        level:Number.isInteger(value.level)?value.level:null,
        monitor:typeof value.monitor==="boolean"?value.monitor:null,
        dryWet:Number.isInteger(value.dryWet)?value.dryWet:null,
        meter:Array.isArray(value.meter)?value.meter.slice(0,2):null,
        controls:{level:!!value.controls?.level,monitor:!!value.controls?.monitor,dryWet:!!value.controls?.dryWet},
      }:{available:false,source:"External line-in",level:null,monitor:null,dryWet:null,meter:null,
        controls:{level:false,monitor:false,dryWet:false}};
      publish();
    },
    // Rack triplets [type,bars,focus]: a slot whose engine changed has an unread level.
    rack(data){
      let changed=false;
      for(let i=0;i<8;i++){
        const type=data[3*i]??0;
        if(type!==state.types[i]){state.levels[i]=null;changed=true;}
        state.types[i]=type;
      }
      state.focus=[0,1,2,3,4,5,6,7].find(i=>data[3*i+2]===2)??-1;
      publish();
      if(changed)trims();
    },
    mask(mask){state.mask=mask;publish();},
    // A Rhythm knob turned this slot on the FM-1. Kit and Formant slots echo 107/6;
    // for the others the new value is only known once a snapshot reads it.
    knob(slot){if(state.types[slot]!==1 && state.types[slot]!==8 && state.selected!==slot){state.levels[slot]=null;publish();}},
    // Every SysEx the bridge sends the FM-1. A project load (80) resets every FM-1 slot
    // trim, so what was read before no longer holds until it is read again.
    sent(data){
      if(data.length===9 && data[4]===80 && CB_SYSEX_HEADER.every((b,i)=>data[i]===b)){
        const key=data[5]*128+data[6];
        if(key!==project || data[7]){project=key;state.levels.fill(null);publish();trims();}
      }
    },
    // Every mixer SysEx (107) the FM-1 sent to the bridge.
    message(data){
      if(data[4]!==107 || !CB_SYSEX_HEADER.every((b,i)=>data[i]===b) || data.at(-1)!==247)return;
      if(data.length===8 && data[5]===4 && data[6]<2){
        state.mixerOpen=!!data[6];
        // Closing the overlay stops meter sampling. A reopen needs a new snapshot.
        if(!state.mixerOpen)state.meter=null;
        publish();
      }
      if(data.length===9 && data[5]===6 && data[6]<8 && data[7]<=100){state.levels[data[6]]=data[7];publish();}
      // 107/9: every slot trim and FM-1 Out at once, so unselected slots need no SELECT.
      if(data.length===16 && data[5]===9 && data.slice(6,15).every(v=>v<=100)){
        state.levels=Array.from(data.slice(6,14));state.output=data[14];publish();
      }
      if(data.length===14 && data[5]===7 && data[7]<8 && data[9]<=100 && data[10]<=100){
        const [open,slot,type,level,output,left,right]=data.slice(6,13);
        state.mixerOpen=open===1;state.selected=slot;state.output=output;
        if(type===state.types[slot])state.levels[slot]=level;
        // The FM-1 only draws (and so only samples) its L/R cells while Buddy Mixer is shown.
        if(open===1 && left<=11 && right<=11){state.meter=[left,right];state.meterAt=now();}
        else state.meter=null;
        publish();
      }
    },
    close(){
      if(closed)return;
      state.connected=false;publish();closed=true;
      clearInterval(timer);timer=null;
      if(channel){channel.onmessage=null;channel.close?.();}
    },
  };
}
