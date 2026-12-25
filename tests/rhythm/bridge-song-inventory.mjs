import assert from "node:assert/strict";
import test from "node:test";
import {crc32} from "node:zlib";
import {connectBridge} from "../../web/fm1-bridge.js";
import {decodeSongTitleRecord,songTitleLocator} from "../../web/song-title-record.js";

const prefix=[240,0,32,41,1,99,3];
const nib=n=>Array.from({length:8},(_,i)=>(n>>>(28-4*i))&15);
function pack7(bytes){
  const out=[];
  for(let i=0;i<bytes.length;i+=7){
    const chunk=bytes.subarray(i,i+7);
    out.push(chunk.reduce((mask,b,j)=>mask|((b>>7)<<j),0),...chunk.map(b=>b&127));
  }
  return out;
}
function native(){
  const b=Buffer.alloc(169092);b.write("RUSE");b.writeUInt32LE(b.length,4);b.writeUInt32LE(1,8);
  return b;
}
function title(pack,project,name,prg){
  const b=Buffer.alloc(4932),text=Buffer.from(name);
  b.write("RIFF");b.writeUInt32LE(b.length-8,4);b.write("WAVEfmt ",8);
  b.writeUInt32LE(16,16);b.set([1,0,1,0,128,187,0,0,0,119,1,0,2,0,16,0],20);
  b.write("cbnm",36);b.writeUInt32LE(80,40);b.write("CBN1",44);
  b.set([1,pack,project,text.length],48);b.writeUInt32LE(crc32(prg),52);b.set(text,56);
  b.writeUInt32LE(crc32(b.subarray(44,120)),120);b.write("data",124);b.writeUInt32LE(4800,128);
  return b;
}
function fixture(){
  const port=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
  const fi=port("CircuitBuddy FM-1"),fo=port(fi.name),ri=port("Circuit Rhythm"),ro=port(ri.name);
  const access=Object.assign(new EventTarget(),{inputs:[fi,ri],outputs:[fo,ro]});
  navigator.requestMIDIAccess=async()=>access;
  globalThis.localStorage={getItem:()=>null,setItem(){},removeItem(){}};
  const wire=[],packs=[[3,"Rings"],[7,"Tape"]],projects={3:[[0,"Same title"],[63,"Night"]],7:[[4,"Same title"]]};
  const emit=(...data)=>ri.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
  const reply=(...data)=>emit(...prefix,...data,247);
  const pcm={3:[],7:[]},files=new Map();
  let held=null,hold=false,holdRead=0,invalid=false;
  fo.send=()=>{};
  ro.send=d=>{
    wire.push(Array.from(d));
    if(d[6]===73){emit(240,0,32,41,1,99,9,...Array(18).fill(0),3,247);return;}
    if(!prefix.every((v,i)=>d[i]===v))return;
    if(d[7]===64)reply(4);
    if(d[7]===11){
      const list=()=>{
        const type=d[8],pack=d[9],rows=type===2?packs:type===3?projects[pack]:pcm[pack]??[];
        if(type===2){reply(11,2,rows.length);for(const [id,name] of rows)reply(12,2,id,...Buffer.from(name));}
        else{
          reply(11,type,pack,rows.length,0);
          for(const [id,name] of rows)reply(12,type,pack,invalid?64:id,...Buffer.from(name));
        }
      };
      if(hold&&d[8]===3){hold=false;held=list;}else list();
    }
    if(d[7]===1){
      const f=d.slice(16,19),bytes=files.get(f.join(":"));
      assert(bytes,"unexpected file read "+f.join(":"));
      const send=()=>{
        reply(1,...nib(0),...f,1,...nib(bytes.length));
        let counter=1;
        for(let at=0;at<bytes.length;at+=7168)
          reply(2,...nib(counter++),...f,...pack7(bytes.subarray(at,at+7168)));
        reply(3,...nib(counter),...f,...nib(crc32(bytes)));
      };
      if(holdRead===f[0]){holdRead=0;held=send;}else send();
    }
  };
  return {wire,emit,ri,ro,access,packs,projects,pcm,files,hold:()=>hold=true,holdRead:(type=5)=>holdRead=type,held:()=>held,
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


function named(f,pack,project,slot,name){
  const prg=native();
  f.pcm[pack].push([slot,`${String(slot).padStart(2,"0")}_CB Title ${String(project+1).padStart(2,"0")}-0001.wav`]);
  f.files.set(`3:${pack}:${project}`,prg);
  f.files.set(`5:${pack}:${slot}`,title(pack,project,name,prg));
  return prg;
}
test("optional Buddy title scan returns exact persisted title at each duplicate native location",async()=>{
  await withBridge(async(f,b)=>{
    named(f,3,0,8,"Midnight");named(f,7,4,9,"Midnight");
    f.emit(252);
    const rows=await b.scan({includeBuddyTitles:true});
    assert.deepEqual(rows.map(r=>[r.pack,r.project,r.name,r.nativeName,r.titleState]),[
      [3,0,"Midnight","Same title","verified"],[3,63,"Night","Night","native"],[7,4,"Midnight","Same title","verified"]]);
    assert(fileWire(f).some(d=>d[0]===1&&d[9]===3));
    assert(fileWire(f).every(d=>[1,11,64,65].includes(d[0])));
  });
});


test("unverified Buddy title retains native name for malformed, stale and ambiguous records",async()=>{
  await withBridge(async(f,b)=>{
    const prg=named(f,3,0,8,"Revised");
    named(f,3,63,9,"Wrong CRC");
    named(f,7,4,10,"Ambiguous");
    prg[100]^=1; // same native name, changed saved file
    f.files.get("5:3:9")[52]^=1;
    f.pcm[7].push([11,"99_CB Title 05-bogus.wav"]); // malformed competing family
    f.emit(252);
    const rows=await b.scan({includeBuddyTitles:true});
    assert.deepEqual(rows.map(r=>[r.name,r.titleState]),[
      ["Same title","unverified"],["Night","unverified"],["Same title","unverified"]]);
    assert(!fileWire(f).some(d=>d[0]===1&&d[10]===7),"ambiguous title needs no file read");
    assert(fileWire(f).every(d=>[1,11,64,65].includes(d[0])));
  });
});

test("a held title or native file read retires on cancel, playing kit or link replacement",async()=>{
  await withBridge(async(f,b)=>{
    named(f,3,0,8,"Revised");
    for(const [type,retire] of [[5,()=>b.cancel()],[3,()=>{f.emit(175,112,24);f.emit(252);}],[5,()=>{f.disconnect();f.reconnect();}]]){
      f.emit(252);f.holdRead(type);
      const pending=b.scan({includeBuddyTitles:true}),failure=assert.rejects(pending);
      await settle();assert(f.held());
      const before=fileWire(f).length;retire();f.release();await failure;
      assert.deepEqual(fileWire(f).slice(before),[[65]],"only close the old file; do not open another");
    }
    await assert.rejects(b.scan({includeBuddyTitles:true}),/Stop/i);
    f.emit(252);
    assert.equal((await b.scan({includeBuddyTitles:true}))[0].name,"Revised");
  });
});

test("changed PCM or project directory after reading title rejects the entire result",async()=>{
  await withBridge(async(f,b)=>{
    named(f,3,0,8,"Revised");
    for(const mutate of [()=>f.pcm[3].push([12,"12_New.wav"]),()=>f.projects[3][0][1]="Renamed"]){
      f.emit(252);f.holdRead(3);
      const pending=b.scan({includeBuddyTitles:true}),failure=assert.rejects(pending,/directory changed/i);
      await settle();assert(f.held());mutate();f.release();await failure;
      assert(!fileWire(f).slice(-3).some(d=>d[0]===1));
    }
    const rows=await b.scan({includeBuddyTitles:true});
    assert.equal(rows[0].name,"Revised");assert.equal(rows[0].nativeName,"Renamed");
  });
});

test("title parser validates CBN1 wrapper, exact RUSE CRC, binding, UTF-8 and silent PCM",()=>{
  const prg=native(),good=title(7,4,"Café 🎹",prg);
  assert.equal(decodeSongTitleRecord(good,prg,7,4),"Café 🎹");
  assert.equal(decodeSongTitleRecord(good,prg,7,5),null);
  assert.equal(decodeSongTitleRecord(good,prg,6,4),null);
  for(const change of [
    b=>b[0]^=1,b=>b[24]^=1,b=>b[40]^=1,b=>b[48]^=1,b=>b[51]=0,b=>b[52]^=1,
    b=>b[56]=0xff,b=>b[56]=0x1f,b=>b[56]=32,b=>b[119]=1,b=>b[120]^=1,b=>b[124]^=1,b=>b[132]=1
  ]){
    const bad=Buffer.from(good);change(bad);
    if(bad[120]===good[120])bad.writeUInt32LE(crc32(bad.subarray(44,120)),120);
    assert.equal(decodeSongTitleRecord(bad,prg,7,4),null);
  }
  assert.equal(decodeSongTitleRecord(good.subarray(0,-1),prg,7,4),null);
  const changed=Buffer.from(prg);changed[100]^=1;
  assert.equal(decodeSongTitleRecord(good,changed,7,4),null);
  assert.equal(decodeSongTitleRecord(good,prg.subarray(0,-1),7,4),null);
  assert.deepEqual(songTitleLocator({id:8,name:"08_CB Title 05-0001.wav"}),{slot:8,project:4,generation:1,valid:true});
  assert.deepEqual(songTitleLocator({id:8,name:"99_CB Title 05-0001.wav"}),{slot:8,project:4,generation:1,valid:false});
  assert.deepEqual(songTitleLocator({id:8,name:"CB Title 05-wrong.wav"}),{slot:8,project:4,generation:NaN,valid:false});
  assert.equal(songTitleLocator({id:8,name:"CB Title 65-0001.wav"}),null);
});

test("oversized named metadata read aborts before the native or a later pack read",async()=>{
  await withBridge(async(f,b)=>{
    named(f,3,0,8,"Revised");
    const marker=f.files.get("5:3:8");
    f.files.set("5:3:8",Buffer.concat([marker,Buffer.from([0])]));
    f.emit(252);
    await assert.rejects(b.scan({includeBuddyTitles:true}),/invalid sample size/i);
    assert(!fileWire(f).some(d=>d[0]===1&&d[9]===3));
    assert.equal(fileWire(f).at(-1)[0],65);
  });
});

test("a confirmed rebind follows the exact new native file and never falls back to a stale title",async()=>{
  await withBridge(async(f,b)=>{
    const project=named(f,3,0,9,"Midnight");
    project[100]^=1;
    const next=title(3,0,"Midnight",project);
    next.write("CBN2",44);next[48]=2;
    next.writeUInt32LE(crc32(next.subarray(44,120)),120);
    f.pcm[3].unshift([8,"08_CB Title 01-0002.wav"]);
    f.files.set("5:3:8",next);
    f.emit(252);
    const scan=async()=> (await b.scan({includeBuddyTitles:true}))[0];
    assert.equal((await scan()).name,"Midnight");
    project[100]^=1;
    assert.equal((await scan()).titleState,"unverified");
    project[100]^=1;
    f.pcm[3].push([10,"10_CB Title 01-0002.wav"]);
    assert.equal((await scan()).titleState,"unverified");
    f.pcm[3].pop();
    f.pcm[3].pop();
    assert.equal((await scan()).titleState,"unverified");
  });
});

test("rename keeps native bytes and location, and never revives an older matching title",async()=>{
  await withBridge(async(f,b)=>{
    const project=named(f,3,0,8,"Old");
    const renamed=title(3,0,"New",project);
    renamed.write("CBN2",44);renamed[48]=2;
    renamed.writeUInt32LE(crc32(renamed.subarray(44,120)),120);
    f.pcm[3].push([9,"09_CB Title 01-0002.wav"]);
    f.files.set("5:3:9",renamed);
    f.emit(252);
    const scan=()=>b.scan({includeBuddyTitles:true});
    const rows=await scan();
    assert.deepEqual(rows.filter(r=>r.pack===3&&r.project===0),[
      {pack:3,packName:"Rings",project:0,name:"New",nativeName:"Same title",titleState:"verified"}
    ]);
    renamed[56]^=1;
    const [bad]=await scan();
    assert.equal(bad.titleState,"unverified");
    assert.equal(bad.name,"Same title");
  });
});
