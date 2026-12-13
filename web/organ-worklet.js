class OrganProcessor extends AudioWorkletProcessor {
  constructor({processorOptions}) {
    super();
    this.dsp = new WebAssembly.Instance(processorOptions.module).exports;
    this.dsp.init(sampleRate);
    this.samples = new Float32Array(this.dsp.memory.buffer, this.dsp.render(0), 256);
    this.queue=[];
    this.loopKeys=new Set();
    this.stops=1;
    this.port.onmessage = ({data}) => {
      if(data.type==="step")this.queue.push(data);
      else if(data.type==="stopLoop"){
        this.queue.length=0;
        for(const id of this.loopKeys)this.dsp.key_off(id);
        this.loopKeys.clear();
      }else this.apply(data);
    };
  }
  apply(data){
    if(data.type==="on")this.dsp.key_on(data.id,data.note,data.velocity);
    if(data.type==="off")this.dsp.key_off(data.id);
    if(data.type==="patch")this.stops=data.stops;
    if(data.type==="patch"||data.type==="rotor")this.dsp.patch(this.stops,data.speed);
  }
  process(inputs, outputs) {
    const [left, right] = outputs[0];
    for (let i = 0; i < left.length;) {
      const frame=currentFrame+i;
      while(this.queue.length && this.queue[0].frame<=frame){
        for(const event of this.queue.shift().events){
          this.apply(event);
          if(event.type==="on")this.loopKeys.add(event.id);
          if(event.type==="off")this.loopKeys.delete(event.id);
        }
      }
      const count = Math.min(128,left.length-i,(this.queue[0]?.frame??Infinity)-frame);
      this.dsp.render(count);
      left.set(this.samples.subarray(0, count), i);
      right.set(this.samples.subarray(128, 128+count), i);
      i+=count;
    }
    return true;
  }
}
registerProcessor("buddy-organ", OrganProcessor);
