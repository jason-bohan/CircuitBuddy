import assert from "node:assert/strict";
import {AudioRig} from "../../web/audio.js";

function param() {
  return {
    value:0, events:[],
    setValueAtTime(value, at) { this.events.push(["value",value,at]); },
    setTargetAtTime(value, at, smooth) { this.events.push(["target",value,at,smooth]); },
  };
}

function node(type) {
  return {
    type, target:null,
    connect(to) { this.target = to; return to; },
    disconnect() { this.target = null; },
  };
}

const sources = [];
const rig = new AudioRig();
rig.ctx = {
  currentTime:1,
  createBufferSource() {
    const src={...node("voice"), playbackRate:param(), start(...args){ this.started=args; }};
    sources.push(src);
    return src;
  },
  createGain:() => ({...node("gain"), gain:param()}),
  createStereoPanner:() => ({...node("pan"), pan:param()}),
  createBiquadFilter:() => ({...node("filter"), frequency:param(), Q:param()}),
  createWaveShaper:() => node("drive"),
};
rig.filter = node("master");
rig.drums = [{duration:.5}];
const m = [64,0,127,64,0,0,127,0];
const tap = src => src.target.target.target.target.target;

rig.setRhythmMix(1,{volume:30,pan:.6}); // saved settings can be applied before each bus makes audio
rig.drum(0,127,1,m,0);
rig.drum(0,127,2,m,1);
rig.drum(0,127,3,m);
const [first,second,preview] = sources;
assert.equal(first.buffer, second.buffer, "could be two lanes playing the same sample");
assert.deepEqual(second.started,[2,0,.5]);
const bus0=tap(first),bus1=tap(second),legacy=tap(preview);
assert.notEqual(bus0,bus1,"independent lane input nodes");
assert.equal(legacy,rig.filter,"legacy auditions keep direct output");
assert.equal(bus0.gain.value,Math.SQRT2);
assert.equal(bus0.target.pan.value,0);
assert.equal(bus1.gain.value,.3*Math.SQRT2);
assert.equal(bus1.target.pan.value,.6);
assert.equal(bus0.target.target,rig.filter);
assert.equal(bus1.target.target,rig.filter);
assert.deepEqual(bus1.gain.events,[], "no startup ramp from a wrong default");

rig.ctx.currentTime=2;
rig.setRhythmMix(1,{volume:0});
rig.setRhythmMix(1,{pan:-1});
assert.deepEqual(bus1.gain.events,[["target",0,2,.012]],"smooth only the changed lane fader");
assert.deepEqual(bus1.target.pan.events,[["target",-1,2,.012]]);
assert.deepEqual(bus0.gain.events,[],"another track sharing the sample stays unchanged");
assert.deepEqual(bus0.target.pan.events,[]);
rig.setRhythmMix(1,{pan:-1});
assert.equal(bus1.target.pan.events.length,1,"don't schedule a duplicate ramp");
rig.drum(0,127,4,m,1);
assert.equal(tap(sources[3]),bus1,"multiple and already-playing voices share that lane");

for (const lane of [-1,8,undefined,1.5]) assert.throws(()=>rig.setRhythmMix(lane,{}),RangeError);
assert.throws(()=>rig.setRhythmMix(7,{volume:128}),RangeError);
assert.throws(()=>rig.setRhythmMix(7,{pan:NaN}),RangeError);
assert.throws(()=>rig.setRhythmMix(1,{volume:12,pan:2}),RangeError);
assert.equal(bus1.gain.events.length,1,"invalid pan must not partially apply volume");
assert.throws(()=>rig.drum(0,127,5,m,9),RangeError);
assert.equal(sources.length,4,"invalid lane never starts or alters the source");
for (const src of sources) src.onended();
assert.equal(rig.scheduled.size,0);
console.log("Rhythm mixer preserves preview, isolates lanes by slot, and smooths updates.");
