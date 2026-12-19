import assert from "node:assert/strict";
import {applyOrganNotes, chorusSweep, drawbarDisplay, keyboardDisplay, updateDrawbarDisplay} from "../../web/organ-panel.js";
import {chorusModulation} from "../../web/chorus.js";

assert.equal((drawbarDisplay(1).match(/>\d\/8</g)??[]).join(""),">4/8<>8/8<>5/8<>0/8<>0/8<");
assert.notEqual(drawbarDisplay(1),drawbarDisplay(3));
const caps=Array.from({length:5},()=>({style:{}})),labels=caps.map(()=>({textContent:""}));
updateDrawbarDisplay({querySelectorAll:selector=>selector==="[data-drawbar-cap]"?caps:labels},3);
assert.deepEqual(labels.map(l=>l.textContent),["6/8","8/8","7/8","6/8","5/8"]);
assert.equal(caps[2].style.transform,"translateY(-77px)");
const seq=new Map();
applyOrganNotes(seq,[{type:"on",id:10,note:53},{type:"on",id:11,note:60},{type:"rotor",speed:120}]);
applyOrganNotes(seq,[{type:"off",id:10}]);
const state=keyboardDisplay([58,...seq.values(),60]);
assert.equal(state.label,"A♯3 C4","include black keys, deduplicate live and sequenced notes");
assert.match(state.svg,/data-pitch="58"[^>]+fill="#c9e595"/);
assert.doesNotMatch(state.svg,/data-pitch="53"[^>]+fill="#c9e595"/);
assert.equal(keyboardDisplay([]).label,"NO KEYS");

const bypass=chorusSweep(0,false),medium=chorusSweep(1,true),fast=chorusSweep(2,true);
assert.equal(bypass.paths[0],bypass.paths[1]);
assert.match(bypass.paths[0],/^M49\.00 176\.00/);
assert.equal(medium.seconds,3);
assert.equal(fast.seconds,1);
assert.ok(chorusModulation[2].depth<chorusModulation[1].depth);
assert.notEqual(medium.paths[0],medium.paths[1],"L/R sweep in opposite directions");
assert.notEqual(medium.paths[0],fast.paths[0]);
console.log("Organ screen: registration levels, live/sequence key ownership, and chorus sweep pass.");
