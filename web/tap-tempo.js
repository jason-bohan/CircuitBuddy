// Five taps span four beat intervals. A pause longer than a 40 BPM beat
// plus half a second starts a fresh estimate.
export class TapTempo {
  taps = [];

  reset() { this.taps.length = 0; }

  tap(now) {
    const previous = this.taps.at(-1);
    if (previous !== undefined && (now <= previous || now - previous > 2000)) this.reset();
    this.taps.push(now);
    if (this.taps.length > 5) this.taps.shift();
    if (this.taps.length < 3) return null;
    const elapsed = now - this.taps[0];
    const bpm = 60000 * (this.taps.length - 1) / elapsed;
    return Math.max(40, Math.min(240, Math.round(bpm)));
  }
}
