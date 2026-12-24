// #504 Go CR: the bridge's only route into Buddy Grid is the SDK module
// restart. Stage a view request against a fake Rhythm holding the shipped
// 02cbgrid.mod and check the bytes, the image checksum and the refusals.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {jacquardPort} from "../../web/jacquard-record.js";

const pre=[240,0,32,41,0,96];
const mod=readFileSync(new URL("../../rhythm-companion/02cbgrid.mod",import.meta.url));
const crc=bytes=>{let v=0xffffffff;for(const b of bytes){v^=b;for(let k=0;k<8;k++)v=(v>>>1)^((v&1)?0xedb88320:0);}return ~v>>>0;};

function rhythm({safe=3,running=1,open=true,fail=null,picker="confirmed"}={}){
  const mem=new Uint8Array(0x4000),view=new DataView(mem.buffer);
  mem.set(mod,0x400);
  view.setUint32(0x3d0,0x3153514a,true);view.setUint32(0x3d4,5,true);
  mem.set([2,0,0,60,0,safe,running,30],0x3d8); // pattern, capture, result, base, page, safe, running, pulse
  const listeners=new Set(),writes=[],pickerCommands=[];let restarts=0,corrupted=false;
  const reply=data=>queueMicrotask(()=>{for(const f of listeners)f({data:Uint8Array.from([...pre,...data,247])});});
  const active=()=>{const a=new Array(13).fill(0);a[0]=open?3:0;a[11]=open?1:0;return a;}; // d[7], d[18]
  const input={addEventListener:(_,f)=>listeners.add(f),removeEventListener:(_,f)=>listeners.delete(f)};
  const output={send(d){
    const body=d.slice(6,-1),cmd=body[0];
    if(cmd===127)reply([127,...active()]);
    else if(cmd===125){const addr=body.slice(1,6),at=addr[3]<<7|addr[4];
      const data=mem.slice(at,at+32);
      if(fail==="readback"&&writes.length&&at===0x420&&!corrupted){data[0]^=1;corrupted=true;}
      reply([125,...addr,...[...data].flatMap(v=>[v>>4,v&15])]);}
    else if(cmd===4){
      if(fail==="first-send" || (fail==="second-send"&&writes.length===1))throw Error("USB send refused");
      const at=0x400+(body[2]<<7|body[3]),nib=body.slice(4);
      for(let i=0;i<nib.length/2;i++)mem[at+i]=nib[2*i]<<4|nib[2*i+1];writes.push(at);}
    else if(cmd===5){restarts++;reply([127,...(fail==="restart"?new Array(13).fill(0):active())]);}
    else if(cmd===6){pickerCommands.push(body);
      if(body[1]===0){
        if(picker==="confirmed")reply([6,2,4,1,6,0,1,0]);
        else if(["scanning","scan-timeout"].includes(picker))reply([6,1,4,0,0,0,0,0]);
        else if(picker==="no-card")reply([6,2,4,0,0,0,2,0]);
        else if(picker==="no-folder")reply([6,2,4,0,0,0,3,0]);
        else if(picker==="empty")reply([6,2,4,0,0,0,1,0]);
        else if(picker==="refused")reply([6,0,3,0,0,0,0,0]);
        else if(picker==="malformed")reply([6,2,4]);
      }else if(body[1]===127 && picker==="scanning")reply([6,2,4,1,6,0,1,0]);
      else if(body[1]===127 && picker==="scan-timeout")reply([6,1,4,0,0,0,0,0]);
    }
  }};
  return {mem,input,output,writes,pickerCommands,restarts:()=>restarts};
}

// Track 3 (slot 2), MIDI 64 at step 10 -> page 1 (second page), base 63, while running.
{
  const r=rhythm(),notes=Array(16).fill(null);notes[10]={pitch:64,velocity:96,gate:18};
  const polyBefore=r.mem.slice(0x460,0x4c8);
  await jacquardPort(r.input,r.output).view({slot:2,base:63,page:1,notes});
  const take=r.mem.slice(0x420,0x460);
  assert.equal(String.fromCharCode(...take.slice(0,8)),"CBJQ0001");
  assert.equal(new DataView(take.buffer).getUint32(8,true),5);           // the Rhythm's generation
  assert.deepEqual([...take.slice(12,16)],[2,6,63,1|2<<1|16]);            // pattern, view mode, base, page|slot|running
  assert.deepEqual([...take.slice(16+30,16+33)],[64,96,18]);
  assert.equal(take.slice(16,64).filter(Boolean).length,3);                // one note, nothing else
  assert.deepEqual(r.mem.slice(0x460,0x4c8),polyBefore);                   // chords and gates untouched
  const image=r.mem.slice(0x400,0x400+mod.length);
  const stored=new DataView(image.buffer).getUint32(8,true);image.fill(0,8,12);
  assert.equal(crc(image),stored,"the restarted image passes the loader's CRC");
  assert.equal(r.restarts(),1);
  // test_go_cr_linked.py boots exactly this staged image in the Thumb emulator.
  if(process.argv.includes("--emit")){process.stdout.write(Buffer.from(r.mem.slice(0x400,0x400+mod.length)).toString("hex"));process.exit(0);}
}
// Stopped: no running bit, so the module waits for the next Start.
{
  const r=rhythm({running:0});
  await jacquardPort(r.input,r.output).view({slot:7,base:29,page:0});
  assert.deepEqual([...r.mem.slice(0x42c,0x430)],[2,6,29,7<<1]);
}
// Refusals stage nothing: pads held, Tracks 1-2, Buddy Grid closed.
for(const [options,job,message] of [
  [{safe:0},{slot:2,base:63,page:1},/Release the Rhythm pads/],
  [{},{slot:1,base:63,page:1},/Tracks 3–8/],
  [{open:false},{slot:2,base:63,page:1},/Open Buddy Grid/],
]){
  const r=rhythm(options);
  await assert.rejects(jacquardPort(r.input,r.output).view(job),message);
  assert.deepEqual(r.writes,[]);assert.equal(r.restarts(),0);
}
// Failed staged transfers may offer the real picker but never select an assumed pad.
for(const [fail,picker] of [["readback","confirmed"],["readback","refused"],
  ["readback","scanning"],["readback","scan-timeout"],["readback","no-card"],["readback","no-folder"],["readback","empty"],["readback","lost"],["readback","malformed"],["restart","confirmed"],["second-send","confirmed"]]){
  const r=rhythm({fail,picker});
  const message=fail==="restart"?/Rhythm declined the grid update/:fail==="second-send"?/USB send refused/:/checksum readback failed/;
  await assert.rejects(jacquardPort(r.input,r.output).view({slot:2,base:63,page:1}),error=>{
    assert.match(error.message,message);
    assert.match(error.message,["confirmed","scanning"].includes(picker)?/Select Buddy Grid to recover/:/Module recovery not confirmed/);
    return true;
  });
  assert.ok(r.writes.length);
  if(picker==="scan-timeout"){
    assert.deepEqual(r.pickerCommands[0],[6,0]);
    assert.ok(r.pickerCommands.length>2&&r.pickerCommands.length<=16);
    assert.ok(r.pickerCommands.slice(1).every(m=>m.length===2&&m[0]===6&&m[1]===127));
  }else assert.deepEqual(r.pickerCommands,picker==="scanning"?[[6,0],[6,127]]:[[6,0]],"no guessed picker pad, even on confirmed status");
  assert.equal(r.restarts(),Number(fail==="restart"));
}
// An output rejection before the first queued write must not affect the running module.
{
  const r=rhythm({fail:"first-send"});
  await assert.rejects(jacquardPort(r.input,r.output).view({slot:2,base:63,page:1}),/USB send refused/);
  assert.deepEqual(r.writes,[]);
  assert.deepEqual(r.pickerCommands,[]);
  assert.equal(r.restarts(),0);
}
console.log("Go CR stages a checked Buddy Grid view restart and refuses without writing.");
