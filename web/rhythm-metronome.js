// The click goes to the master level, outside the sample and Grid FX paths.
export class RhythmMetronome {
  voices = new Set();
  tick(ctx, output, at, volume=1) {
    if(volume<=0)return;
    const voice=ctx.createOscillator(),level=ctx.createGain(),end=at+.026;
    voice.frequency.value=1400;
    level.gain.setValueAtTime(0,at);
    level.gain.linearRampToValueAtTime(.19*volume,at+.002);
    level.gain.linearRampToValueAtTime(0,end);
    voice.connect(level);level.connect(output);
    this.voices.add(voice);
    voice.onended=()=>{this.voices.delete(voice);voice.disconnect();level.disconnect();};
    voice.start(at);voice.stop(end);
  }
  stop() {
    for(const voice of this.voices)voice.stop();
    this.voices.clear();
  }
}
