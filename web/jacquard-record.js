const pre=[240,0,32,41,0,96];
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const word=(b,i=0)=>new DataView(b.buffer,b.byteOffset,b.byteLength).getUint32(i,true);
function crc(bytes){
  let value=0xffffffff;
  for(const byte of bytes){
    value^=byte;
    for(let bit=0;bit<8;bit++)value=(value>>>1)^((value&1)?0xedb88320:0);
  }
  return ~value>>>0;
}

// The module's configuration is a fixed, non-executable note table. The released
// SDK uploader stops the old module; the native transport and project remain live.
export function jacquardPort(input,output,{current=()=>true,linkCurrent=()=>true}={}) {
  const stale=()=>Error("Rhythm project or link changed; old SDK operation retired.");
  const check=(guard=current)=>{if(!guard())throw stale();};
  const send=bytes=>output.send([...pre,...bytes,247]);
  function query(bytes,cmd,accept=()=>true,timeout=1200,guard=current,sent=()=>{}){
    return new Promise((resolve,reject)=>{
      check(guard);
      function done(error,data){clearTimeout(timer);input.removeEventListener("midimessage",got);error?reject(error):resolve(data);}
      function got({data}){if(pre.every((v,i)=>v===data[i])&&data[6]===cmd&&accept(data))done(guard()?null:stale(),data);}
      const timer=setTimeout(()=>done(guard()?Error("Rhythm did not answer the WTS recorder."):stale()),timeout);
      input.addEventListener("midimessage",got);
      try{check(guard);send(bytes);sent();}catch(e){done(e);}
    });
  }
  async function read(address){
    const addr=[0,0,0,address>>7,address&127];
    const r=await query([125,...addr],125,d=>d.length===77&&addr.every((v,i)=>d[i+7]===v));
    return Uint8Array.from({length:32},(_,i)=>r[12+i*2]*16+r[13+i*2]);
  }
  async function write(offset,bytes,sent=()=>{}){
    check();send([4,0,offset>>7,offset&127,...Array.from(bytes).flatMap(v=>[v>>4,v&15])]);sent();
    await sleep(10);check();
  }
  async function status(){
    const active=await query([127],127);
    if(active[7]!==3 || active[18]!==1)throw Error("Open Buddy Grid on the Rhythm.");
    // Read an aligned block containing the module's own published status at 0x3d0.
    const b=(await read(0x3c0)).slice(16);
    if(word(b)!==0x3153514a)throw Error("Open the updated CircuitBuddy grid first.");
    return {gen:word(b,4),pattern:b[8],armed:b[9],result:b[10],base:b[11],page:b[12],safe:b[13],running:!!b[14],pulse:b[15]};
  }
  async function nativeNotes(){
    const before=await status();
    const meta=await read(0x3e0),address=meta[0]+256*meta[1];
    if(address<0x100||address+48>0x3d0)throw Error("Update the Rhythm companion before recording.");
    const aligned=address&~31;
    const blocks=[];for(let at=aligned;at<address+48;at+=32)blocks.push(...await read(at));
    const data=blocks.slice(address-aligned);
    const after=await status();
    if(before.gen!==after.gen || before.pattern!==after.pattern || after.safe!==1)
      throw Error("Select WTS in Buddy Grid before recording.");
    const notes={};
    for(let step=0;step<16;step++){const [pitch,velocity,gate]=data.slice(3*step,3*step+3);
      if(velocity && pitch>=29 && pitch<=103 && gate>0 && gate<=96)notes[step]={pitch,velocity,gate};}
    return {state:after,notes};
  }
  async function configure(state,mode,parameter,page,notes=[],chords={}){
      const header=await read(0x400),size=word(header,4);
      if(word(header)!==0x324d5243||size<96||size>13520)throw Error("Unexpected Rhythm module.");
      const old=new Uint8Array(64);
      old.set(await read(0x420));old.set(await read(0x440),32);
      if(String.fromCharCode(...old.slice(0,8))!=="CBJQ0001")throw Error("Wrong grid version.");
      const config=new Uint8Array(64);config.set(old.slice(0,8));
      new DataView(config.buffer).setUint32(8,state.gen,true);
      config.set([state.pattern,mode,parameter,page],12);
      notes.forEach((n,i)=>{if(n)config.set([n.pitch,n.velocity,n.gate],16+i*3);});
      const oldPoly=Uint8Array.from([...await read(0x460),...await read(0x480)].slice(0,56));
      if(String.fromCharCode(...oldPoly.slice(0,8))!=="CBPOLY01")throw Error("Update Buddy Grid for chord recording.");
      const poly=oldPoly.slice();if(mode===2)poly.fill(0,8);
      if(mode===2)for(let s=0;s<16;s++)(chords[s]||[]).slice(0,3).forEach((n,j)=>poly[8+s*3+j]=n.pitch);
      const gateOffset=152;
      const ext=Uint8Array.from([...await read(0x480),...await read(0x4a0),...await read(0x4c0)].slice(24,80));
      const hasGates=String.fromCharCode(...ext.slice(0,8))==="CBGATE01";
      const gates=ext.slice();
      if(hasGates && mode===2){
        gates.fill(0,8);
        for(let s=0;s<16;s++)(chords[s]||[]).slice(0,3).forEach((n,i)=>gates[8+3*s+i]=Math.min(96,n.gate));
      }
      const a=new Uint8Array(size),b=new Uint8Array(size);
      if(hasGates){a.set(ext,gateOffset);b.set(gates,gateOffset);}a.set(oldPoly,96);b.set(poly,96);
      a.set(old,32);b.set(config,32);
      const check=new Uint8Array(4);
      new DataView(check.buffer).setUint32(0,(word(header,8)^crc(a)^crc(b))>>>0,true);
      let dirty=false,restartSent=false;
      async function stage(table,checksum){
        await write(32,table.slice(0,32),()=>{dirty=true;});await write(64,table.slice(32));await write(96,poly.slice(0,32));await write(128,poly.slice(32));if(hasGates){
          await write(gateOffset+8,gates.slice(8,40));await write(gateOffset+40,gates.slice(40));
          const copy=[...await read(0x4a0),...await read(0x4c0)];
          if(!gates.slice(8).every((v,i)=>v===copy[i]))throw Error("Chord gate readback failed.");
        }
        await write(8,checksum);
        const copy=[...await read(0x420),...await read(0x440)];
        const polyCopy=[...await read(0x460),...await read(0x480)];
        if(!poly.every((v,i)=>v===polyCopy[i]) || !table.every((v,i)=>v===copy[i])||word(await read(0x400),8)!==word(check))
          throw Error("WTS transfer checksum readback failed.");
      }
      try{
        await stage(config,check);
        const ack=await query([5],127,()=>true,1200,current,()=>{restartSent=true;});
        if(ack[7]!==3||ack[18]!==1)throw Error("Rhythm declined the grid update.");
      }catch(e){
        if(!dirty||!linkCurrent()||(restartSent&&!current()))throw e;
        // The card's layout is not known. Request the picker but never choose
        // a pad (the bundled Buddy Grid is on 6, not necessarily on 1).
        let guidance="Module recovery not confirmed";
        try{
          const deadline=performance.now()+1200;
          const status=command=>query([6,command],6,d=>d.length===15,Math.max(1,deadline-performance.now()),linkCurrent);
          let picker=await status(0);
          while(picker[7]===1&&picker[8]===4&&performance.now()+80<deadline){
            await sleep(80);picker=await status(127);
          }
          if(picker[7]===2&&picker[8]===4&&picker[10]>0&&picker[10]<=32&&picker[12]===1)guidance="Select Buddy Grid to recover";
        }catch{/* The original transfer error still matters, even if recovery times out. */}
        const message=String(e.message||e).replace(/\.$/,"");
        throw Error(`${message}. ${guidance}.`,{cause:e});
      }
  }
  return {status,nativeNotes,
    async kitControl(flags,lastPad,layout,idleOnly=false){
      const state=await status();
      if(idleOnly && (state.running || state.armed || state.safe!==2))return;
      if(state.safe!==2)throw Error("Release the pads in Rhythm drum Sample view first.");
      const positions=layout?.pads??[];
      const data=positions.map((pitch,i)=>({pitch,velocity:i===0?77:0,gate:i===0?layout.shape:0}));
      await configure(state,3,flags&7,lastPad&7,data);
    },
    // Go CR (#504): restart Buddy Grid in one synth slot's Note view at the
    // note's page and pitch window, Follow off, with that bar's notes lit.
    // The module has no live input, so the SDK restart is the only route.
    // Musical data, the project and the transport are not touched.
    async view({slot,base,page,notes=[]}){
      const state=await status();
      if(!(slot>=2 && slot<=7) || !(base>=29 && base<=100))throw Error("Go CR needs Tracks 3–8.");
      if(!state.safe)throw Error("Release the Rhythm pads before Go CR.");
      await configure(state,6,base,(page&1)|slot<<1|(state.running?16:0),notes);
    },
    async commit(notes,expected,chords){
      const state=await status();
      if(state.safe!==1||state.gen!==expected.gen||state.pattern!==expected.pattern)
        throw Error("The project or recording lane changed. The full draft is retained.");
      await configure(state,2,state.base,state.page,notes,chords);
      for(let i=0;i<70;i++){
        await sleep(45);const reply=await status();
        if(reply.result===2)return;
        if(reply.result===3)throw Error("The Rhythm refused this take. Its existing notes were protected.");
      }
      throw Error("WTS write not confirmed. Check the piano roll before saving.");
    }};
}
