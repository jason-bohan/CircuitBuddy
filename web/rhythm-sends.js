// Browser listening models, not the stock Rhythm's preset DSP.
export const RHYTHM_SENDS = Object.freeze(["delay", "reverb"]);
export const DEFAULT_RHYTHM_BPM = 112;
export const RHYTHM_SEND_SMOOTH = .012;
const DELAY_FEEDBACK = .28;
const DELAY_RETURN = .38;
const ROOM_RETURN = .6;
const ROOM_SECONDS = .36;

function roomImpulse(ctx) {
  const rate = ctx.sampleRate;
  const frames = Math.ceil(rate * ROOM_SECONDS);
  const impulse = ctx.createBuffer(2, frames, rate);
  for (let channel = 0; channel < 2; channel++) {
    const data = impulse.getChannelData(channel);
    // Nothing at zero: the shared return contains room reflections, never dry voice.
    const first = Math.ceil((channel ? .017 : .013) * rate);
    let random = channel ? 31091 : 92009;
    for (let i = first; i < frames; i++) {
      random = (Math.imul(1664525, random) + 1013904223) >>> 0;
      const fade = (1 - (i - first) / (frames - first)) ** 3;
      data[i] = (random / 2147483648 - 1) * .004 * Math.sqrt(48000 / rate) * fade;
    }
    for (const [time, level] of [[.014,.23],[.029,.11],[.041,-.08],[.061,.045]]) {
      const index = Math.round((time + channel * .005) * rate);
      data[index] += level;
    }
  }
  return impulse;
}

export class RhythmSends {
  #ctx;
  #output;
  #bpm;
  #delay;
  #room;

  constructor(ctx, output, bpm) {
    this.#ctx = ctx;
    this.#output = output;
    this.#bpm = bpm;
  }

  tempo(bpm) {
    if (bpm === this.#bpm) return;
    this.#bpm = bpm;
    this.#delay?.delay.delayTime.setTargetAtTime(30 / bpm, this.#ctx.currentTime, RHYTHM_SEND_SMOOTH);
  }

  dispose() {
    // Disconnect return outputs and break the feedback path; dropping taps
    // alone still lets audio already inside the delay or room play out.
    if (this.#delay) {
      const {delay, damping, feedback, wet} = this.#delay;
      wet.disconnect();
      feedback.disconnect();
      damping.disconnect();
      delay.disconnect();
      this.#delay = undefined;
    }
    if (this.#room) {
      const {room, wet} = this.#room;
      wet.disconnect();
      room.disconnect();
      this.#room = undefined;
    }
  }

  input(kind) {
    const c = this.#ctx;
    if (kind === "delay") {
      if (!this.#delay) {
        // One stereo eighth-note delay. Rhythm's 40–240 BPM is .75–.125 s.
        const delay = c.createDelay(1);
        delay.delayTime.value = 30 / this.#bpm;
        const damping = c.createBiquadFilter(), feedback = c.createGain(), wet = c.createGain();
        damping.type = "lowpass"; damping.frequency.value = Math.min(4200, .45 * c.sampleRate); damping.Q.value = .55;
        feedback.gain.value = DELAY_FEEDBACK; wet.gain.value = DELAY_RETURN;
        delay.connect(damping).connect(feedback).connect(delay);
        delay.connect(wet).connect(this.#output);
        this.#delay = {delay, damping, feedback, wet};
      }
      return this.#delay.delay;
    }
    if (kind !== "reverb") throw new RangeError("Unknown Rhythm send");
    if (!this.#room) {
      const room = c.createConvolver(), wet = c.createGain();
      room.normalize = false;
      room.buffer = roomImpulse(c);
      wet.gain.value = ROOM_RETURN;
      room.connect(wet).connect(this.#output);
      this.#room = {room, wet};
    }
    return this.#room.room;
  }
}
