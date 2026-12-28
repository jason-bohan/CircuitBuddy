import assert from "node:assert/strict";
import {test} from "node:test";
import {BleTraceDecoder,decodeTrace,describeEvent,traceRequest} from "../../web/dock-diagnostics.js";

const frame=(session=1,seq=0,drop=0,events=[])=>Uint8Array.from([
  240,125,70,83,54,session&127,session>>7,seq&127,seq>>7,drop&127,drop>>7,events.length,
  ...events.flatMap(({ms,kind,a,b,c})=>[
    ...Array.from({length:5},(_,i)=>Math.floor(ms/128**i)&127),
    kind,(a>>7)|((b>>7)<<1)|((c>>7)<<2),a&127,b&127,c&127
  ]),247
]);
const voices={ms:0xffffffff,kind:1,a:0xab,b:125,c:80};
const ready={ms:1600,kind:5,a:208,b:27,c:2};
test("strict wire, complete u32 clock and high-bit lane mask",()=>{
  const a=frame(31,16383,42,[voices,ready]);
  assert.deepEqual(decodeTrace(a),{session:31,frame:16383,dropped:42,events:[voices,ready]});
  assert.equal(describeEvent(voices),"RX AB 7D 50");
  assert.match(describeEvent(ready),/voices 0xD0/);
  assert.equal(decodeTrace(a.slice(0,-1)),null);
  const bad=a.slice();bad[18]=8;
  assert.equal(decodeTrace(bad),null);
  assert.equal(decodeTrace(frame(1,0,0,Array(5).fill(ready))),null);
  const overflow=a.slice();overflow[16]=16;
  assert.equal(decodeTrace(overflow),null);
});
test("actual BLE MIDI framing: timestamped statuses, pure data continuations, interleaved clock",()=>{
  const f=frame(2,5,1,[ready,voices]),seen=[];
  const d=new BleTraceDecoder(x=>seen.push(x));
  // Model the shipping encoder: every status is preceded by a timestamp;
  // continuation octets may begin right after a new notification header.
  for(let i=0;i<f.length;){
    const bytes=[0x81];let remaining=7;
    while(i<f.length && remaining>(f[i]&128?1:0)){
      if(f[i]&128){bytes.push(0x97);remaining--;}
      bytes.push(f[i++]);remaining--;
    }
    d.receive(Uint8Array.from(bytes));
    d.receive(Uint8Array.of(0x81,0x99,0xf8)); // clocks never end SysEx
  }
  assert.deepEqual(seen,[decodeTrace(f)]);
  d.receive(Uint8Array.of(0x80,0x81,0xf0,0x7d,0x46,0x53,0x36));
  d.reset(); // old connection's tail cannot complete the old trace
  d.receive(Uint8Array.of(0x80,...f.slice(5,-1),0x81,0xf7));
  assert.equal(seen.length,1);
  // Two complete frames in one notification, plus an ordinary MIDI note.
  const pack=x=>[0x88,...x.slice(0,-1),0x89,0xf7];
  d.receive(Uint8Array.from([0x80,...pack(frame(3)),0x89,0x90,60,100,...pack(frame(3,1))]));
  assert.equal(seen.length,3);
});
test("only two read-only subscription commands can be produced",()=>{
  assert.deepEqual([...traceRequest(true,129)],[129,129,240,125,70,83,3,129,247]);
  assert.equal(traceRequest(false,129)[6],4);
});
