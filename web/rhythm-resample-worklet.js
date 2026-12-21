// Tap the simulator master without sending a second signal to the speakers.
class RhythmResampleProcessor extends AudioWorkletProcessor {
  constructor({processorOptions:{maxFrames,meter=false,progress=false,threshold=0}}){
    super();
    this.channels=[new Float32Array(maxFrames),new Float32Array(maxFrames)];
    this.frames=0;
    this.elapsed=0;
    this.threshold=threshold;
    this.peak=0;
    this.meter=meter;
    this.progress=progress;
    this.reportInterval=meter||progress?Math.ceil(sampleRate/20):0;
    this.nextReportFrame=this.reportInterval;
    this.meterPeak=0;
    this.port.onmessage=()=>this.finish();
  }
  finish(){
    if(!this.channels)return;
    const channels=this.channels;
    this.channels=null;
    this.port.postMessage({frames:this.frames,peak:this.peak,channels},channels.map(channel=>channel.buffer));
  }
  report(count,peak){
    if(!this.reportInterval)return;
    this.elapsed+=count;
    if(this.meter)this.meterPeak=Math.max(this.meterPeak,peak);
    if(this.elapsed>=this.nextReportFrame){
      const update={type:this.meter?"level":"progress"};
      if(this.meter)update.peak=this.meterPeak;
      if(this.progress)update.frames=this.frames;
      this.port.postMessage(update);
      this.meterPeak=0;
      this.nextReportFrame=this.elapsed+this.reportInterval;
    }
  }
  process([input],[output]){
    if(!this.channels)return false;
    let first=0,blockPeak=0;
    const length=output[0].length;
    if(this.threshold){
      // Use either channel's first crossing. No preroll or gain changes.
      for(;first<length;first++){
        const left=input?.[0]?.[first]??0,right=input?.[1]?.[first]??left;
        const level=Math.max(Math.abs(left),Math.abs(right));
        if(level>=this.threshold)break;
        blockPeak=Math.max(blockPeak,level);
      }
      if(first===length){this.report(length,blockPeak);return true;}
      this.threshold=0;
      this.port.postMessage({type:"started"});
    }
    const count=Math.min(length-first,this.channels[0].length-this.frames);
    for(let i=0;i<count;i++){
      const at=first+i,left=input?.[0]?.[at]??0,right=input?.[1]?.[at]??left;
      this.channels[0][this.frames+i]=left;
      this.channels[1][this.frames+i]=right;
      blockPeak=Math.max(blockPeak,Math.abs(left),Math.abs(right));
    }
    this.frames+=count;
    this.peak=Math.max(this.peak,blockPeak);
    this.report(first+count,blockPeak);
    if(this.frames===this.channels[0].length)this.finish();
    return !!this.channels;
  }
}
registerProcessor("rhythm-resample",RhythmResampleProcessor);
