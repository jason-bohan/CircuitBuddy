// Buddy Grid keyboard on synth slots (docs/SYNTH_PADS.md): the bridge places the Rhythm's two octaves
// below the FM-1's keys, plays them on the slot's engine, keeps note off matched and drum slots on drums.
import assert from "node:assert/strict";
import {splitKeyboard} from "../../web/split-keyboard.js";
import {engineSlots} from "../../web/engine-slots.js";

const saved=new Map(),sent=[],drums=[];
const storage={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)};
const kit={binding:()=>({pack:7,project:5}),drumNote:(p,v)=>drums.push([p,v]),showKit:()=>{}};
const rack=engineSlots({storage,kit,fm:{send:m=>sent.push(m)},report:()=>{}});
rack.project();
rack.receiveCR([175,119,11]);                                   // Buddy Grid selects slot 4
rack.receiveFM([240,125,67,66,66,3,6,247]);                     // FM engine on it
const notes=()=>sent.filter(m=>(m[0]&0xe0)===0x80);

// FM-1 at its default octave 2: lowest key 53, so the Rhythm's lower C is 29.
rack.receiveCR([165,24,100]);
assert.deepEqual(notes().at(-1),[153,29,100]);                  // channel 9 = track 4, as the FM-1 keys
rack.receiveCR([165,24,0]);
assert.deepEqual(notes().at(-1),[137,29,0]);

// The FM-1 reports octave 3: the split moves with it.
assert(rack.receiveFM([240,125,67,66,88,3,247]));
rack.receiveCR([165,24+12+7,90]);                               // upper octave G
assert.deepEqual(notes().at(-1),[153,41+12+7,90]);
// Octave changes while the key is held: note off still releases the pitch that started.
rack.receiveFM([240,125,67,66,88,1,247]);
rack.receiveCR([165,24+12+7,0]);
assert.deepEqual(notes().at(-1),[137,60,0]);

// Octave 0 clamps the bottom at the FM-1's range (29).
rack.receiveFM([240,125,67,66,88,0,247]);
rack.receiveCR([165,24,80]);assert.deepEqual(notes().at(-1),[153,29,80]);rack.receiveCR([165,24,0]);
assert(!rack.receiveFM([240,125,67,66,88,5,247]));              // octave 5 does not exist

// A held key is released when Buddy Grid leaves the slot.
rack.receiveFM([240,125,67,66,88,2,247]);
rack.receiveCR([165,30,70]);
rack.receiveCR([175,119,12]);
assert.deepEqual(notes().at(-1),[137,35,0]);

// A drum kit on a synth slot keeps playing drums from the keyboard.
rack.receiveFM([240,125,67,66,66,4,1,247]);
rack.receiveCR([165,26,64]);
assert.deepEqual(drums.at(-1),[2,64]);
rack.stop();
console.log("Synth pads: split below the FM-1, octave follow, matched note off, release on leave, drum slots passed.");

const out=[], captured=[];
const replayed=[];
const keyboard=splitKeyboard(m=>out.push(m),m=>captured.push(m),m=>{replayed.push(m);keyboard.receive(m);});
const frame=(slot,type)=>Array.from({length:8},(_,i)=>i===slot?[type,1,2]:[0,0,0]).flat();
keyboard.rack(frame(1,2));
assert.deepEqual(out.pop(),[240,125,67,66,102,1,247]);
for (const octave of [2,3,4]) {
  keyboard.octaveReport([240,125,67,66,88,octave,247]);
  const pitches=[];
  for (let pad=24;pad<=48;pad++) {
    assert(keyboard.receive([165,pad,100]));
    pitches.push(out.at(-1)[1]);
    keyboard.receive([165,pad,0]);
    assert.deepEqual(out.at(-1),[142,pitches.at(-1),0]);
  }
  const fmLow=29+12*octave;
  assert.deepEqual(pitches,Array.from({length:25},(_,i)=>fmLow-24+i));
}
keyboard.receive([165,24,90]);
keyboard.octaveReport([240,125,67,66,88,3,247]);
keyboard.rack(frame(4,7));
assert.deepEqual(out.at(-1),[142,53,0]);
assert.deepEqual(captured.at(-1),[142,53,0]);
for(const type of [2,4,5,6,7]){
  keyboard.rack(frame(4,type));
  for(const [value,operation] of [[63,2],[65,3]]){
    assert(keyboard.receive([165,127,value]));
    assert.deepEqual(out.at(-1),[240,125,67,66,102,operation,247]);
    keyboard.acknowledged([240,125,67,66,102,4,247]);
  }
  assert.equal(keyboard.receive([165,24,90]),false);
}
keyboard.rack(frame(0,1));
assert.deepEqual(out.at(-1),[240,125,67,66,102,0,247]);
const count=out.length;keyboard.receive([165,127,65]);assert.equal(out.length,count);

keyboard.rack(frame(1,2));
keyboard.receive([165,127,65]);
keyboard.receive([165,24,91]);
keyboard.receive([165,24,0]);
assert.deepEqual(replayed,[]);
keyboard.octaveReport([240,125,67,66,88,4,247]);
keyboard.acknowledged([240,125,67,66,102,4,247]);
assert.deepEqual(captured.slice(-2),[[158,53,91],[142,53,0]]);
