// Browser model of the Juno modes used by Loom. The dry synth and stereo return
// meet before the virtual audio cable, so Rhythm sample tracks bypass this insert.
export const chorusModulation = Object.freeze([
  Object.freeze({rate:.513, depth:.001845}),
  Object.freeze({rate:.863, depth:.001845}),
  Object.freeze({rate:9.75, depth:.0002}),
]);

export class Chorus {
  constructor(ctx, output) {
    this.ctx = ctx;
    this.input = ctx.createGain();
    this.dry = ctx.createGain();
    this.wet = ctx.createGain();
    this.wet.gain.value = 0;
    this.input.connect(this.dry).connect(output);
    const stereo = ctx.createChannelMerger(2);
    stereo.connect(this.wet).connect(output);
    this.tone = ctx.createBiquadFilter();
    this.tone.Q.value = Math.SQRT1_2;
    this.input.connect(this.tone);
    this.lfo = ctx.createOscillator();
    this.lfo.type = "triangle";
    this.depth = [0, 1].map(channel => {
      const delay = ctx.createDelay(.012);
      delay.delayTime.value = .003505;
      this.tone.connect(delay).connect(stereo, 0, channel);
      const depth = ctx.createGain();
      this.lfo.connect(depth).connect(delay.delayTime);
      return depth;
    });
    this.lfo.start();
  }
  set({on, mode, tone, mix}) {
    const now = this.ctx.currentTime;
    const smooth = (param, value) => param.setTargetAtTime(value, now, .012);
    const {rate, depth}=chorusModulation[mode];
    const wetScale = mix === undefined ? (on ? 1 : 0) : (on ? Math.max(0, Math.min(1, mix / 100)) : 0);
    smooth(this.lfo.frequency, rate);
    smooth(this.depth[0].gain, depth);
    smooth(this.depth[1].gain, -depth);
    smooth(this.tone.frequency, 3000 + 9000 * tone / 127);
    smooth(this.wet.gain, wetScale * .44);
    smooth(this.dry.gain, 1 - wetScale * .24);
  }
}
