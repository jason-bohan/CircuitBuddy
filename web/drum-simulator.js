// The simulator supplies mono pack PCM at its render rate. Distinct tails make
// overlap audible without a hardware connection or a download.
export const names=["Kick","Snare","Closed hat","Low tom","Clap","Rim","Shaker","Cowbell",
  "Sub kick","Brush","Open hat","High tom","Clave","Ride","Splash","Long cymbal"];
export function demoSample(id,rate){
  const metal=[2,6,10,13,14,15].includes(id);
  const duration=id===15 ? 2.4 : metal ? 0.55 : 0.24;
  const pcm=new Int16Array(Math.round(duration*rate));
  let noise=id+1,phase=0;
  for(let i=0;i<pcm.length;i++){
    noise=(Math.imul(noise,1664525)+1013904223)>>>0;
    const t=i/rate;
    phase+=(id%8===0?48+110*Math.exp(-t*42):125+id*36)/rate;
    const tone=Math.sin(phase*2*Math.PI),random=noise/2147483648-1;
    const mix=metal ? 0.91 : id===1||id===4 ? 0.65 : 0.13;
    pcm[i]=Math.round(11468*((1-mix)*tone+mix*random)*Math.exp(-6*t/duration));
  }
  return pcm;
}
export class SimulatedRhythm {
  constructor(module,samples,pack=0,generation=0){
    this.pack=pack;
    this.generation=generation;
    this.ready=false;
    this.core=new WebAssembly.Instance(module).exports;
    const {__heap_base}=this.core;
    this.out=__heap_base.value;
    this.table=this.out+256;
    this.messageAt=this.table+128*8;
    this.sampleBase=this.messageAt+12;
    this._loadSamples(samples);
    this.ready=true;
  }
  _loadSamples(samples){
    if(samples.length>128)throw Error("Pack exceeds 128 samples");
    const {memory}=this.core;
    let address=this.sampleBase;
    const refs=samples.map(pcm=>{
      const ref={address,frames:pcm?pcm.length:0};
      address+=ref.frames*2;
      return ref;
    });
    if(address>memory.buffer.byteLength){
      memory.grow(Math.ceil((address-memory.buffer.byteLength)/65536));
    }
    this.block=new Int16Array(memory.buffer,this.out,128);
    this.message=new Uint8Array(memory.buffer,this.messageAt,12); // longest supported hit, including Drive
    const table=new Uint32Array(memory.buffer,this.table,256);
    table.fill(0);
    samples.forEach((pcm,i)=>{
      if(!pcm||!pcm.length)return;
      table[i*2]=refs[i].address;
      table[i*2+1]=pcm.length;
      new Int16Array(memory.buffer,refs[i].address,pcm.length).set(pcm);
    });
  }
  clear(){
    this.core.kit_clear();
  }
  switchPack(samples,pack=this.pack,generation=this.generation+1){
    if(pack<0||pack>=32)throw RangeError("Pack id out of range");
    this.ready=false;
    this.core.kit_clear();
    this._loadSamples(samples);
    this.pack=pack;
    this.generation=generation;
    this.ready=true;
  }
  receive(m){
    if(!this.ready)return false;
    if(m.length!==9 && m.length!==11 && m.length!==12)return false;
    this.message.set(m);
    return !!this.core.kit_receive(this.message.byteOffset,m.length,this.pack,this.table);
  }
  render(output){
    for(let start=0;start<output.length;start+=128){
      const count=Math.min(128,output.length-start);
      this.core.kit_render(this.out,count);
      for(let i=0;i<count;i++)output[start+i]=this.block[i]/32768;
    }
  }
}
