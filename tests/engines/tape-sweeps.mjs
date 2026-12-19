import assert from "node:assert/strict";
import {Tape} from "../../web/tape-dsp.js";
import {shapes} from "../../web/vendor/loom-shapes.js";
import {defaultScan, framePosition} from "../../web/jacquard.js";

// Hold a middle C using the emulator's phase-aligned WTS frames at its default Scan.
function heldWts(rate, frames) {
  const position=framePosition(defaultScan), index=Math.floor(position), blend=position-index;
  const cycle=Float32Array.from(shapes[index],(sample,i)=>
    .22*(sample*(1-blend)+shapes[index+1][i]*blend)/127);
  return Float32Array.from({length:frames},(_,i)=>{
    const phase=i*(440*2**(-9/12))*cycle.length/rate;
    const base=Math.floor(phase), frac=phase-base;
    return cycle[base%cycle.length]*(1-frac)+cycle[(base+1)%cycle.length]*frac;
  });
}

for(const rate of [44100,48000,96000]){
  const onset=Math.round(.17*rate/128)*128;
  const frames=onset+Math.ceil(.22*rate);
  const input=heldWts(rate,frames);
  const initial={drive:0,wow:0,flutter:0,mix:1};
  function render(before,after) {
    const tape=new Tape(rate), out=[new Float32Array(frames),new Float32Array(frames)];
    for(let i=0;i<frames;i+=128){
      const block=input.subarray(i,i+128);
      tape.process([block,block],out.map(line=>line.subarray(i,i+128)),i<onset?before:after);
    }
    return out;
  }
  const reference=render(initial,initial);
  function peakDifference(a,b,start,end) {
    let peak=0;
    for(let c=0;c<2;c++) for(let i=start;i<end;i++) peak=Math.max(peak,Math.abs(a[c][i]-b[c][i]));
    return peak;
  }
  // Peak deviation from the uninterrupted held note in the first half-millisecond.
  // A single 12 ms pole measured .0013, .022 and .0055 for drive/wow/flutter.
  const onsetLimit={drive:.0001,wow:.002,flutter:.0005};
  for(const key of Object.keys(onsetLimit)){
    const target={...initial,[key]:1};
    const stepped=render(initial,target), settled=render(target,target);
    const early=peakDifference(reference,stepped,onset,onset+Math.round(rate*.0005));
    const late=peakDifference(stepped,settled,frames-Math.round(rate*.01),frames);
    console.log(rate,key,"step onset (0.5 ms)",early.toFixed(7),"settled error",late.toFixed(7));
    assert.ok(early<onsetLimit[key],`${key} moved too abruptly at ${rate} Hz`);
    assert.equal(peakDifference(reference,stepped,0,onset),0);
    assert.ok(peakDifference(reference,stepped,onset,frames)>.02);
    assert.ok(late<.00001);
  }
  const bypass=render({...initial,mix:0},{drive:1,wow:1,flutter:1,mix:0});
  assert.deepEqual(bypass,[input,input]);
}
