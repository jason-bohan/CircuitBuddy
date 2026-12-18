class Fm1BassProcessor extends AudioWorkletProcessor {
  constructor({processorOptions}) {
    super();
    this.queue = [];
    this.held = new Map();
    // Native per-pitch bit ownership, with references within each source.
    this.counts = new Uint16Array(75 * 2);
    this.phase = 0;
    this.prev = 0;
    this.latest = 0;
    this.dead = false;
    const {exports} = new WebAssembly.Instance(processorOptions.module);
    this.dsp = exports;
    this.sourceRate = this.dsp.bass_web_init();
    if (this.sourceRate !== 44100) throw Error("Unexpected Bass DSP sample rate");
    this.memory = new Float32Array(exports.memory.buffer);
    this.port.onmessage = ({data:e}) => this.enqueue(e);
    this.port.postMessage({ready:true});
  }

  enqueue(e) {
    if (this.dead) return;
    if (e?.op === "dispose") {
      this.dead = true;
      return;
    }
    if (!Number.isSafeInteger(e?.at) || e.at < 0) return;
    if (this.queue.length === 512) {
      // Fail closed rather than silently losing a release.
      this.dead = true;
      this.port.postMessage({error:"control queue overflow"});
      return;
    }
    let i = this.queue.length;
    while (i > 0 && this.queue[i - 1].at > e.at) i--;
    this.queue.splice(i, 0, e);
  }

  apply(e) {
    switch (e.op) {
      case "cutoff":
        this.dsp.bass_web_set_cutoff(e.cutoff);
        break;
      case "resonance":
        this.dsp.bass_web_set_resonance(e.resonance);
        break;
      case "on": {
        const index = (e.pitch - 29) * 2 + (e.owner === 2);
        const count = this.counts[index];
        if (count === undefined || this.held.has(e.id)) break;
        if (!count && !this.dsp.bass_web_note_on(e.pitch,e.velocity,e.owner)) break;
        this.counts[index]++;
        this.held.set(e.id, {pitch:e.pitch, owner:e.owner, index});
        break;
      }
      case "off": {
        const h = this.held.get(e.id);
        if (!h) break;
        this.held.delete(e.id);
        if (--this.counts[h.index] === 0) this.dsp.bass_web_note_off(h.pitch,h.owner);
        break;
      }
    }
  }

  span(out, left, right) {
    // Nothing beyond this span is rendered: a queued note/Cutoff at its end
    // still applies before producing the next native sample.
    let need = Math.floor((this.phase + (right-left)*this.sourceRate)/sampleRate);
    let offset = 0, remaining = 0;
    for (let i = left; i < right; i++) {
      this.phase += this.sourceRate;
      while (this.phase >= sampleRate) {
        if (!remaining) {
          remaining = Math.min(need,128);
          offset = this.dsp.bass_web_render(remaining) >>> 2;
          need -= remaining;
        }
        this.phase -= sampleRate;
        this.prev = this.latest;
        this.latest = this.memory[offset++];
        remaining--;
      }
      // Linear interpolation with one native sample of history, not lookahead.
      out[i] = this.prev + (this.latest - this.prev) * (this.phase / sampleRate);
    }
  }

  process(_, outputs) {
    if (this.dead) return false;
    const out = outputs[0][0];
    if (!out) return true;
    let at = 0;
    while (at < out.length) {
      while (this.queue.length && this.queue[0].at <= currentFrame + at)
        this.apply(this.queue.shift());
      const next = this.queue.length ? Math.min(out.length, this.queue[0].at-currentFrame) : out.length;
      this.span(out,at,next);
      at = next;
    }
    return true;
  }
}
registerProcessor("fm1-bass", Fm1BassProcessor);
