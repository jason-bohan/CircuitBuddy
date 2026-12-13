import {shapes} from "./vendor/loom-shapes.js";

export const defaultScan = 48;
export const framePosition = scan => scan * (shapes.length - 1) / 127;

export class Jacquard {
  constructor(ctx, output, scan) {
    this.ctx = ctx;
    const length = shapes[0].length;
    this.cycles = ctx.createBuffer(shapes.length, length, ctx.sampleRate);
    this.bus = ctx.createChannelSplitter(shapes.length);
    // Each channel is one phase-aligned frame. Mix once for the whole chord.
    this.weights = shapes.map((frame, index) => {
      this.cycles.copyToChannel(Float32Array.from(frame, sample => sample / 127), index);
      const gain = ctx.createGain();
      gain.gain.value = this.weight(index, scan);
      this.bus.connect(gain, index);
      gain.connect(output);
      return gain.gain;
    });
  }
  weight(index, scan) {
    return Math.max(0, 1 - Math.abs(framePosition(scan) - index));
  }
  setScan(scan) {
    this.weights.forEach((gain, index) => {
      gain.setTargetAtTime(this.weight(index, scan), this.ctx.currentTime, .008);
    });
  }
  start(note,velocity=127) {
    const source = this.ctx.createBufferSource();
    source.buffer = this.cycles;
    source.loop = true;
    const hz = 440 * 2 ** ((note - 69) / 12);
    source.playbackRate.value = hz * this.cycles.duration;
    const envelope = this.ctx.createGain();
    const now = this.ctx.currentTime;
    envelope.gain.setValueAtTime(0, now);
    envelope.gain.linearRampToValueAtTime(.22 * velocity / 127, now + .012);
    source.connect(envelope).connect(this.bus);
    source.onended = () => { source.disconnect(); envelope.disconnect(); };
    source.start(now);
    return () => {
      const release = this.ctx.currentTime;
      envelope.gain.cancelAndHoldAtTime(release);
      envelope.gain.setTargetAtTime(0, release, .018);
      source.stop(release + .12);
    };
  }
}
