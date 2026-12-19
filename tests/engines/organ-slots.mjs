import assert from "node:assert/strict";
import {engineSlots, validateSlots} from "../../web/engine-slots.js";
const memory=new Map(), sent=[];
const options={storage:{getItem:k=>memory.get(k),setItem:(k,v)=>memory.set(k,v)},
  kit:{binding:()=>({pack:6,project:5})},fm:{send:m=>sent.push(m)},report:()=>{}};
const header=[240,125,67,66];
let rack=engineSlots(options);
rack.project();
rack.receiveCR([175,119,11]); // focus track 4
rack.receiveFM([...header,66,3,7,247]);
assert.deepEqual(rack.snapshot()[3].patch,[1,0]);
rack.receiveFM([...header,97,3,3,98,247]);
rack.receiveFM([...header,97,3,4,98,247]);
assert(rack.receiveCR([179,22,82]));
assert.deepEqual(sent.at(-1),[...header,98,3,3,82,247]);
rack.receiveCR([175,111,60]);
assert.deepEqual(sent.at(-1),[...header,98,3,3,78,247]);
assert(rack.receiveFM([...header,99,1,247]));
assert(rack.receiveCR([176,22,127]));
assert.deepEqual(sent.at(-1),[...header,100,127,247]);
rack.receiveCR([175,111,68]);
assert.deepEqual(sent.at(-1),[...header,101,68,247]);
assert.deepEqual(rack.snapshot()[3].patch,[3,78]);
rack.receiveFM([...header,99,0,247]);
rack.receiveCR([176,22,98]);
rack.receiveCR([164,0,100]);
assert.deepEqual(sent.at(-1),[153,60,100]);
rack.receiveCR([164,0,0]);
const saved=rack.snapshot();
validateSlots(saved);
assert.deepEqual(saved[3].patch,[3,98]);
rack.stop();sent.length=0;rack=engineSlots(options);rack.project();
assert.deepEqual(rack.snapshot()[3],saved[3]);
assert(sent.some(m=>m.join()===[...header,98,3,3,98,247].join()));
rack.stop();
console.log("Organ bridge: assign, edit, play and reload a track with its registration and rotor.");

// Drive the same Record gesture and both MIDI inputs as the physical split.
let length="fixed";
const messages=[],played=[],modes=[];
memory.clear();
const loop=engineSlots({...options,fm:{send:m=>played.push(m)},
  lengthMode:()=>length,onMode:m=>modes.push(m),report:m=>messages.push(m)});
loop.project();
loop.receiveCR([175,119,12]);loop.receiveFM([...header,66,4,7,247]);
const pulse=n=>{for(let i=0;i<n;i++)loop.receiveCR([248]);};
const rec=()=>loop.receiveCR([175,109,1]);
const key=(pitch,on)=>loop.receiveFM([on?158:142,pitch,on?96:0]);
loop.receiveCR([250]);pulse(1);rec();
loop.receiveCR([165,24,88]);for(const p of [53,57,60])key(p,true);
pulse(5);loop.receiveCR([165,24,0]);for(const p of [53,57,60])key(p,false);
length="grow"; // A change while recording takes effect on the next punch.
played.length=0;pulse(91);
assert.deepEqual(played.filter(m=>m[0]===154 && m[2]>0).map(m=>m[1]).sort((a,b)=>a-b),[29,53,57,60]);
assert.equal(loop.snapshot()[4].phrase.bars,1);
pulse(95);key(65,true);pulse(4);key(65,false);
const phrase=loop.snapshot()[4].phrase;
assert.equal(phrase.bars,1);
assert.equal(phrase.notes[16],undefined);
// Step zero is already a four-note chord; use a free column to check a held gate across the boundary.
pulse(87);key(67,true);pulse(11);key(67,false);
assert.equal(loop.snapshot()[4].phrase.notes[15].gate,11);
loop.receiveCR([252]);
assert.match(messages.at(-1),/take saved/);
const other=loop.snapshot().filter((s,i)=>i!==4);
length="fixed";loop.mode("replace");assert.equal(modes.at(-1),"replace");
loop.receiveCR([250]);pulse(1);rec();key(62,true);pulse(3);key(62,false);rec();
assert.equal(loop.snapshot()[4].phrase.notes[0].pitch,62);
assert.deepEqual(loop.snapshot()[4].phrase.chords[0],undefined);
assert.deepEqual(loop.snapshot().filter((s,i)=>i!==4),other);
// Play and release just before the downbeat. Quantization must not double the live note.
loop.mode("overdub");rec();pulse(91);key(69,true);pulse(1);key(69,false);
played.length=0;pulse(1);
assert(loop.snapshot()[4].phrase.chords[0].some(n=>n.pitch===69));
assert(!played.some(m=>m[0]===154 && m[1]===69 && m[2]>0));
pulse(96);
assert.equal(played.filter(m=>m[0]===154 && m[1]===69 && m[2]>0).length,1);
rec();
length="grow";loop.mode("overdub");rec();key(55,true);pulse(105);key(55,false);rec();
assert.equal(loop.snapshot()[4].phrase.bars,2);
loop.stop();
console.log("Organ split: fixed overdub and replace, wrapped gate, next-lap playback and growing take passed.");
