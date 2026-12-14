// Browser sample-lane mixer: slot identity never depends on the sample index.
const LANES = 8;
const CENTER_GAIN = Math.SQRT2;
const SMOOTH_SECONDS = .012;

export class RhythmMixer {
  #lanes = Array.from({length:LANES}, () => ({volume:100, pan:0, route:null}));

  #lane(index) {
    if (!Number.isInteger(index) || index < 0 || index >= LANES) throw new RangeError("Rhythm mixer lane must be 0–7");
    return this.#lanes[index];
  }

  set(index, mix) {
    const lane = this.#lane(index);
    const {volume = lane.volume, pan = lane.pan} = mix;
    if (!Number.isInteger(volume) || volume < 0 || volume > 127) throw new RangeError("Rhythm mixer volume must be 0–127");
    if (!Number.isFinite(pan) || pan < -1 || pan > 1) throw new RangeError("Rhythm mixer pan must be -1 to +1");
    if (lane.route) {
      const {ctx, gain, panner} = lane.route;
      if (volume !== lane.volume) gain.gain.setTargetAtTime(volume / 100 * CENTER_GAIN, ctx.currentTime, SMOOTH_SECONDS);
      if (pan !== lane.pan) panner.pan.setTargetAtTime(pan, ctx.currentTime, SMOOTH_SECONDS);
    }
    lane.volume = volume;
    lane.pan = pan;
  }

  input(ctx, output, index) {
    const lane = this.#lane(index);
    if (!lane.route) {
      const gain = ctx.createGain(), panner = ctx.createStereoPanner();
      // The older mono dry path copied full level to both channels. A mono
      // Web Audio panner is equal-power, down 3 dB in each channel at center.
      // Compensate once to preserve the old center; a hard pan is +3 dB in
      // its only active channel relative to center. This is a browser pan law.
      gain.gain.value = lane.volume / 100 * CENTER_GAIN;
      panner.pan.value = lane.pan;
      gain.connect(panner).connect(output);
      lane.route = {ctx, gain, panner};
    }
    return lane.route.gain;
  }
}
