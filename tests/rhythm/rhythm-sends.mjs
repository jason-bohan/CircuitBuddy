import assert from "node:assert/strict";
import {AudioRig} from "../../web/audio.js";

const mathSeed = type => ({
  type, edges:[],
  connect(next) { this.edges.push(next); return next; },
  disconnect() { this.edges.length=0; },
});
const param = () => ({
  value:0, events:[],
  setValueAtTime(value, at) { this.events.push([value, at]); },
  setTargetAtTime(value, at, smooth) { this.events.push([value, at, smooth]); },
});
function offlineGraph() {
  const by = type => ({...mathSeed(type), gain:param(), pan:param(), Q:{}, frequency:{}, delayTime:param()});
  const newVoice = () => ({...by("source"), playbackRate:{}, start() {}});
  const voices=[], delays=[], rooms=[];
  const rig = new AudioRig();
  rig.ctx = {
    currentTime:1, sampleRate:48000,
    createBuffer(channels,n,sampleRate) {
      const values=Array.from({length:channels},()=>new Float32Array(n));
      return {duration:n/sampleRate,getChannelData(ch){return values[ch];}};
    },
    createBufferSource() {const n=newVoice();voices.push(n);return n;},
    createGain:()=>by("gain"),createStereoPanner:()=>by("pan"),createChannelMerger:()=>by("merger"),
    createBiquadFilter:()=>by("filter"),createWaveShaper:()=>by("drive"),
    createDelay(maximum){const n={...by("delay"),maximum};delays.push(n);return n;},
    createConvolver(){const n=by("room");rooms.push(n);return n;},
  };
  rig.filter=mathSeed("master-filter");
  rig.drums=[{duration:.5}];
  return {rig,voices,delays,rooms};
}

const {rig,voices,delays,rooms}=offlineGraph();
const sample=[64,0,127,64,0,0,127,0];
const chain=(src,n)=>n ? chain(src.edges[0],n-1) : src;
const audition=lane=>{rig.drum(0,127,2,sample,lane);return chain(voices.at(-1),5);};

rig.tempo(120);
rig.setRhythmSends(7,{delay:127,reverb:126});
assert.equal(audition(undefined),rig.filter,"four-argument preview ignores lane sends");
const dryLane=audition(0), dryPanner=dryLane.edges[0];
assert.deepEqual(dryPanner.edges,[rig.filter],"unset lane only connects to dry master");
assert.equal(delays.length+rooms.length,0,"no audio nodes for unset or unloaded sends");
const lane7=audition(7), panner7=lane7.edges[0];
const [dry, sendDelay, sendRoom]=panner7.edges;
assert.equal(dry,rig.filter,"dry output and wet taps both leave the lane panner");
assert.equal(sendDelay.gain.value,1);
assert.equal(sendRoom.gain.value,126/127);
assert.equal(delays.length,1);
assert.equal(rooms.length,1);
const [delay]=delays, [room]=rooms;
assert(delay.maximum>=2.7,"delay capacity covers dotted quarter swung at 40 BPM");
assert.equal(delay.delayTime.value,.25,"eighth-note at 120 BPM");
const delayInput=sendDelay.edges[0];
assert.equal(delayInput.edges[0],delay,"stable return input connects to the current delay graph");
assert.equal(sendRoom.edges[0],room);
assert.equal(room.normalize,false);
const damping=delay.edges.find(node=>node.type==="lowpass"),delayWet=delay.edges.find(node=>node.type==="gain");
const [feedback]=damping.edges;
assert(feedback.gain.value>0 && feedback.gain.value<.4,"bounded feedback");
assert.deepEqual(feedback.edges,[delay]);
assert.deepEqual(delayWet.edges,[rig.filter],"delay return reaches existing master");
assert.deepEqual(room.edges[0].edges,[rig.filter],"reverb return reaches existing master");
assert.equal(room.buffer.duration,.36);
for (let i=0;i<2;i++) {
  assert(room.buffer.getChannelData(i).slice(0,560).every(v=>v===0),"room has no direct impulse at t=0");
  assert(room.buffer.getChannelData(i).some(v=>v>0.1),"room has early reflections");
}
assert.notDeepEqual(room.buffer.getChannelData(0),room.buffer.getChannelData(1),"independent stereo room impulses");

rig.setRhythmSends(0,{reverb:88});
rig.setRhythmSends(0,{delay:55});
const room0=dryPanner.edges[1],delay0=dryPanner.edges[2];
assert.equal(room0.gain.value,0,"first live turn ramps from dry");
assert.deepEqual(room0.gain.events,[[88/127,1,.012]]);
assert.deepEqual(delay0.gain.events,[[55/127,1,.012]]);
assert.equal(room0.edges[0],room);
assert.equal(delay0.edges[0],delayInput);
assert.equal(rooms.length+delays.length,2,"all lanes share just one return of each type");
assert.deepEqual(sendDelay.gain.events,[]);
assert.deepEqual(sendRoom.gain.events,[],"other lane playing identical sample unaffected");
rig.setRhythmSends(0,{delay:0});
assert.deepEqual(delay0.gain.events.at(-1),[0,1,.012]);
assert.equal(room0.gain.events.length,1,"turning off delay does not touch reverb on the same lane");
assert.throws(()=>rig.setRhythmSends(0,{delay:55,reverb:128}),RangeError);
assert.equal(delay0.gain.events.length,2,"no partial change on invalid state");
assert.throws(()=>rig.setRhythmSends(8,{delay:1}),RangeError);

rig.tempo(60);
rig.tempo(0);
rig.tempo(999);
rig.tempo(NaN);
assert.deepEqual(delay.delayTime.events,[[.5,1,.012],[.75,1,.012],[.125,1,.012]],"credible bounded tempo controls");

// Preset switching rebuilds only the delay graph, not lane taps or Reverb.
rig.setRhythmDelayPreset(7);
assert.equal(sendDelay.edges[0],delayInput);
assert.equal(delay0.edges[0],delayInput);
assert.equal(sendRoom.edges[0],room);
assert.equal(rooms.length,1);
assert.equal(delay.edges.length,0,"old echo/feedback disconnected");
const newDelays=delays.slice(-2);
assert(newDelays.every(node=>node.delayTime.value===.0625),"two 16th ping-pong nodes at 240 BPM");
assert.equal(delayInput.edges[0].edges[0],newDelays[0]);
const feedback0=newDelays[0].edges.find(node=>node.type==="lowpass").edges[0];
const feedback1=newDelays[1].edges.find(node=>node.type==="lowpass").edges[0];
assert.equal(feedback0.edges[0],newDelays[1]);
assert.equal(feedback1.edges[0],newDelays[0]);

// A performance preview uses its own temporary lane path, retaining the
// original routes and sharing the stable returns. Ended voices release taps.
rig.setRhythmMix(7,{volume:65,pan:.3});
rig.stockSampleTuning=()=>true;
const preview=rig.drum(0,127,2,sample,7,{previewMix:{volume:20,pan:-1,delay:40,reverb:0}});
const previewGain=chain(preview,5),previewPanner=previewGain.edges[0];
assert.notEqual(previewGain,lane7);
assert.equal(previewGain.gain.value,.2*Math.SQRT2);
assert.equal(previewPanner.pan.value,-1);
assert.equal(previewPanner.edges[0],rig.filter);
const tap=previewPanner.edges[1];
assert.equal(tap.gain.value,40/127);
assert.equal(tap.edges[0],delayInput);
assert.deepEqual(panner7.edges,[dry,sendDelay,sendRoom]);
preview.onended();
assert.deepEqual(previewGain.edges,[]);
assert.deepEqual(previewPanner.edges,[]);
assert.deepEqual(tap.edges,[]);
assert.deepEqual(panner7.edges,[dry,sendDelay,sendRoom]);

const next=offlineGraph();
next.rig.setRhythmSends(4,{reverb:1});
next.rig.drum(0,127,2,sample,4);
assert.deepEqual(next.rooms[0].buffer.getChannelData(0),room.buffer.getChannelData(0),"reproducible room output");
console.log("Independent stereo sends, bounded echo, room, and dry/master graph passed.");
