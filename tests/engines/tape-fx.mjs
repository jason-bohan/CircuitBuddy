import assert from "node:assert/strict";
import {Tape} from "../../web/tape-dsp.js";

for (const rate of [44100,48000,96000]) {
  const input=Float32Array.from({length:rate},(_,i)=>.48*Math.sin(2*Math.PI*220*i/rate));
  const render=params=>{
    const out=[new Float32Array(rate),new Float32Array(rate)];
    new Tape(rate).process([input,input],out,params);
    return out;
  };
  const maxDelta=(a,b)=>a.reduce((d,v,i)=>Math.max(d,Math.abs(v-b[i])),0);
  assert.deepEqual(render({drive:1,wow:1,flutter:1,mix:0}),[input,input]);
  const [neutral]=render({drive:0,wow:0,flutter:0,mix:1});
  const [drive]=render({drive:1,wow:0,flutter:0,mix:1});
  const [wow,wowRight]=render({drive:0,wow:1,flutter:0,mix:1});
  const [flutter,flutterRight]=render({drive:0,wow:0,flutter:1,mix:1});
  assert.ok(maxDelta(neutral,drive)>.1,"drive must change the waveform");
  assert.ok(maxDelta(neutral,wow)>.1,"wow must move tape timing");
  assert.deepEqual(wow,wowRight,"wow moves both channels together");
  assert.ok(maxDelta(flutter,flutterRight)>.05,"flutter must not collapse stereo motion");
  assert.ok(maxDelta(neutral,flutter)>.05,"flutter must change the waveform");
  const wet=render({drive:1,wow:1,flutter:1,mix:1});
  const halfway=render({drive:1,wow:1,flutter:1,mix:.5});
  for(let ch=0;ch<2;ch++) for(let i=0;i<rate;i++){
    assert.ok(Number.isFinite(wet[ch][i])&&Math.abs(wet[ch][i])<=1);
    assert.ok(Math.abs(halfway[ch][i]-((wet[ch][i]+input[i])*.5))<1e-6);
  }
  const inBlock=[input.subarray(0,128),input.subarray(128,256)];
  const noLeak=[new Float32Array(2048),new Float32Array(2048)];
  new Tape(rate).process([inBlock[0],new Float32Array(128)],noLeak,{drive:.5,wow:.5,flutter:.5,mix:1});
  assert.ok(noLeak[1].every(v=>v===0),"right channel must not receive left audio");
}
console.log("Tape FX: dry null, drive, separate wow/flutter, stereo isolation and Mix at 44.1/48/96 kHz");
