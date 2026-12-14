import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {hitPacket} from "../../web/drum-kit.js";
import {SimulatedRhythm, names, demoSample} from "../../web/drum-simulator.js";

const rate = 8000;
const framesPerClock = 200; // 100 BPM at 24 MIDI clocks per quarter
const clocksPerStep = 6;
const framesPerStep = clocksPerStep * framesPerClock;
const lap = 8 * 16 * clocksPerStep;

function stepWindow(audio, step) {
  return audio.subarray(step * framesPerStep, (step + 1) * framesPerStep);
}

function rms(signal) {
  return Math.sqrt(signal.reduce((sum, value) => sum + value * value, 0) / signal.length);
}

// The mixer divides the sum of velocity-scaled voices by 127 before emitting
// int16 PCM. Subtracting two quantized mixes can round one count away from a solo.
const matchesSolo = (actual, solo) => solo.every((v, i) => Math.abs(v - actual[i]) <= 1 / 32768);

export async function assertKitLockAudio(before, after) {
  const module = await WebAssembly.compile(await readFile(new URL("../../web/drum-engine.wasm", import.meta.url)));
  const samples = names.map((_, id) => demoSample(id, rate));

  function render(trace, clocks = 2 * lap) {
    const rhythm = new SimulatedRhythm(module, samples);
    const pcm = new Float32Array(framesPerClock * clocks);
    let frame = 0;
    for (const {tick, packet} of trace) {
      const onset = tick * framesPerClock;
      assert(Number.isInteger(tick) && onset >= frame && onset < pcm.length, "ordered MIDI clock events");
      rhythm.render(pcm.subarray(frame, onset));
      assert(rhythm.receive(packet), "compiled kit accepted the scheduled hit");
      frame = onset;
    }
    rhythm.render(pcm.subarray(frame));
    return pcm;
  }

  const original = render(before);
  const reopened = render(after);
  assert(original.every((v, i) => v === reopened[i]), "two complete eight-bar laps match sample for sample after cold reload");

  // Remove one actual hit from the full mix, keeping its neighbours and
  // ringing voices. The difference must be the independently specified hit.
  function checkHit(step, sample, start, cutoff) {
    const tick = step * clocksPerStep;
    const hit = after.find(event => event.tick === tick && event.packet[6] === sample);
    assert(hit, `missing sample ${sample} on absolute step ${step}`);
    const without = stepWindow(render(after.filter(event => event !== hit)), step);
    const contribution = stepWindow(reopened, step).map((v, i) => v - without[i]);
    const single = render([{tick: 0, packet: hitPacket(0, sample, 96, start, cutoff)}], clocksPerStep);
    assert(rms(single) > 0.001, "reference hit is audible");
    assert(matchesSolo(contribution, single), `isolated PCM of sample ${sample} on step ${step}`);
    return {hit, contribution};
  }

  checkHit(16, 0, 32, 127);  // Start alone
  checkHit(48, 0, 0, 45);    // Cutoff alone
  checkHit(80, 0, 56, 65);
  checkHit(80, 1, 0, 127);   // Simultaneous snare overrides its shaped base.
  checkHit(126, 0, 0, 127);  // Dry kick before the locked kick.
  const {hit, contribution} = checkHit(127, 0, 72, 38);
  checkHit(127, 1, 4, 108);  // Simultaneous snare inherits its own base.
  checkHit(128, 0, 0, 127);  // Dry kick over the preceding bar's tails.

  for (const [parameter, start, cutoff] of [["Start", 0, 38], ["cutoff", 72, 127]]) {
    const control = after.map(event => event === hit
      ? {tick: event.tick, packet: hitPacket(0, 0, 96, start, cutoff)} : event);
    const changed = stepWindow(render(control), 127);
    const difference = stepWindow(reopened, 127).map((v, i) => v - changed[i]);
    assert(rms(difference) > rms(contribution) * 0.1,
      `restoring only ${parameter} to base changes the locked kick by more than 10% RMS`);
  }

  // Quantify the cymbal's carry at step 128, independently of the new kick
  // and the snare struck on step 127. A mixer reset at wrap loses this tail.
  const cymbal = after.find(event => event.tick === 124 * clocksPerStep && event.packet[6] === 15);
  assert(cymbal, "bar eight strikes the long cymbal");
  const tail = stepWindow(render([cymbal]), 128);
  assert(rms(tail) > 0.001, "the cymbal still rings across the eight-bar wrap");
  const withoutCymbal = stepWindow(render(after.filter(event => event !== cymbal)), 128);
  const wrap = stepWindow(reopened, 128);
  assert(matchesSolo(wrap.map((v, i) => v - withoutCymbal[i]), tail), "the full mix carries that cymbal tail");
}
