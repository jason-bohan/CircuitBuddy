import assert from 'node:assert/strict';
import {
    acceptNativeBassArpChord,
    createArpSession,
    decodeArpReply,
    encodeArpSet,
    encodeArpStatus,
    shouldOpenNativeBassArp,
} from '../../web/rhythm-native-arp.js';

const callbacks=new Set(), tx=[];
const s=createArpSession({send:(p,b)=>tx.push([p,b]),setTimer:f=>(callbacks.add(f),f),clearTimer:f=>callbacks.delete(f)});
const port={}, port2={}, c={}, d={}, k={flags:3,mode:4,rate:5,octaves:2,gate:3};
const frame=(sub,status=1,block=0,record=1)=>[240,0,32,41,0,96,17,sub,status,block,record,3,4,5,2,3,6,3,64,127,247];
assert(s.reconnect(port));
assert((await s.request(port,c,'status')).kind==='context-lost');
s.setContext(port,c); assert(tx.length===0);
assert((await s.request(port,c,'set',k)).kind==='fresh-status-required');
let p=s.request(port,c,'status'); assert(tx.length===1);
assert((await s.request(port,c,'set',k)).kind==='in-flight');
assert(!s.accept(port2,c,frame(0)) && !s.accept(port,d,frame(0)) && !s.accept(port,c,frame(1)));
assert(s.accept(port,c,frame(0)) && (await p).reply.played===448);
p=s.request(port,c,'set',k);
assert(s.accept(port,c,frame(1,2)) && (await p).reply.status==='BUSY');
assert(tx.length===2 && (await s.request(port,c,'set',k)).kind==='fresh-status-required');
p=s.request(port,c,'status'); s.accept(port,c,frame(0,1,4,2)); await p;
assert((await s.request(port,c,'set',k)).kind==='not-writable');
p=s.request(port,c,'status'); [...callbacks][0]();
assert((await p).kind==='timeout' && !s.accept(port,c,frame(0)));
assert(!s.reconnect(port) && (await s.request(port,c,'status')).kind==='quarantined');
assert(s.reconnect(port2) && !s.reconnect(port));
assert((await s.request(port2,c,'status')).kind==='context-lost');
s.setContext(port2,c);
p=s.request(port2,c,'status'); assert(!s.accept(port,c,frame(0))); s.setContext(port2,d);
assert((await p).kind==='context-lost' && !s.accept(port2,d,frame(0)));
assert((await s.request(port2,d,'status')).kind==='quarantined');
assert(tx.length===5);
assert.deepEqual([...encodeArpStatus()], [240,0,32,41,0,96,17,0,247]);
assert.deepEqual([...encodeArpSet(k)], [240,0,32,41,0,96,17,1,3,4,5,2,3,247]);
assert.deepEqual(decodeArpReply(Uint8Array.from(frame(1)),1),
    {sub:1,status:'OK',block:'OK',record:'VALID',config:k,held:6,played:448,notTaken:127});
for (const [i,v] of [[0,17],[2,33],[5,0],[6,16],[7,2],[8,4],[9,8],[10,3],
    [11,4],[12,5],[13,6],[14,3],[15,4],[17,128],[19,NaN],[20,0]]) {
    const malformed=frame(1);
    malformed[i]=v;
    assert.equal(decodeArpReply(malformed),null, 'malformed byte '+i);
}
assert.equal(decodeArpReply(frame(1).slice(0,-1)),null);
assert.equal(decodeArpReply([...frame(1),0]),null);
assert.equal(decodeArpReply(frame(1),0),null);
for (const [code,label] of [[0,'REFUSED'],[2,'BUSY'],[3,'READONLY']]) {
    assert.equal(decodeArpReply(frame(1,code),1).status,label);
}
for (const config of [{...k,rate:6},{...k,flags:'3'},{...k,gate:undefined}]) {
    assert.throws(()=>encodeArpSet(config),RangeError);
}

// Expired status cannot back up a new write, and a fresh EMPTY block can initialize
// from an explicit, complete UI edit, never just by opening the route.
let clock=0;
const sent=[];
const f=createArpSession({send:(port,packet)=>sent.push(packet),now:()=>clock});
const physical={};
assert(f.reconnect(physical));
f.setContext(physical,c);
let status=f.request(physical,c,'status');
assert(f.accept(physical,c,frame(0,1,1,0)));
await status;
clock=2001;
assert.equal((await f.request(physical,c,'set',k)).kind,'fresh-status-required');
assert.equal(sent.length,1);
status=f.request(physical,c,'status');
f.accept(physical,c,frame(0,1,1,0));
await status;
const edit=f.request(physical,c,'set',k);
assert(f.accept(physical,c,frame(1)));
assert.equal((await edit).reply.status,'OK');
assert.equal(sent.length,3);
// An abandoned write may already have reached the unit; do not borrow the
// reply or send a corrective/default write into the replacement project.
const pendingStatus=f.request(physical,c,'status');
f.accept(physical,c,frame(0));
await pendingStatus;
const abandoned=f.request(physical,c,'set',k);
f.setContext(physical,d);
assert.equal((await abandoned).kind,'context-lost');
assert(!f.accept(physical,d,frame(1)));
assert.equal((await f.request(physical,d,'status')).kind,'quarantined');
assert.equal(sent.length,5);

const failure=createArpSession({send:()=>{throw Error('offline');}});
const failingPort={};
assert(failure.reconnect(failingPort));
failure.setContext(failingPort,c);
assert.equal((await failure.request(failingPort,c,'status')).kind,'send-failed');
assert.equal((await failure.request(failingPort,c,'status')).kind,'quarantined');

// Context change invalidates any cached status snapshot and rejects stale focus tokens.
const stalePort={};
const staleSession=createArpSession({send:()=>{}});
assert(staleSession.reconnect(stalePort));
staleSession.setContext(stalePort,c);
const fresh=staleSession.request(stalePort,c,'status');
assert(staleSession.accept(stalePort,c,frame(0)));
await fresh;
staleSession.setContext(stalePort,d);
assert.equal((await staleSession.request(stalePort,c,'set',k)).kind,'context-lost');
assert.equal((await staleSession.request(stalePort,d,'set',k)).kind,'fresh-status-required');
assert.equal((await staleSession.request(stalePort,d,'unknown')).kind,'invalid-operation');

// BDY-02: Mixer + Note opens Bass ARP only for matching Bass focus, never for
// stale focus, unsupported/empty slots, or independent Mixer + number / plain gestures.
assert.equal(shouldOpenNativeBassArp({slot:1,focusedSlot:1,focusedEngine:'Bass'}),true);
assert.equal(acceptNativeBassArpChord(0x015caf,{focusedSlot:1,focusedEngine:'Bass'}),true);
for (const focus of [
    {focusedSlot:0,focusedEngine:'Bass'},
    {focusedSlot:null,focusedEngine:'Bass'},
    {focusedSlot:undefined,focusedEngine:'Bass'},
    {focusedSlot:1,focusedEngine:'Drums'},
    {focusedSlot:1,focusedEngine:'WTS'},
    {focusedSlot:1,focusedEngine:'Organ'},
    {focusedSlot:1,focusedEngine:'Rings'},
    {focusedSlot:1,focusedEngine:'Buddy Play'},
    {focusedSlot:1,focusedEngine:'Resample'},
    {focusedSlot:1,focusedEngine:null},
    {focusedSlot:1,focusedEngine:undefined},
]) {
    assert.equal(shouldOpenNativeBassArp({slot:1,...focus}),false);
    assert.equal(acceptNativeBassArpChord(0x015caf,focus),false);
}
for (const slot of [-1, 8, '1', null, undefined]) {
    assert.equal(shouldOpenNativeBassArp({slot,focusedSlot:slot,focusedEngine:'Bass'}),false);
}
for (const word of [0x015eaf, 0x1c5eaf, 0x015faf, 0x0977af, 0x0168ad, NaN, null]) {
    assert.equal(acceptNativeBassArpChord(word,{focusedSlot:1,focusedEngine:'Bass'}),false);
}
console.log('Track 8 ARP codec and session checks passed');
