// Tap the simulator master without sending a second signal to the speakers.
class RhythmResampleProcessor extends AudioWorkletProcessor {
  constructor({processorOptions:{maxFrames}}){
    super();
    this.channels=[new Float32Array(maxFrames),new Float32Array(maxFrames)];
    this.frames=0;
    this.peak=0;
    this.port.onmessage=()=>this.finish();
  }
  finish(){
    if(!this.channels)return;
    const channels=this.channels;
    this.channels=null;
    this.port.postMessage({frames:this.frames,peak:this.peak,channels},channels.map(channel=>channel.buffer));
  }
  process([input],[output]){
    if(!this.channels)return false;
    const count=Math.min(output[0].length,this.channels[0].length-this.frames);
    for(let i=0;i<count;i++){
      const left=input?.[0]?.[i]??0,right=input?.[1]?.[i]??left;
      this.channels[0][this.frames+i]=left;
      this.channels[1][this.frames+i]=right;
      this.peak=Math.max(this.peak,Math.abs(left),Math.abs(right));
    }
    this.frames+=count;
    if(this.frames===this.channels[0].length)this.finish();
    return !!this.channels;
  }
}
registerProcessor("rhythm-resample",RhythmResampleProcessor);
