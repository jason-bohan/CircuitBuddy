import assert from "node:assert/strict";
import {samplePackets} from "../../web/fm1-bridge.js";

// An eight-second source at the take rate needs no interpolation. The Web Audio
// stand-in returns exactly what the bridge supplied to the resampler.
const rate=22050, count=rate*8;
const wav=Buffer.alloc(44+2*count);
wav.write("RIFF");wav.writeUInt32LE(wav.length-8,4);wav.write("WAVEfmt ",8);
wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);
wav.writeUInt32LE(rate,24);wav.writeUInt32LE(rate*2,28);
wav.writeUInt16LE(2,32);wav.writeUInt16LE(16,34);
wav.write("data",36);wav.writeUInt32LE(2*count,40);
for(let i=0;i<count;i++)wav.writeInt16LE(i%26000-13000,44+i*2);
globalThis.OfflineAudioContext=class {
  constructor(channels,frames,hz){assert.equal(hz,rate);this.frames=frames;}
  createBufferSource(){return {connect(){},start(){}};}
  createBuffer(channels,frames,hz){
    assert.equal(frames,this.frames);assert.equal(hz,rate);
    const data=new Float32Array(frames);
    return this.buffer={getChannelData:()=>data};
  }
  async startRendering(){return this.buffer;}
};
const overview=await Array.fromAsync(samplePackets(wav,false,null,true));
assert.equal(overview.length,1);assert.deepEqual(overview[0][1].slice(0,3),[0,0,0]);
await assert.rejects(Array.fromAsync(samplePackets(wav,false,[0,127])),/Shorten selection/);
const packets=await Array.fromAsync(samplePackets(wav,false,[120,127]));
const first=Math.floor(count*120/127);
let n=first;
for(const [command,bytes] of packets.slice(1)){
  assert.equal(command,34);assert(bytes.length<=480);
  for(let j=0;j<bytes.length;j+=3){
    const sample=bytes[j]+128*bytes[j+1]+16384*bytes[j+2];
    assert.equal(sample,wav.readUInt16LE(44+n++*2));
  }
}
assert.equal(n,count);
console.log("Oversized source, selection limit and exact final-region PCM passed.");
