// Browser envelopes, not measured Rhythm DSP coefficients. Each step increases
// both depth and recovery time; Off bypasses the destination gain.
const presets=[null,[.90,.080],[.78,.110],[.66,.140],[.54,.180],
  [.42,.220],[.30,.290],[.17,.360]];

export class RhythmSideChain {
  constructor(ctx,param,preset) {
    this.ctx=ctx;
    this.param=param;
    this.preset=preset;
    this.hits=new Set();
  }

  clear(preset=this.preset) {
    this.hits.clear();
    this.preset=preset;
    const now=this.ctx.currentTime;
    this.param.cancelScheduledValues(now);
    this.param.setValueAtTime(1,now);
  }

  trigger(at) {
    const now=this.ctx.currentTime,hit=Math.max(at,now);
    // Use records so two hits on the same beat can be cancelled independently.
    const event={hit};
    this.hits.add(event);
    this.schedule(now);
    return ()=>{
      const now=this.ctx.currentTime;
      if(hit>now&&this.hits.delete(event))this.schedule(now);
    };
  }

  schedule(now) {
    const [floor,release]=presets[this.preset];
    const value=(start,t)=>Math.min(1,floor+(1-floor)*(t-start)/release);
    for(const event of this.hits)if(event.hit+release<=now)this.hits.delete(event);
    const hits=[...new Set([...this.hits].map(event=>event.hit))].sort((a,b)=>a-b);
    let previous;
    for(const at of hits)if(at<=now)previous=at;
    const p=this.param;
    p.cancelScheduledValues(now);
    p.setValueAtTime(previous===undefined?1:value(previous,now),now);
    for(const at of hits){
      if(at<=now)continue;
      if(previous!==undefined&&previous+release>now)
        p.linearRampToValueAtTime(value(previous,at),Math.min(previous+release,at));
      p.setValueAtTime(floor,at);
      previous=at;
    }
    if(previous!==undefined)p.linearRampToValueAtTime(1,previous+release);
  }
}
