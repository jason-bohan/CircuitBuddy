// WTS only. Two modulated taps double the source before the FM-1 output,
// not the Rhythm drum bus. The dry path does not pass through the delays.
export const defaultWtsUnison=Object.freeze({on:false,mix:45});
const ramp=.005;
const maxWet=.40;
export class WtsUnisonInsert{
  constructor(ctx,output){
    this.ctx=ctx;
    this.input=ctx.createGain();
    const stereo=ctx.createGain();
    stereo.channelCount=2;
    stereo.channelCountMode="explicit";
    this.dry=ctx.createGain();
    this.wet=ctx.createGain();
    this.wet.gain.value=0;
    this.input.connect(this.dry).connect(output);
    const split=ctx.createChannelSplitter(2),merge=ctx.createChannelMerger(2);
    this.input.connect(stereo).connect(split);
    merge.connect(this.wet).connect(output);
    this.lfo=ctx.createOscillator();
    this.lfo.frequency.value=.43;
    for(let ch=0;ch<2;ch++){
      const delay=ctx.createDelay(.025),mod=ctx.createGain();
      delay.delayTime.value=ch===0?.013:.017;
      mod.gain.value=ch===0?.0027:-.0027;
      this.lfo.connect(mod).connect(delay.delayTime);
      split.connect(delay,ch);delay.connect(merge,0,ch);
    }
    this.lfo.start();
  }
  set(patch=defaultWtsUnison,immediate=false){
    const mix=Number.isFinite(patch.mix)?Math.min(100,Math.max(0,patch.mix)):defaultWtsUnison.mix;
    const wet=patch.on===true?maxWet*mix/100:0;
    if(wet===this.amount && !immediate)return;
    this.amount=wet;
    const t=this.ctx.currentTime;
    for(const [gain,target] of [[this.dry.gain,1-wet],[this.wet.gain,wet]]){
      if(immediate){gain.cancelScheduledValues(t);gain.setValueAtTime(target,t);}
      else{gain.cancelAndHoldAtTime(t);gain.linearRampToValueAtTime(target,t+ramp);}
    }
  }
}
