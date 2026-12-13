// Buddy Grid keyboard on synth slots (docs/SYNTH_PADS.md): the bridge places the Rhythm's two octaves
// below the FM-1's keys, plays them on the slot's engine, keeps note off matched and drum slots on drums.
import assert from "node:assert/strict";
import {engineSlots} from "../web/engine-slots.js";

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
