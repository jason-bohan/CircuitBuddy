export const defaultTape = Object.freeze({on:false, drive:34, wow:29, flutter:15, mix:72});
export const tapeParameters = ["drive", "wow", "flutter", "mix"];

export const tapeKnobBanks = [
  [{key:"drive", label:"Drive"}, {key:"mix", label:"Wet mix"}],
  [{key:"wow", label:"Wow"}, {key:"flutter", label:"Flutter"}],
];

export function validTape(patch) {
  return patch && typeof patch.on === "boolean" && tapeParameters.every(key =>
    Number.isInteger(patch[key]) && patch[key] >= 0 && patch[key] <= 100);
}

// Only WTS enters this bus. Keep its direct connection while the processor loads.
export class WtsTapeInsert {
  constructor(context, output) {
    this.context = context;
    this.output = output;
    this.input = context.createGain();
    this.input.connect(output);
  }

  echoThrow(held) {
    if (!this.throwSend) {
      if (!held) return;
      const c = this.context;
      const send = c.createGain(), delay = c.createDelay(.5);
      const feedback = c.createGain(), wet = c.createGain();
      send.gain.value = 0;
      delay.delayTime.value = .24;
      feedback.gain.value = .32;
      wet.gain.value = .36;
      // Only WTS feeds this return. Leave the main insert and project
      // parameters alone, and close only the send on release.
      this.input.connect(send).connect(delay);
      delay.connect(feedback).connect(delay);
      delay.connect(wet).connect(this.output);
      this.throwSend = send;
    }
    const gain = this.throwSend.gain, now = this.context.currentTime;
    gain.cancelScheduledValues(now);
    gain.setTargetAtTime(held ? 1 : 0, now, .003);
  }

  async set(patch) {
    this.patch = patch;
    if (!this.processor) {
      if (!patch.on) return;
      this.loading ??= this.context.audioWorklet.addModule(new URL("./tape-worklet.js", import.meta.url))
        .then(() => {
          const node = new AudioWorkletNode(this.context, "buddy-tape", {
            channelCount:2, channelCountMode:"explicit", outputChannelCount:[2], parameterData:{mix:0},
          });
          node.connect(this.output);
          this.input.disconnect(this.output);
          this.input.connect(node);
          this.processor = node;
        }).finally(() => { this.loading = null; });
      await this.loading;
    }
    // A knob or bypass may have changed while the worklet loaded.
    const current = this.patch;
    for (const key of tapeParameters) {
      const value = key === "mix" && !current.on ? 0 : current[key] / 100;
      const param = this.processor.parameters.get(key);
      if (key === "mix") {
        param.setTargetAtTime(value, this.context.currentTime, .005);
      } else {
        param.setValueAtTime(value, this.context.currentTime);
      }
    }
  }
}
