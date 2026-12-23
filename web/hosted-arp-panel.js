// Native Rhythm Track 8 controls and a deliberately opt-in MIDI return.
// Arrhythmia owns note timing. This bridge never reflects returned notes back.
import {CB_SYSEX_HEADER, cbSysex} from "./sysex.js";
import {createArpSession} from "./rhythm-native-arp.js";
const header=[...CB_SYSEX_HEADER,112],fields=["flags","mode","rate","octaves","gate"];
const max=[3,4,5,2,3];
const byte=(n,limit=127)=>Number.isInteger(n)&&n>=0&&n<=limit;
const writable=r=>r?.status==="OK" && ["OK","EMPTY"].includes(r.block) && r.record!=="INVALID_OR_NOT_WRITABLE";
const connected=port=>port?.state==="connected";
export function hostedArpPanel({sendPanel,source,focus,target,onReturn=()=>{}}){
  let port,context,panelWork,returnWork,route,focusToken;
  const held=new Set();
  const arp=createArpSession({send:(connection,bytes)=>{
    if(connection!==port || !connected(port.input) || !connected(port.output))throw Error("Rhythm disconnected");
    port.output.send(bytes);
  }});
  function disable(){
    if(returnWork){
      returnWork=null;
      if(port){arp.setContext(port,null);arp.setContext(port,context);}
    }
    if(!route)return;
    const old=route;route=null;
    for(const pitch of held)try{old.target.release(pitch);}catch{}
    held.clear();onReturn(null);
  }
  function refresh(){
    const next=source();
    if(next!==context){
      disable();context=next;panelWork=null;
      if(port)arp.setContext(port,context);
    }
    if(route && !route.target.current())disable();
  }
  function panelFocus(next){
    if(focusToken!==next && panelWork){
      // Native replies have no nonce. Retire the in-flight status/set on
      // focus loss, not merely the UI reply; do not reuse a late response.
      arp.setContext(port,null);arp.setContext(port,context);
      panelWork=null;
    }
    focusToken=next;
  }
  function attach(input,output){
    if(port?.input===input && port?.output===output)return;
    disable();
    if(port)arp.disconnect(port);
    port=undefined;context=null;panelWork=null;focusToken=null;
    if(input && output){
      port={input,output};arp.reconnect(port);
    }
    refresh();
  }
  function packet(d){
    if(!header.every((v,i)=>d[i]===v) || d.at(-1)!==247)return false;
    const op=d[5],slot=d[7],tag=Array.from(d.slice(9,13));
    if(d[6]!==1 || !byte(slot,7) || d[8]!==8 ||
       !tag.some(Boolean) || !tag.every(v=>byte(v)) ||
       !(op===0 && d.length===14 || op===1 && d.length===16 && byte(d[13],4) && byte(d[14],max[d[13]])))return true;
    refresh();panelFocus(focus());
    if(!port || !context || context.engine!=="formant" || focusToken?.slot!==slot || panelWork || returnWork)return true;
    const work=panelWork={connection:port,ctx:context,focus:focusToken};
    const current=()=>panelWork===work && port===work.connection && source()===work.ctx && focus()===work.focus;
    // A matched reply from Rhythm is authoritative; an FM-1 edit intent is not.
    const retireIfOff=reply=>{
      if(reply?.status==="OK" && !(reply.config.flags&1))disable();
    };
    const send=(state,config)=>sendPanel(cbSysex(112,op,1,slot,8,...tag,state,...(config?fields.map(f=>config[f]):[])));
    void (async()=>{
      try{
        let {reply}=await arp.request(work.connection,work.ctx,"status");
        if(!current())return;
        retireIfOff(reply);
        if(op===1){
          if(!writable(reply)){send(0);return;}
          const desired={...reply.config,[fields[d[13]]]:d[14]};
          ({reply}=await arp.request(work.connection,work.ctx,"set",desired));
          if(!current())return;
          retireIfOff(reply);
        }
        if(reply?.status==="OK")send(writable(reply)?1:2,reply.config);
        else send(0);
      }finally{if(panelWork===work)panelWork=null;}
    })().catch(()=>{});
    return true;
  }
  async function enable(slot){
    refresh();
    if(route || returnWork || panelWork || !port || !context)return false;
    const lane=target(slot);
    if(!lane)return false;
    const work=returnWork={connection:port,ctx:context};
    const {reply}=await arp.request(work.connection,work.ctx,"status");
    if(returnWork!==work)return false;
    returnWork=null;
    if(!writable(reply) || !(reply.config.flags&1) || port!==work.connection ||
       source()!==work.ctx || !lane.current())return false;
    route={target:lane,ctx:work.ctx,slot};onReturn(slot);
    return true;
  }
  function rhythm(input,d){
    if(port?.input!==input)return false;
    refresh();
    if(arp.accept(port,context,d))return true;
    if(d[0]===252 || (context && d[0]===192+context.channel)){disable();return false;}
    if(!route)return false;
    const status=d[0],pitch=d[1],velocity=d[2];
    if(d.length===3 && status===176+context.channel && [120,123].includes(pitch)){
      disable();return true;
    }
    if(d.length!==3 || (status!==144+context.channel && status!==128+context.channel))return false;
    if(pitch<29 || !byte(pitch,103) || !byte(velocity))return true;
    if(status===144+context.channel && velocity){
      if(held.has(pitch))return true;
      try{route.target.note(pitch,velocity);held.add(pitch);}catch{disable();}
    }else if(held.delete(pitch)){try{route.target.release(pitch);}catch{disable();}}
    return true;
  }
  return {attach,refresh,panelFocus,packet,enable,disable,rhythm,retireSlot:number=>{if(route?.slot===number)disable();}};
}
