import {CB_SYSEX_HEADER, cbSysex} from "./sysex.js";
import {decodeRhythmEngineStatus,decodeRhythmTrack8Owner,isRhythmTrack8SamplePack} from "./rhythm-engine-status.js";
// Arrhythmia card engstatus, as decoded by SDK tools/module.py. The candidate
// can differ from the running engine during a pack change: require both CRCs.
const card=[240,0,32,41,0,96,16,11];
const prefix=(d,p)=>p.every((v,i)=>d[i]===v);
const cardWord=(d,i)=>d.slice(i,i+5).reduce((word,digit)=>word*128+digit,0);
function stableV5(d){
  // Match the readiness conditions of the stock engine decoder, but preserve
  // the candidate/resident CRC match below for compatible custom Formants.
  if((d[10]&25)!==25 || [217,237].some(i=>d[i]>15))return false;
  const [,token,loader,queue,busy,excluded]=d.slice(151,157);
  const phase=cardWord(d,217)&255,health=cardWord(d,237);
  return !(token&1) && loader!==5 && queue===3 && !busy && !excluded &&
    phase!==1 && phase!==2 && (health===1 || health===0x10001);
}
function publishedFormant(d,pack){
  if(d.length!==[0,163,203,223,248,253][d[9]] || d[8]!==69 || d.at(-1)!==247 ||
     d.slice(1,-1).some(v=>v>127) || (d[10]&24)!==24 || d[151]!==6)return false;
  if(d[9]===5 && !stableV5(d))return false;
  const bytes=[];
  for(let i=11;i<71;i+=5){
    if(d[i]>15)return false;
    const word=cardWord(d,i);
    for(let shift=0;shift<32;shift+=8)bytes.push((word>>>shift)&255);
  }
  return prefix(bytes,[69,79,80,49,0]) && bytes[8]===1 && bytes[9]===6 && !bytes[10] &&
    bytes[16]===pack && bytes[17]===6 && bytes.slice(12,16).every((v,i)=>v===bytes[20+i]) &&
    String.fromCharCode(...bytes.slice(40,48)).replace(/\0+$/,"").toLowerCase()==="formant";
}

// Native Formant macros are CC21–28, not stock sample-track knob names.
const extraNames=["Decay","Sustain","Release","Formant Shift","Bandwidth","Breath"];
export function formantLive(sendFM,sendCR,onEdit=()=>{},report=()=>{},onArpState=()=>{},onTrack8State=()=>{}){
  let state,boundPack=null,track8Module=null,capable=false,published=false,active=false,pending=false,arpSource=null,arpFocus=null;
  let track8State="unbound",probeTimer;
  const stopProbeTimer=()=>{clearTimeout(probeTimer);probeTimer=undefined;};
  function setTrack8State(next){
    if(track8State!==next){track8State=next;onTrack8State();}
  }
  const held=new Set();
  let slot=-1, addressedKeys=false;
  const available=()=>!!(state && published && capable);
  const capability=()=>sendFM(cbSysex(104,3,+available()));
  function note(pitch,vel){if(available())sendCR([(vel?144:128)+state.channel,pitch,vel]);}
  function liveNote(pitch,velocity){
    if(velocity){held.add(pitch);note(pitch,velocity);}
    else if(held.delete(pitch))note(pitch,0);
  }
  const screen=open=>sendFM(cbSysex(104,open?0:1,state.preset,state.morph,state.attack,+state.saved));
  // Only values observed from the current binding may seed extra macro edits.
  const extras=()=>sendFM(cbSysex(104,4,state.extra.reduce((m,v,i)=>v===null?m:m|1<<i,0),
    ...state.extra.map(v=>v??0)));
  function leave(close=true){
    if(!active)return;
    active=false;arpFocus=null;onArpState();
    for(const pitch of held)sendCR([128+state.channel,pitch,0]);
    held.clear();
    if(close)sendFM(cbSysex(104,2));
  }
  function probe(announce=true){
    if(!Number.isInteger(boundPack)||track8State==="owned"||track8State==="samples"||probeTimer!==undefined)return;
    pending=true;
    if(announce)setTrack8State("checking");else track8State="checking";
    probeTimer=setTimeout(()=>{
      probeTimer=undefined;
      if(pending)setTrack8State("unverified");
    },1200);
    probeTimer.unref?.();
    sendCR([...card,247]);
  }
  function bind(seed,pack=seed?.pack??null){
    leave();stopProbeTimer();published=pending=false;
    boundPack=pack;track8Module=null;track8State="unbound";
    arpSource=null;onArpState();
    state=seed?{...seed,saved:true,extra:Array(6).fill(null),prompted:0}:null;
    // Ownership is a Rhythm fact; an FM-1 without hosted playback support
    // still must not assign over a module.
    probe(false);
    if(capable)capability();
  }
  function observe(cc,value,liveEdit=true){
    const previous=cc===21?state.morph:state.attack;
    if(liveEdit && active && available() && (cc===21 || cc===22) && previous!==value)
      onEdit(slot,cc,value,previous);
    if(cc===8){state.preset=value<16?value:127;state.saved=false;}
    else if(cc===21)state.morph=value;
    else if(cc===22)state.attack=value;
    else {
      if(state.extra[cc-23]===value)return;
      state.extra[cc-23]=value;
      if(active)extras();
      return;
    }
    if(active)screen(false);
  }
  function adjust(which,delta){
    const cc=[8,21,22][which],previous=[state.preset,state.morph,state.attack][which];
    const value=which===0 && previous===127?0:Math.max(0,Math.min(which===0?15:127,previous+delta));
    if(value===previous)return;
    sendCR([176+state.channel,cc,value]);observe(cc,value);
  }
  function turn(d){
    if(!active || d.length!==3 || d[0]!==175 || !Number.isInteger(d[1]) || !Number.isInteger(d[2]) || d[2]<1 || d[2]>127)return false;
    const source=d[1],index=source===96 || source===80?0:source===111 || source===81?1:source-80;
    if(index<0 || index>7)return false;
    const delta=d[2]-64;
    if(!delta)return true;
    if(index<2){adjust(index+1,delta);return true;}
    adjustExtra(index-2,delta);
    return true;
  }
  function adjustExtra(i,delta){
    const known=state.extra[i];
    if(known===null){
      if(!(state.prompted&(1<<i))){
        state.prompted|=1<<i;
        report("Formant: move "+extraNames[i]+" on native Rhythm Track 8 once to pick up its current value.");
      }
      return;
    }
    const cc=23+i,value=Math.max(0,Math.min(127,known+delta));
    if(value!==known){sendCR([176+state.channel,cc,value]);observe(cc,value);}
  }
  return {
    ownsTrack8:()=>!!state && published,
    track8Module:()=>track8Module,
    track8State:()=>track8State,
    retryTrack8Status(){if(track8State==="unverified")probe();},
    bind, leave, available, note, turn,
    control(cc,value){
      if(!available() || (cc!==21 && cc!==22))return;
      observe(cc,value,false);
      sendCR([176+state.channel,cc,value]);
    },
    enableLiveArp(){
      if(addressedKeys)return;
      for(const pitch of held)note(pitch,0);
      held.clear();addressedKeys=true;
    },
    arpNote(index,pitch,velocity){if(active && index===slot && addressedKeys)liveNote(pitch,velocity);},
    arpSource:()=>arpSource,
    arpFocus:()=>arpFocus,
    focus(index){
      if(!available())return false;
      if(!active || slot!==index){arpFocus={slot:index};}
      slot=index;active=true;extras();screen(true);onArpState();return true;
    },
    rhythm(d){
      if(prefix(d,card)){
        if(pending){
          const engine=decodeRhythmEngineStatus(d);
          // Candidate pack and CRC must agree with the loaded engine; never
          // enable a native route during a card or pack swap.
          const pack=d.slice(31,36).reduce((v,n)=>v*128+n,0)&255;
          const matched=d.slice(26,31).every((v,i)=>v===d[36+i]);
          arpSource=state && engine?.state==="loaded" && pack===boundPack && matched ?
            {engine:engine.engine,channel:state.channel} : null;
          published=Boolean(state && publishedFormant(d,boundPack));
          track8Module=published?"Formant":decodeRhythmTrack8Owner(d,boundPack);
          const known=track8Module?"owned":isRhythmTrack8SamplePack(d,boundPack)?"samples":null;
          if(known){pending=false;stopProbeTimer();setTrack8State(known);}else leave();
          onArpState();if(capable)capability();
        }
        return true;
      }
      if(!state)return false;
      const cc=d[1];
      if(d.length===3 && d[0]===176+state.channel && Number.isInteger(cc) &&
         (cc===8 || cc>=21 && (cc<=22 || published && cc<=28)) &&
         Number.isInteger(d[2]) && d[2]>=0 && d[2]<=127){
        observe(cc,d[2]);return active;
      }
      if(turn(d))return true;
      if(active && d[0]===175 && d[1]===119 && d[2]!==8+slot)leave();
      return false;
    },
    fm(d){
      if(d.length===7 && prefix(d,[...CB_SYSEX_HEADER,106,1]) && d[6]===247){
        capable=true;capability();if(track8State==="unverified")probe();return true;
      }
      if(!active)return false;
      if(d.length===8 && prefix(d,[...CB_SYSEX_HEADER,105]) && d[7]===247){
        if(d[5]===3)leave(false);
        else if(d[5]<3 && d[6]<128)adjust(d[5],d[6]-64);
        else if(d[5]>=4 && d[5]<=9 && d[6]<128)adjustExtra(d[5]-4,d[6]-64);
        return true;
      }
      if(d.length===3 && (d[0]===158 || d[0]===142)){
        // The raw keys also feed the phrase recorder. Capable firmware returns
        // its sounding notes separately; forwarding both would double a pluck.
        if(!addressedKeys)liveNote(d[1],d[0]===158?d[2]:0);
        return true;
      }
      return false;
    }
  };
}
