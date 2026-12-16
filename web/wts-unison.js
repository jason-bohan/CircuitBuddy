// WTS only. Jacquard feeds separately pitched voices, not delayed audio taps.
export const defaultWtsUnison=Object.freeze({on:false,mix:45});
export const wtsDetuneCents=12;
const ramp=.005;
const maxWet=.40;
export class WtsUnisonInsert{
  constructor(ctx,output){
    this.ctx=ctx;
    this.dry=ctx.createGain();
    this.wet=ctx.createGain();
    this.wet.gain.value=0;
    this.dry.connect(output);
    const merge=ctx.createChannelMerger(2);
    merge.connect(this.wet).connect(output);
    this.layers=[{output:this.dry,detune:0}];
    for(const [channel,detune] of [-wtsDetuneCents,wtsDetuneCents].entries()){
      const side=ctx.createGain();
      side.connect(merge,0,channel);
      this.layers.push({output:side,detune});
    }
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
