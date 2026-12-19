import assert from "node:assert/strict";
import {readFileSync} from "node:fs";

const module = new WebAssembly.Module(readFileSync(new URL("../../web/bass.wasm", import.meta.url)));
const instance = () => {
  const bass = new WebAssembly.Instance(module).exports;
  assert.equal(bass.bass_web_init(), 44100);
  return bass;
};
function render(bass, blocks) {
  const out = new Float32Array(blocks * 128);
  for (let i = 0; i < blocks; i++) {
    const ptr = bass.bass_web_render(128);
    assert.ok(ptr, "real PCM pointer");
    out.set(new Float32Array(bass.memory.buffer, ptr, 128), i * 128);
  }
  assert.ok(out.every(Number.isFinite), "no NaN or infinity");
  return out;
}

// The native parity test consumes this exact script, rather than copying inputs by hand.
const events = [
  ["set_cutoff", 24], ["note_on", 45, 96, 1], ["render", 24],
  ["note_on", 45, 96, 2], ["note_off", 45, 1], ["render", 12],
  ["set_cutoff", 112], ["set_resonance", 108], ["render", 24], ["note_off", 45, 2], ["render", 60],
  ["note_on", 45, 116, 1], ["render", 30], ["note_off", 45, 1], ["render", 100],
];
if (process.argv.includes("--parity")) {
  const bass = instance(), segments = [];
  for (const [op, ...args] of events) {
    if (op === "render") segments.push(Buffer.from(render(bass, args[0]).buffer));
    else assert.equal(bass["bass_web_" + op](...args), 1);
  }
  console.log(JSON.stringify({events, pcm: Buffer.concat(segments).toString("base64")}));
} else {
  assert.deepEqual(WebAssembly.Module.imports(module), []);
  const left = instance(), right = instance();
  assert.notStrictEqual(left.memory, right.memory);
  const rms = data => Math.sqrt(data.reduce((sum, v) => sum + v*v, 0) / data.length);
  const energy = (data, frequency) => {
    let x = 0, y = 0;
    for (let i = 0; i < data.length; i++) {
      const angle = 2 * Math.PI * i * frequency / 44100;
      x += data[i] * Math.cos(angle);
      y += data[i] * Math.sin(angle);
    }
    return x*x + y*y;
  };
  // MIDI A2 = 110 Hz; high partials above 440 Hz show the filter difference.
  const brightness = data =>
    [4,5,6,7,8].reduce((sum, n) => sum + energy(data, 110*n), 0) / energy(data, 110);

  assert.equal(left.bass_web_cutoff(), 62);
  assert.equal(right.bass_web_cutoff(), 62);
  assert.equal(left.bass_web_resonance(), 38);
  assert.equal(right.bass_web_resonance(), 38);
  assert.equal(left.bass_web_set_cutoff(128), 0);
  assert.equal(left.bass_web_set_cutoff(-1), 0);
  assert.equal(left.bass_web_set_resonance(128), 0);
  assert.equal(left.bass_web_set_resonance(-1), 0);
  assert.equal(left.bass_web_render(0), 0);
  assert.equal(left.bass_web_render(129), 0);
  assert.equal(left.bass_web_note_on(28, 96, 1), 0);
  assert.equal(left.bass_web_note_on(104, 96, 1), 0);
  assert.equal(left.bass_web_note_on(45, 0, 1), 0);
  assert.equal(left.bass_web_note_on(45, 128, 1), 0);
  assert.equal(left.bass_web_note_on(45, 96, 3), 0);
  assert.equal(left.bass_web_note_on(45, 96, 0), 0);
  assert.equal(left.bass_web_note_on(45, 96, 256), 0);
  assert.equal(rms(render(left, 1)), 0);
  assert.equal(left.bass_web_set_cutoff(6), 1);
  assert.equal(left.bass_web_note_on(45, 96, 1), 1);
  assert.equal(left.bass_web_note_on(45, 96, 2), 1);
  assert.equal(rms(render(right, 8)), 0, "left does not start right");
  assert.equal(right.bass_web_note_on(45, 96, 1), 1);
  assert.equal(left.bass_web_note_off(45, 4), 0, "unowned release is ignored");
  assert.equal(left.bass_web_note_off(45, 1), 1);
  render(left, 250);
  const dark = render(left, 64);
  assert.ok(rms(dark) > .004, "second owner still sounds at the same pitch");
  assert.ok(energy(dark, 110) > 16*energy(dark, 116.54), "actual A2, not an octave-substitute");
  assert.equal(left.bass_web_init(), 44100, "repeat init does not reassign or reset a live voice");
  assert.equal(left.bass_web_cutoff(), 6);
  assert.equal(left.bass_web_set_cutoff(115), 1);
  assert.equal(left.bass_web_set_resonance(120), 1);
  render(left, 16);
  const bright = render(left, 64);
  assert.ok(brightness(bright) > brightness(dark)*5,
    `cutoff moves real harmonics: ${brightness(dark)} to ${brightness(bright)}`);
  assert.equal(right.bass_web_cutoff(), 62, "patches are not shared");
  assert.equal(right.bass_web_resonance(), 38, "resonance is not shared");
  assert.equal(left.bass_web_resonance(), 120);
  assert.equal(left.bass_web_init(), 44100, "repeat init does not reset resonance");
  assert.equal(left.bass_web_resonance(), 120);
  assert.equal(left.bass_web_note_off(45, 2), 1);
  render(left, 100);
  assert.equal(rms(render(left, 8)), 0, "left tail has released");
  assert.ok(rms(render(right, 64)) > .02, "same pitch on the other instance still sounds");
  assert.equal(left.bass_web_note_on(45, 116, 1), 1);
  assert.ok(rms(render(left, 20)) > .02, "a fresh note retriggers after release");
  assert.equal(right.bass_web_note_off(45, 1), 1);
  render(right, 100);
  assert.equal(rms(render(right, 8)), 0);
  assert.ok(rms(render(left, 32)) > .02, "right release does not cut left");
  assert.equal(left.bass_web_note_off(45, 1), 1);
  render(left, 210); // Accented gates need their genuine 50 ms release tail to decay.
  assert.equal(rms(render(left, 8)), 0);

  // Resonance shapes the filter peak at a fixed mid cutoff.
  assert.equal(left.bass_web_set_cutoff(56), 1);
  assert.equal(left.bass_web_set_resonance(0), 1);
  assert.equal(left.bass_web_note_on(45, 96, 1), 1);
  render(left, 180);
  const flat = render(left, 64);
  assert.equal(left.bass_web_set_resonance(122), 1);
  render(left, 16);
  const peaked = render(left, 64);
  assert.ok(brightness(peaked) > brightness(flat)*2,
    `resonance boosts upper harmonics near cutoff: ${brightness(flat)} to ${brightness(peaked)}`);
  assert.equal(left.bass_web_note_off(45, 1), 1);
  render(left, 100);
  assert.equal(rms(render(left, 8)), 0);
  console.log("FM-1 Bass WASM: held Cutoff and Resonance change PCM harmonics; separate memories and same-pitch owners release independently.");
}
