import {Chorus} from "./chorus.js";

export const macroNames=["Attack","Decay","Sustain","Release","Cutoff","Resonance","Filter Env.","Bloom"];
export const macroColors=["#63c3ef","#da86dc","#6bd6a6","#f38e7f","#58d1c3","#e1aa61","#ac97f5","#fa819f"];
export const controlNames=[...macroNames,"Reverb","Delay","Compressor","Pitch","Mod","Chorus","Cassette","Spinner","Freeze"];
export const defaultPatch=[0,30,100,30,100,0,0,0,0,0,0,50,0,0,0,0,0];
export const validPatch=p=>Array.isArray(p)&&p.length===17&&p.every((v,i)=>
  Number.isInteger(v)&&v>=0&&v<=100&&(i<13||v===0||v===100));
export function controlValue(i,v,factoryMacros=false){
  if(factoryMacros && i<8)return v+"%";
  if(i>=13)return v?"On":"Off";
  if(i===11)return ((v-50)*.04).toFixed(2)+" st";
  if(i===4)return Math.round(80*240**(v/100))+" Hz";
  return v+"%";
}
const smoothing=(param,v,t)=>param.setTargetAtTime(v,t,.015);

// One pad-only effects return shared by live and sequenced voices.
export class PadEffects {
  constructor(c,out){
    this.c=c;
    const gain=(v=1)=>{const g=c.createGain();g.gain.value=v;return g;};
    this.input=gain();this.bright=c.createBiquadFilter();this.bright.type="highshelf";this.bright.frequency.value=2200;this.input.connect(this.bright);this.pan=c.createStereoPanner();
    this.spin=c.createOscillator();this.spin.frequency.value=.7;this.spinGain=gain(0);
    this.spin.connect(this.spinGain).connect(this.pan.pan);this.spin.start();
    this.vibrato=c.createOscillator();this.vibrato.frequency.value=5.3;this.vibratoDepth=gain(0);
    this.vibrato.connect(this.vibratoDepth);this.vibrato.start();
    this.flutter=c.createOscillator();this.flutter.frequency.value=8.7;this.flutterDepth=gain(0);
    this.flutter.connect(this.flutterDepth);this.flutter.start();
    this.clean=gain();this.tape=gain(0);
    const drive=c.createWaveShaper(),tone=c.createBiquadFilter();
    drive.curve=Float32Array.from({length:1025},(_,i)=>Math.tanh(2.8*(i/512-1))*.68);
    tone.frequency.value=4300;
    this.bright.connect(this.clean).connect(this.pan);
    this.bright.connect(drive).connect(tone).connect(this.tape).connect(this.pan);
    const post=gain();this.chorus=new Chorus(c,post);this.pan.connect(this.chorus.input);
    const sum=gain();post.connect(sum);
    const echo=c.createDelay(2),feedback=gain(.35);this.echo=gain(0);this.delay=echo;
    post.connect(echo).connect(feedback).connect(echo);echo.connect(this.echo).connect(sum);
    const verb=c.createConvolver(),n=Math.floor(c.sampleRate*1.45),impulse=c.createBuffer(2,n,c.sampleRate);
    let seed=2026;
    for(let ch=0;ch<2;ch++){const a=impulse.getChannelData(ch);for(let j=0;j<n;j++){
      seed=(Math.imul(seed,1664525)+1013904223)>>>0;a[j]=(seed/2147483648-1)*(1-j/n)**3;
    }}
    verb.buffer=impulse;this.reverb=gain(0);post.connect(verb).connect(this.reverb).connect(sum);
    const memory=c.createDelay(1);memory.delayTime.value=.18;
    this.capture=gain(1);this.regen=gain(0);this.frozen=gain(0);
    post.connect(this.capture).connect(memory).connect(this.regen).connect(memory);
    memory.connect(this.frozen).connect(sum);
    const compressor=c.createDynamicsCompressor();compressor.threshold.value=-26;compressor.ratio.value=6;
    this.dry=gain(1);this.comp=gain(0);sum.connect(this.dry).connect(out);sum.connect(compressor).connect(this.comp).connect(out);
  }
  setBloom(value,t){
    smoothing(this.flutterDepth.gain,value*.28,t);
    smoothing(this.bright.gain,9*value/100,t);
  }
  apply(p,bpm,updateBloom=true){
    const t=this.c.currentTime;
    for(const [node,value] of [[this.reverb,p[8]/100*.8],[this.echo,p[9]/100*.65],
      [this.dry,1-p[10]/100],[this.comp,p[10]/100],[this.vibratoDepth,p[12]*.65],
      [this.clean,1-p[14]/100],[this.tape,p[14]/100],[this.spinGain,p[15]/100*.9],
      [this.capture,1-p[16]/100],[this.regen,p[16]/100],[this.frozen,p[16]/100*.75]])smoothing(node.gain,value,t);
    if(updateBloom)this.setBloom(p[7],t);
    smoothing(this.delay.delayTime,45/bpm,t);
    this.chorus.set({on:!!p[13],mode:0,tone:78});
  }
  attack(voice,p,velocity,at){
    const {source,gain,filter}=voice;
    voice.level=.45*velocity/127;
    this.vibratoDepth.connect(source.detune);this.flutterDepth.connect(source.detune);
    source.detune.setValueAtTime((p[11]-50)*4,at);
    gain.gain.setValueAtTime(0,at);
    const peak=at+.002+1.8*(p[0]/100)**2;
    gain.gain.linearRampToValueAtTime(voice.level,peak);
    gain.gain.setTargetAtTime(voice.level*p[2]/100,peak,.01+.7*(p[1]/100)**2);
    filter.Q.value=.707+p[5]*.17;
    const cutoff=80*240**(p[4]/100);
    filter.frequency.setValueAtTime(Math.min(20000,cutoff*2**(p[6]/25)),at);
    filter.frequency.setTargetAtTime(cutoff,peak,.04+.7*p[1]/100);
  }
  edit(voice,p,i,t=this.c.currentTime){
    if(i===11)smoothing(voice.source.detune,(p[11]-50)*4,t);
    if(i===4||i===6){voice.filter.frequency.cancelAndHoldAtTime(t);smoothing(voice.filter.frequency,Math.min(20000,80*240**(p[4]/100)*2**(p[6]/50)),t);}
    if(i===5)smoothing(voice.filter.Q,.707+p[5]*.17,t);
    if(i===2){voice.gain.gain.cancelAndHoldAtTime(t);smoothing(voice.gain.gain,voice.level*p[2]/100,t);}
  }
  detach(source){this.vibratoDepth.disconnect(source.detune);this.flutterDepth.disconnect(source.detune);}
  dispose(){
    this.dry.disconnect();this.comp.disconnect();this.spin.stop();this.vibrato.stop();
    this.flutter.stop();this.chorus.lfo.stop();this.regen.disconnect();
  }
}
