import {test} from "node:test";
import assert from "node:assert/strict";
import {drumRecordPosition,writeDrumRecordTap,writeSampleFlipRecordTap,writeKeyboardRecordTap} from "../../web/rhythm-record-quantise.js";

const visit=(column,at,micro,end)=>({column,at,micro,end});
const a=visit(8,1,[1,1.07,1.14,1.21,1.28,1.35],1.42);
const b=visit(2,1.42,[1.42,1.45,1.48,1.51,1.54,1.57],1.60);

test("nearest step follows actual next visit, not numeric track order",()=>{
  assert.deepEqual(drumRecordPosition([a,b],1.10,true),{column:8,slot:0});
  assert.deepEqual(drumRecordPosition([a,b],1.32,true),{column:2,slot:0});
  assert.deepEqual(drumRecordPosition([a],1.32,true),{column:8,slot:0,awaitAfter:1});
  assert.deepEqual(drumRecordPosition([a,b],.95,true),{column:8,slot:0});
  assert.equal(drumRecordPosition([a,b],.74,true),undefined);
});

test("unquantised recording respects swung slot times and never spills into the next step",()=>{
  assert.deepEqual(drumRecordPosition([a,b],1.198,false),{column:8,slot:3});
  assert.deepEqual(drumRecordPosition([a,b],1.417,false),{column:8,slot:5});
  assert.deepEqual(drumRecordPosition([a,b],1.49,false),{column:2,slot:2});
});

test("overdub adds the slot without erasing earlier taps or changing neighboring parameters",()=>{
  const old={on:true,velocity:91,repeats:1,microSteps:4,gate:3,probability:6};
  assert.deepEqual(writeDrumRecordTap(old,77,4),{...old,velocity:77,microSteps:20});
  assert.deepEqual(writeDrumRecordTap(old,91,0),{...old,microSteps:5});
  assert.equal(writeDrumRecordTap(old,91,2),old);
  assert.deepEqual(writeDrumRecordTap({on:false,velocity:91,repeats:1},96,0),{on:true,velocity:96,repeats:1});
  assert.deepEqual(writeDrumRecordTap({on:false,velocity:91,repeats:1},109,4),{on:true,velocity:109,repeats:1,microSteps:16});
});

test("sample flip recording assigns one sound, preserving automation and other micro attacks",()=>{
  const old={on:true,velocity:91,repeats:1,microSteps:4,gate:3,probability:6,samplePitch:7,
    sampleSlice:{index:1,count:8},stockMacroAutomation:{0:98,1:20}};
  assert.deepEqual(writeSampleFlipRecordTap(old,77,4,5),{on:true,velocity:77,repeats:1,microSteps:20,gate:3,
    stockMacroAutomation:{0:98,1:20},sampleFlip:5});
  assert.equal(old.probability,6);
  const rest={on:false,velocity:96,repeats:1,stockMacroAutomation:{0:77}};
  assert.deepEqual(writeSampleFlipRecordTap(rest,96,2,0),{on:true,velocity:96,repeats:1,microSteps:4,
    stockMacroAutomation:{0:77},sampleFlip:0});
});

test("recording onto an automation-only rest keeps Macro and Mixer points",()=>{
 const rest={on:false,velocity:96,repeats:1,stockMacroAutomation:{0:98},stockMixerAutomation:{volume:55,pan:-20,delay:40}};
 assert.deepEqual(writeDrumRecordTap(rest,100,2),{...rest,on:true,velocity:100,microSteps:4});
});


test("live Keyboard Note keeps timing and automation while replacing stale sample overrides",()=>{
 const hit={on:true,velocity:64,repeats:1,gate:3,probability:8,sampleFlip:2,samplePitch:-5,
   stockMacroAutomation:{0:75},stockMixerAutomation:{level:42}};
 assert.deepEqual(writeKeyboardRecordTap(hit,90,4,7),{on:true,velocity:90,repeats:1,gate:3,probability:8,
   samplePitch:7,microSteps:17,stockMacroAutomation:{0:75},stockMixerAutomation:{level:42}});
 assert.deepEqual(writeKeyboardRecordTap({on:false,velocity:96,repeats:1,stockMacroAutomation:{0:75},
   stockMixerAutomation:{pan:42}},93,2,-12),{on:true,velocity:93,repeats:1,microSteps:4,samplePitch:-12,
   stockMacroAutomation:{0:75},stockMixerAutomation:{pan:42}});
});
