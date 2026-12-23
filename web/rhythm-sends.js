// Browser listening models, not the stock Rhythm's preset DSP.
export const RHYTHM_SENDS = Object.freeze(["delay", "reverb"]);
export const DEFAULT_RHYTHM_BPM = 112;
export const RHYTHM_SEND_SMOOTH = .012;
const DELAY_FEEDBACK = .28;
const DELAY_RETURN = .38;
const ROOM_RETURN = .6;
export const DEFAULT_DELAY_PRESET=11;
export const DELAY_PRESETS=Object.freeze([
 {name:"Slapback Fast",label:"SLAP F",seconds:.068},
 {name:"Slapback Slow",label:"SLAP S",seconds:.135},
 {name:"32nd Triplets",label:"1/32T",beats:1/12},
 {name:"32nd",label:"1/32",beats:1/8},
 {name:"16th Triplets",label:"1/16T",beats:1/6},
 {name:"16th",label:"1/16",beats:1/4},
 {name:"16th Ping Pong",label:"1/16 PP",beats:1/4,ping:true},
 {name:"16th Ping Pong Swung",label:"1/16 SW",beats:1/4,ping:true,swing:true},
 {name:"8th Triplets",label:"1/8T",beats:1/3},
 {name:"8th Dotted Ping Pong",label:"1/8D PP",beats:3/4,ping:true},
 {name:"Eighth-note Delay",label:"1/8",beats:1/2},
 {name:"8th Ping Pong",label:"1/8 PP",beats:1/2,ping:true},
 {name:"8th Ping Pong Swung",label:"1/8 SW",beats:1/2,ping:true,swing:true},
 {name:"4th Triplets",label:"1/4T",beats:2/3},
 {name:"4th Dotted Ping Pong Swung",label:"1/4D SW",beats:3/2,ping:true,swing:true},
 {name:"4th Ping Pong Wide",label:"1/4 PP",beats:1,ping:true,wide:true}
].map(Object.freeze));
export const DEFAULT_REVERB_PRESET=2;
// Deterministic listening models; lengths/early-reflection scales are not
// measured Rhythm firmware parameters. Preset 2 retains the original model.
export const REVERB_PRESETS=Object.freeze([
  {name:"Small Chamber",label:"CHAMBER",seconds:.22,scale:.65},
  {name:"Small Room Reverb",label:"ROOM 1",seconds:.36,scale:1},
  {name:"Small Room 2",label:"ROOM 2",seconds:.52,scale:1.17},
  {name:"Large Room",label:"L ROOM",seconds:.82,scale:1.36},
  {name:"Hall",label:"HALL",seconds:1.28,scale:1.6},
  {name:"Large Hall",label:"L HALL",seconds:1.85,scale:1.85},
  {name:"Hall Long Reflection",label:"HALL L",seconds:2.4,scale:2.1},
  {name:"Large Hall Long Reflection",label:"L HALL L",seconds:3.2,scale:2.45},
].map(Object.freeze));

function roomImpulse(ctx,preset) {
  const rate = ctx.sampleRate,{seconds,scale}=REVERB_PRESETS[preset-1];
  const frames = Math.ceil(rate * seconds);
  const impulse = ctx.createBuffer(2, frames, rate);
  for (let channel = 0; channel < 2; channel++) {
    const data = impulse.getChannelData(channel);
    // Nothing at zero: the shared return contains room reflections, never dry voice.
    const first = Math.ceil((channel ? .017 : .013) * rate * scale);
    let random = channel ? 31091 : 92009;
    for (let i = first; i < frames; i++) {
      random = (Math.imul(1664525, random) + 1013904223) >>> 0;
      const fade = (1 - (i - first) / (frames - first)) ** 3;
      data[i] = (random / 2147483648 - 1) * .004 * Math.sqrt(48000 / rate) * Math.sqrt(.36/seconds) * fade;
    }
    for (const [time, level] of [[.014,.23],[.029,.11],[.041,-.08],[.061,.045]]) {
      const index = Math.round((time + channel * .005) * rate * scale);
      data[index] += level;
    }
  }
  return impulse;
}

export class RhythmSends {
  #ctx;
  #output;
  #bpm;
  #delay;
  #room;
  #reverbPreset;
  #delayPreset;

  constructor(ctx, output, bpm, reverbPreset=DEFAULT_REVERB_PRESET,delayPreset=DEFAULT_DELAY_PRESET) {
    this.#ctx = ctx;
    this.#output = output;
    this.#bpm = bpm;
    this.#reverbPreset=reverbPreset;
    this.#delayPreset=delayPreset;
  }

  tempo(bpm) {
    if (bpm === this.#bpm) return;
    this.#bpm = bpm;
    if(this.#delay)for(const [index,node] of this.#delay.delays.entries())
      node.delayTime.setTargetAtTime(this.#delaySeconds(index),this.#ctx.currentTime,RHYTHM_SEND_SMOOTH);
  }

  reverbPreset(preset){
    if(!Number.isInteger(preset)||!REVERB_PRESETS[preset-1])throw new RangeError("Invalid reverb preset");
    if(preset===this.#reverbPreset)return;
    this.#reverbPreset=preset;
    if(this.#room)this.#room.room.buffer=roomImpulse(this.#ctx,preset);
  }

  #delaySeconds(index){
    const preset=DELAY_PRESETS[this.#delayPreset-1],base=preset.seconds??preset.beats*60/this.#bpm;
    return base*(preset.swing?(index===0?1.2:.8):1);
  }

  delayPreset(preset){
    if(!Number.isInteger(preset)||!DELAY_PRESETS[preset-1])throw new RangeError("Invalid delay preset");
    if(preset===this.#delayPreset)return;
    this.#delayPreset=preset;
    if(this.#delay){const input=this.#delay.input;this.#dropDelay();this.#buildDelay(input);}
  }

  #dropDelay(){
    if(!this.#delay)return;
    this.#delay.input.disconnect();
    for(const node of this.#delay.nodes)node.disconnect();
    this.#delay=undefined;
  }

  #buildDelay(input){
    const c=this.#ctx,preset=DELAY_PRESETS[this.#delayPreset-1],wet=c.createGain(),nodes=[wet],delays=[];
    wet.gain.value=DELAY_RETURN;wet.connect(this.#output);
    for(let i=0;i<(preset.ping?2:1);i++){
      const delay=c.createDelay(4);delay.delayTime.value=this.#delaySeconds(i);delays.push(delay);nodes.push(delay);
    }
    const feedback=(from,to)=>{
      const damping=c.createBiquadFilter(),gain=c.createGain();
      damping.type="lowpass";damping.frequency.value=Math.min(4200,.45*c.sampleRate);damping.Q.value=.55;
      gain.gain.value=preset.wide ? .38 : DELAY_FEEDBACK;
      from.connect(damping).connect(gain).connect(to);nodes.push(damping,gain);
    };
    if(preset.ping){
      const mono=c.createGain(),merge=c.createChannelMerger(2);
      mono.channelCount=1;mono.channelCountMode="explicit";
      input.connect(mono).connect(delays[0]);
      delays[0].connect(merge,0,0);delays[1].connect(merge,0,1);merge.connect(wet);
      feedback(delays[0],delays[1]);feedback(delays[1],delays[0]);nodes.push(mono,merge);
    }else{
      input.connect(delays[0]);delays[0].connect(wet);feedback(delays[0],delays[0]);
    }
    this.#delay={input,nodes,delays};
  }

  dispose() {
    // Drop returns and feedback paths, not just sends, at a project boundary.
    this.#dropDelay();
    if (this.#room) {
      const {room, wet} = this.#room;
      wet.disconnect();
      room.disconnect();
      this.#room = undefined;
    }
  }

  input(kind) {
    const c = this.#ctx;
    if (kind === "delay") {
      if(!this.#delay)this.#buildDelay(c.createGain());
      return this.#delay.input;
    }
    if (kind !== "reverb") throw new RangeError("Unknown Rhythm send");
    if (!this.#room) {
      const room = c.createConvolver(), wet = c.createGain();
      room.normalize = false;
      room.buffer = roomImpulse(c,this.#reverbPreset);
      wet.gain.value = ROOM_RETURN;
      room.connect(wet).connect(this.#output);
      this.#room = {room, wet};
    }
    return this.#room.room;
  }
}
