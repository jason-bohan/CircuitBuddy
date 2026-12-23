import {shapes} from "./vendor/loom-shapes.js";

export const defaultScan = 48;
export const framePosition = scan => scan * (shapes.length - 1) / 127;

export class Jacquard {
  constructor(ctx, layers, scan) {
    this.ctx = ctx;
    this.activeSources = new Map();
    this.dragCents = 0;
    const length = shapes[0].length;
    this.cycles = ctx.createBuffer(shapes.length, length, ctx.sampleRate);
    shapes.forEach((frame,index)=>{
      this.cycles.copyToChannel(Float32Array.from(frame,sample=>sample/127),index);
    });
    this.layers=layers.map(({output,detune})=>{
      const bus=ctx.createChannelSplitter(shapes.length);
      // Each channel is a phase-aligned frame. Mix each layer once per chord.
      const weights=shapes.map((_,index)=>{
        const gain=ctx.createGain();
        gain.gain.value=this.weight(index,scan);
        bus.connect(gain,index);
        gain.connect(output);
        return gain.gain;
      });
      return {bus,detune,weights,output};
    });
  }
  weight(index, scan) {
    return Math.max(0, 1 - Math.abs(framePosition(scan) - index));
  }
  setScan(scan) {
    const now=this.ctx.currentTime;
    for(const {weights} of this.layers)weights.forEach((gain,index)=>{
      gain.setTargetAtTime(this.weight(index,scan),now,.008);
    });
  }
  setTapeDrag(held) {
    const bend=held?-300:0;
    if(bend===this.dragCents)return;
    this.dragCents=bend;
    const now=this.ctx.currentTime;
    // Preserve each layer's unison offset. Only the WTS read speed bends;
    // transport and envelope timing keep their normal clock.
    for(const [source,detune] of this.activeSources){
      source.detune.cancelAndHoldAtTime(now);
      source.detune.setTargetAtTime(detune+bend,now,.032);
    }
  }
  start(note,velocity=127,scanLock) {
    const hz = 440 * 2 ** ((note - 69) / 12);
    const now = this.ctx.currentTime;
    // Advance muted layers with the same note so mix/bypass can change while held.
    const sources=this.layers.map(({bus,detune,output})=>{
      const source=this.ctx.createBufferSource(),envelope=this.ctx.createGain();
      source.buffer=this.cycles;
      source.loop=true;
      source.playbackRate.value=hz*this.cycles.duration;
      source.detune.value=detune+this.dragCents;
      this.activeSources.set(source,detune);
      envelope.gain.setValueAtTime(0,now);
      envelope.gain.linearRampToValueAtTime(.22*velocity/127,now+.012);
      // Only locked notes need a private frame mixer. Unlocked voices keep
      // the shared live-Scan mixer and retain the existing envelope routing.
      let lockedBus=null,lockedWeights=[];
      if(Number.isInteger(scanLock)&&scanLock>=0&&scanLock<=127){
        lockedBus=this.ctx.createChannelSplitter(shapes.length);
        lockedWeights=shapes.map((_,index)=>{
          const weight=this.weight(index,scanLock);
          if(!weight)return null;
          const gain=this.ctx.createGain();gain.gain.value=weight;
          lockedBus.connect(gain,index);gain.connect(output);return gain;
        }).filter(Boolean);
      }
      source.connect(envelope).connect(lockedBus??bus);
      source.onended=()=>{
        this.activeSources.delete(source);source.disconnect();envelope.disconnect();
        lockedBus?.disconnect();for(const gain of lockedWeights)gain.disconnect();
      };
      source.start(now);
      return {source,envelope};
    });
    return () => {
      const release = this.ctx.currentTime;
      for(const {source,envelope} of sources){
        envelope.gain.cancelAndHoldAtTime(release);
        envelope.gain.setTargetAtTime(0,release,.018);
        source.stop(release+.12);
      }
    };
  }
}
