import assert from "node:assert/strict";
import { AudioRig } from "../../web/audio.js";

function audition(slope, { tune = 64, start = 0, length = 127, velocity = 127 } = {}) {
  const gain = [];
  const calls = [];
  const node = () => ({frequency: {}, Q: {}, connect() {}, disconnect() {}});
  const source = {...node(), playbackRate: {}, start: (...args) => calls.push(args)};
  const rig = new AudioRig();
  rig.ctx = {
    createBufferSource: () => source,
    createBiquadFilter: node,
    createWaveShaper: node,
    createGain: () => ({
      ...node(),
      gain: {
        setValueAtTime: (...args) => gain.push(["set", ...args]),
        linearRampToValueAtTime: (...args) => gain.push(["linear", ...args]),
        exponentialRampToValueAtTime: (...args) => gain.push(["exponential", ...args]),
      },
    }),
  };
  rig.filter = node();
  rig.drums = [{ duration: .5 }, { duration: 1 }];
  rig.drum(0, velocity, 1, [tune, start, length, slope, 0, 0, 127, 0]);
  assert.equal(source.buffer, rig.drums[0]);
  assert.ok(rig.scheduled.has(source));
  source.onended();
  assert.equal(rig.scheduled.size, 0);
  return { gain, call: calls[0], rate: source.playbackRate.value };
}

assert.deepEqual(audition(64).gain, [["set", .6, 1]], "center preserves the sample envelope");
assert.deepEqual(audition(0).gain, [["set", .6, 1], ["linear", 0, 1.5]], "left edge decays");
assert.deepEqual(audition(127).gain, [["set", 0, 1], ["linear", .6, 1.5]], "right edge attacks");
for (const slope of [0, 127]) {
  const { call, rate, gain } = audition(slope, { tune: 127, start: 64, length: 63 });
  assert.deepEqual(call, [1, .25, .125], "source Start and Length are duration in buffer time");
  assert.equal(gain[1][2], 1 + .125 / rate, "the envelope ends with pitched playback");
}
assert.deepEqual(audition(127, { velocity: 0 }).gain, [["set", 0, 1]], "zero velocity stays silent");
assert.equal(audition(63).gain.at(-1)[2], 1.5, "left side fades into the end of the sound");
assert.ok(audition(65).gain[1][2] < 1.02, "right of center has a short attack");
console.log("Rhythm One Shot Slope scheduling passed");
