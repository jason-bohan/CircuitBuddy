import assert from "node:assert/strict";
import test from "node:test";
import {connectBridge} from "../../web/fm1-bridge.js";

const prefix=[240,0,32,41,1,99,3];
function fixture(){
  const port=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
  const fi=port("CircuitBuddy FM-1"),fo=port(fi.name),ri=port("Circuit Rhythm"),ro=port(ri.name);
  const access=Object.assign(new EventTarget(),{inputs:[fi,ri],outputs:[fo,ro]});
  navigator.requestMIDIAccess=async()=>access;
  globalThis.localStorage={getItem:()=>null,setItem(){},removeItem(){}};
  const wire=[],packs=[[3,"Rings"],[7,"Tape"]],projects={3:[[0,"Same title"],[63,"Night"]],7:[[4,"Same title"]]};
  const emit=(...data)=>ri.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
  const reply=(...data)=>emit(...prefix,...data,247);
  let held=null,hold=false,invalid=false;
  fo.send=()=>{};
  ro.send=d=>{
    wire.push(Array.from(d));
    if(d[6]===73){emit(240,0,32,41,1,99,9,...Array(18).fill(0),3,247);return;}
    if(!prefix.every((v,i)=>d[i]===v))return;
    if(d[7]===64)reply(4);
    if(d[7]===11){
      const list=()=>{
        const type=d[8],pack=d[9],rows=type===2?packs:projects[pack];
        if(type===2){reply(11,2,rows.length);for(const [id,name] of rows)reply(12,2,id,...Buffer.from(name));}
        else{
          reply(11,3,pack,rows.length,0);
          for(const [id,name] of rows)reply(12,3,pack,invalid?64:id,...Buffer.from(name));
        }
      };
      if(hold&&d[8]===3){hold=false;held=list;}else list();
    }
  };
  return {wire,emit,ri,ro,access,packs,projects,hold:()=>hold=true,held:()=>held,
    release:()=>{const send=held;held=null;send();},invalid:()=>invalid=true,
    disconnect:()=>{ro.state="disconnected";access.dispatchEvent(new Event("statechange"));},
    reconnect:()=>{ro.state="connected";access.dispatchEvent(new Event("statechange"));}};
}
Object.defineProperty(globalThis,"navigator",{configurable:true,value:{locks:{request:async(_key,job)=>job()}}});
const settle=()=>new Promise(r=>setImmediate(r));
async function withBridge(run){
  const f=fixture();let inventory,changes=0;
  const close=await connectBridge(()=>{},undefined,undefined,undefined,undefined,
    {onSongInventory:x=>inventory=x,onSongInventoryInvalidated:()=>changes++});
  try{await settle();assert(inventory,"USB bridge must expose native Songs discovery");await run(f,inventory,()=>changes);}
  finally{close();}
}
const fileWire=f=>f.wire.filter(d=>prefix.every((v,i)=>d[i]===v)).map(d=>d.slice(7,-1));
test("only an observed Stop allows strict read-only cross-pack titles, preserving duplicate locations",async()=>{
  await withBridge(async(f,b)=>{
    await assert.rejects(b.scan(),/Stop/i);
    assert.deepEqual(fileWire(f),[]);
    f.emit(252);
    const rows=await b.scan();
    assert.deepEqual(rows,[{pack:3,packName:"Rings",project:0,name:"Same title"},
      {pack:3,packName:"Rings",project:63,name:"Night"},{pack:7,packName:"Tape",project:4,name:"Same title"}]);
    assert.deepEqual(fileWire(f),[[64],[11,2],[65],[64],[11,3,3,2],[65],[64],[11,3,7,2],[65],[64],[11,2],[65]]);
  });
});
test("a late response across a Start/Stop pulse or changed link never becomes a song snapshot",async()=>{
  await withBridge(async(f,b,changes)=>{
    f.emit(252);f.hold();const pending=b.scan();const rejected=assert.rejects(pending);
    await settle();assert(f.held());const before=changes();f.emit(250);f.emit(252);f.release();await rejected;
    assert(changes()>before);assert(!fileWire(f).some(d=>d[0]===11&&d[2]===7));
    f.hold();const dropped=b.scan(),failure=assert.rejects(dropped);await settle();assert(f.held());
    f.disconnect();f.reconnect();f.release();await failure;await assert.rejects(b.scan(),/Stop/i);
  });
});
test("a malformed strict project directory is refused, never published partially",async()=>{
  await withBridge(async(f,b)=>{
    f.emit(252);f.invalid();
    await assert.rejects(b.scan(),/directory entry/i);
    assert(!fileWire(f).some(d=>d[0]===11&&d[2]===7));
    assert.equal(fileWire(f).at(-1)[0],65);
  });
});

test("cancel and project change discard delayed rows; a new scan is explicit",async()=>{
  await withBridge(async(f,b)=>{
    f.emit(252);
    for(const retire of [()=>b.cancel(),()=>f.emit(207,0)]){
      f.hold();const scan=b.scan(),failure=assert.rejects(scan);
      await settle();assert(f.held());retire();f.release();await failure;
    }
    const rows=await b.scan();
    assert.equal(rows.length,3);
  });
});
test("a pack rename during the scan refuses the whole snapshot",async()=>{
  await withBridge(async(f,b)=>{
    f.emit(252);f.hold();const pending=b.scan(),failure=assert.rejects(pending,/pack directory changed/i);
    await settle();assert(f.held());f.packs[0][1]="Renamed";f.release();await failure;
    const rows=await b.scan();
    assert.equal(rows[0].packName,"Renamed");
  });
});

test("all 32 packs and 64 project slots retain their numeric identities",async()=>{
  await withBridge(async(f,b)=>{
    f.packs.splice(0,f.packs.length,...Array.from({length:32},(_,id)=>[id,"Pack "+id]));
    for(let pack=0;pack<32;pack++)f.projects[pack]=Array.from({length:64},(_,id)=>[id,"Title "+id]);
    f.emit(252);
    const rows=await b.scan();
    assert.equal(rows.length,2048);
    assert.equal(new Set(rows.map(r=>r.pack+":"+r.project)).size,2048);
    assert.equal(rows.filter(r=>r.name==="Title 63").length,32);
    assert.equal(fileWire(f).length,34*3);
    assert(fileWire(f).every(d=>[64,11,65].includes(d[0])));
  });
});

test("the kit playing bit revokes Stop even without realtime, and idle cannot re-arm the scan",async()=>{
  await withBridge(async(f,b)=>{
    f.emit(175,112,16); // Idle kit is not an observed Stop.
    await assert.rejects(b.scan(),/Stop/i);
    assert.deepEqual(fileWire(f),[]);
    f.emit(252);f.emit(175,112,24); // Clock Tx may be off.
    await assert.rejects(b.scan(),/playing/i);
    assert.deepEqual(fileWire(f),[]);
    f.emit(175,112,16);f.emit(175,112,0);
    await assert.rejects(b.scan(),/Stop/i);
    assert.deepEqual(fileWire(f),[]);
    f.emit(252);f.emit(248);f.emit(175,112,16); // Idle clock is not Start.
    assert.equal((await b.scan()).length,3);
  });
});
test("a playing kit retires a held directory and only a fresh Stop can retry",async()=>{
  await withBridge(async(f,b,changes)=>{
    f.emit(252);f.hold();const pending=b.scan(),failure=assert.rejects(pending);
    await settle();assert(f.held());const before=changes();
    f.emit(175,112,24);f.release();await failure;
    assert(changes()>before);
    assert(!fileWire(f).some(d=>d[0]===11&&d[2]===7));
    const wireCount=fileWire(f).length;
    f.emit(175,112,16);
    await assert.rejects(b.scan(),/Stop/i);
    assert.equal(fileWire(f).length,wireCount);
    f.emit(252);
    assert.equal((await b.scan()).length,3);
  });
});
