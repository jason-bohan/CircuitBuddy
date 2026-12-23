import {RhythmSideChain} from "./rhythm-sidechain.js";
import {DEFAULT_RHYTHM_BPM, DEFAULT_REVERB_PRESET, DEFAULT_DELAY_PRESET, DELAY_PRESETS, REVERB_PRESETS, RHYTHM_SEND_SMOOTH, RHYTHM_SENDS, RhythmSends} from "./rhythm-sends.js";

// Browser sample-lane mixer: slot identity never depends on the sample index.
const LANES = 8;
const CENTER_GAIN = Math.SQRT2;
const SMOOTH_SECONDS = .012;

export class RhythmMixer {
  #lanes = Array.from({length:LANES}, () => ({volume:100, pan:0, delay:0, reverb:0, source:0, preset:0, route:null}));

  #returns;
  #bpm = DEFAULT_RHYTHM_BPM;
  #reverbPreset=DEFAULT_REVERB_PRESET;
  #delayPreset=DEFAULT_DELAY_PRESET;

  #lane(index) {
    if (!Number.isInteger(index) || index < 0 || index >= LANES) throw new RangeError("Rhythm mixer lane must be 0–7");
    return this.#lanes[index];
  }

  set(index, mix) {
    const lane = this.#lane(index);
    const {volume = lane.volume, pan = lane.pan} = mix;
    if (!Number.isInteger(volume) || volume < 0 || volume > 127) throw new RangeError("Rhythm mixer volume must be 0–127");
    if (!Number.isFinite(pan) || pan < -1 || pan > 1) throw new RangeError("Rhythm mixer pan must be -1 to +1");
    if (lane.route) {
      const {ctx, gain, panner} = lane.route;
      const volumeAuto=Object.hasOwn(mix,"volume")&&lane.route.automatedVolume;
      const panAuto=Object.hasOwn(mix,"pan")&&lane.route.automatedPan;
      if(volume!==lane.volume||volumeAuto){
        if(volumeAuto)gain.gain.cancelScheduledValues(ctx.currentTime);
        gain.gain.setTargetAtTime(volume / 100 * CENTER_GAIN,ctx.currentTime,SMOOTH_SECONDS);
        lane.route.automatedVolume=false;
      }
      if(pan!==lane.pan||panAuto){
        if(panAuto)panner.pan.cancelScheduledValues(ctx.currentTime);
        panner.pan.setTargetAtTime(pan,ctx.currentTime,SMOOTH_SECONDS);
        lane.route.automatedPan=false;
      }
    }
    lane.volume = volume;
    lane.pan = pan;
  }

  // Pattern automation is scheduled at the lane's audio visit, even on
  // rests. The base mixer remains separate, so Stop never saves a live value.
  automate(ctx,output,index,mix,at,{replace=false}={}) {
    const lane=this.#lane(index),{volume,pan}=mix;
    if(volume!==undefined&&(!Number.isInteger(volume)||volume<0||volume>127))throw new RangeError("Invalid automated volume");
    if(pan!==undefined&&(!Number.isFinite(pan)||pan<-1||pan>1))throw new RangeError("Invalid automated pan");
    for(const kind of RHYTHM_SENDS)if(mix[kind]!==undefined&&(!Number.isInteger(mix[kind])||mix[kind]<0||mix[kind]>127))throw new RangeError("Invalid automated send");
    if(!Number.isFinite(at))throw new RangeError("Invalid automation time");
    this.input(ctx,output,index);
    const route=lane.route,t=Math.max(ctx.currentTime,at);
    if(volume!==undefined){
      if(replace)route.gain.gain.cancelScheduledValues(t);
      route.gain.gain.setTargetAtTime(volume/100*CENTER_GAIN,t,SMOOTH_SECONDS);route.automatedVolume=true;
    }
    if(pan!==undefined){
      if(replace)route.panner.pan.cancelScheduledValues(t);
      route.panner.pan.setTargetAtTime(pan,t,SMOOTH_SECONDS);route.automatedPan=true;
    }
    for(const kind of RHYTHM_SENDS){
      if(mix[kind]===undefined)continue;
      this.#setTap(route,kind,lane[kind],false,true);
      const param=route.taps[kind].gain;
      if(replace)param.cancelScheduledValues(t);
      param.setTargetAtTime(mix[kind]/127,t,RHYTHM_SEND_SMOOTH);route.automatedSends.add(kind);
    }
  }

  resetAutomation() {
    for(const lane of this.#lanes){
      const route=lane.route;if(!route)continue;
      const now=route.ctx.currentTime;
      if(route.automatedVolume){
        route.gain.gain.cancelScheduledValues(now);
        route.gain.gain.setTargetAtTime(lane.volume/100*CENTER_GAIN,now,SMOOTH_SECONDS);
        route.automatedVolume=false;
      }
      if(route.automatedPan){
        route.panner.pan.cancelScheduledValues(now);
        route.panner.pan.setTargetAtTime(lane.pan,now,SMOOTH_SECONDS);
        route.automatedPan=false;
      }
      for(const kind of route.automatedSends){
        const param=route.taps[kind].gain;
        param.cancelScheduledValues(now);param.setTargetAtTime(lane[kind]/127,now,RHYTHM_SEND_SMOOTH);
      }
      route.automatedSends.clear();
    }
  }

  setSends(index, sends) {
    const lane = this.#lane(index);
    const {delay = lane.delay, reverb = lane.reverb} = sends;
    if (![delay,reverb].every(value => Number.isInteger(value) && value >= 0 && value <= 127)) {
      throw new RangeError("Rhythm sends must be 0–127");
    }
    for (const [kind, value] of Object.entries({delay,reverb})) {
      const route=lane.route,automated=Object.hasOwn(sends,kind)&&route?.automatedSends.has(kind);
      if (value === lane[kind]&&!automated) continue;
      if (route){
        if(automated){route.taps[kind].gain.cancelScheduledValues(route.ctx.currentTime);route.automatedSends.delete(kind);}
        this.#setTap(route, kind, value, true);
      }
      lane[kind] = value;
    }
  }

  setSideChain(index, {source,preset}) {
    const lane=this.#lane(index);
    if(!Number.isInteger(source)||source<0||source>=LANES||!Number.isInteger(preset)||preset<0||preset>7)
      throw new RangeError("Rhythm Side Chain source and preset must be 0–7");
    if(lane.source===source&&lane.preset===preset)return;
    lane.source=source;lane.preset=preset;
    if(lane.route)this.#configureSideChain(lane.route,preset);
  }

  #configureSideChain(route,preset) {
    const {ctx,gain,panner}=route;
    if(route.sideChain){
      route.sideChain.clear(preset);
      if(preset)return;
      gain.disconnect(route.duck);
      route.duck.disconnect();
      route.duck=route.sideChain=null;
      gain.connect(panner);
    }else if(preset){
      const duck=ctx.createGain();
      gain.disconnect(panner);
      gain.connect(duck).connect(panner);
      route.duck=duck;
      route.sideChain=new RhythmSideChain(ctx,duck.gain,preset);
    }
  }

  triggerSideChain(ctx, output, source, at) {
    const cancel=[];
    this.#lanes.forEach((lane,index)=>{
      if(!lane.preset||lane.source!==source)return;
      this.input(ctx,output,index);
      cancel.push(lane.route.sideChain.trigger(at));
    });
    return cancel.length?()=>cancel.forEach(fn=>fn()):null;
  }

  resetSideChains() {
    for(const lane of this.#lanes)lane.route?.sideChain?.clear();
  }

  setDelayPreset(preset){
    if(!Number.isInteger(preset)||!DELAY_PRESETS[preset-1])throw new RangeError("Invalid delay preset");
    this.#delayPreset=preset;this.#returns?.delayPreset(preset);
  }

  setReverbPreset(preset){
    if(!Number.isInteger(preset)||!REVERB_PRESETS[preset-1])throw new RangeError("Invalid reverb preset");
    this.#reverbPreset=preset;
    this.#returns?.reverbPreset(preset);
  }

  resetSends() {
    for (const lane of this.#lanes) {
      lane.delay = lane.reverb = 0;
      if (!lane.route) continue;
      const {panner, taps} = lane.route;
      for (const tap of Object.values(taps)) {
        panner.disconnect(tap);
        tap.disconnect();
      }
      lane.route.taps = {};
      lane.route.automatedSends.clear();
    }
    this.#returns?.dispose();
    this.#returns = undefined;
  }

  tempo(bpm) {
    if (!Number.isFinite(bpm)) return;
    this.#bpm = Math.max(40, Math.min(240, bpm));
    this.#returns?.tempo(this.#bpm);
  }

  #setTap(route, kind, value, smooth, force=false) {
    const {ctx, output, panner, taps} = route;
    if (!taps[kind]) {
      if (!value&&!force) return;  // dry-only lanes do not allocate wet nodes
      this.#returns ??= new RhythmSends(ctx, output, this.#bpm,this.#reverbPreset,this.#delayPreset);
      const tap = ctx.createGain();
      tap.gain.value = smooth ? 0 : value / 127;
      panner.connect(tap).connect(this.#returns.input(kind));
      taps[kind] = tap;
    }
    if (smooth) taps[kind].gain.setTargetAtTime(value / 127, ctx.currentTime, RHYTHM_SEND_SMOOTH);
  }

  // Manual muted-step previews own their transient gain/pan/send taps. They
  // share wet returns but never schedule changes on the persistent lane.
  previewInput(ctx,output,index,mix){
    const lane=this.#lane(index),{volume=lane.volume,pan=lane.pan,delay=lane.delay,reverb=lane.reverb}=mix;
    if(!Number.isInteger(volume)||volume<0||volume>127||!Number.isFinite(pan)||pan<-1||pan>1||
       ![delay,reverb].every(value=>Number.isInteger(value)&&value>=0&&value<=127))throw new RangeError("Invalid preview mix");
    const gain=ctx.createGain(),panner=ctx.createStereoPanner();
    gain.gain.value=volume/100*CENTER_GAIN;panner.pan.value=pan;
    gain.connect(panner).connect(output);
    const route={ctx,output,gain,panner,taps:{}};
    this.#setTap(route,"delay",delay,false);this.#setTap(route,"reverb",reverb,false);
    return {input:gain,dispose(){
      gain.disconnect();panner.disconnect();
      for(const tap of Object.values(route.taps))tap.disconnect();
    }};
  }

  input(ctx, output, index) {
    const lane = this.#lane(index);
    if (!lane.route) {
      const gain = ctx.createGain(), panner = ctx.createStereoPanner();
      // The older mono dry path copied full level to both channels. A mono
      // Web Audio panner is equal-power, down 3 dB in each channel at center.
      // Compensate once to preserve the old center; a hard pan is +3 dB in
      // its only active channel relative to center. This is a browser pan law.
      gain.gain.value = lane.volume / 100 * CENTER_GAIN;
      panner.pan.value = lane.pan;
      gain.connect(panner).connect(output);
      lane.route = {ctx, output, gain, panner, taps:{}, automatedSends:new Set(), duck:null, sideChain:null};
      this.#configureSideChain(lane.route,lane.preset);
      for (const kind of RHYTHM_SENDS) this.#setTap(lane.route, kind, lane[kind], false);
    }
    return lane.route.gain;
  }
}
