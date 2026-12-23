// Stereo listening models for the emulator. CC numbers follow the Rhythm programmer's reference.
const autoFilterDefaults={rate:4,shape:0,depth:40,type:0,frequency:80,resonance:63};
const autoFilterBars=[1/16,1/8,1/4,1/2,1,2,4];
const autoFilterLimits={rate:6,shape:3,depth:100,type:2,frequency:100,resonance:100};
const phaserDefaults=variant=>({rate:3,depth:variant===2?80:45,feedback:variant===2?20:0,centre:60});
const vinylDefaults=variant=>({wobble:variant===2?80:25,crackle:variant===2?100:25,hiss:variant===2?90:20,filter:variant===2?70:30});
class RhythmGridFX extends AudioWorkletProcessor {
  constructor(){
    super();
    this.cc=0;this.gaterStart=null;this.gaterDivision=4;
    this.repeatArmed=false;this.repeatStart=null;this.repeatDivision=4;this.repeatLength=0;this.repeatHistoryFloor=0;this.repeatMix=1;
    this.beat=Math.round(sampleRate*60/112);
    this.size=Math.ceil(sampleRate*2);
    this.history=[new Float32Array(this.size),new Float32Array(this.size)];
    this.repeat=[new Float32Array(this.size),new Float32Array(this.size)];
    this.reverseArmed=false;this.reverseStart=null;this.reverseDivision=1;this.reverseLength=0;
    // Read the previous segment backwards while writing the next forwards.
    // Two maximum-length segments prevent write/read overlap at slow tempos.
    this.reverseSize=this.size*2;
    this.reverseHistory=[new Float32Array(this.reverseSize),new Float32Array(this.reverseSize)];
    this.low=[0,0];this.held=[0,0];
    this.phaseState=[new Float32Array(4),new Float32Array(4)];
    this.phaserVariant=0;this.phaserState=[new Float32Array(4),new Float32Array(4)];this.phaserFeedback=[0,0];
    this.phaserSettings=phaserDefaults(1);this.phaserPhase=0;
    this.autoFilterActive=false;this.autoFilterPhase=0;this.autoFilterState=[new Float64Array(2),new Float64Array(2)];
    this.setAutoFilterParameters(autoFilterDefaults);
    this.digitiseActive=false;this.digitiseAge=0;this.digitiseHeld=[0,0];this.digitiseHoldFrames=6;this.digitiseLevels=32;
    this.vinylVariant=0;this.vinylAge=0;
    this.vinylSize=Math.ceil(sampleRate*.028)+2;
    this.vinylHistory=[new Float32Array(this.vinylSize),new Float32Array(this.vinylSize)];
    this.vinylBass=[0,0];this.vinylTone=[0,0];this.vinylCrackle=[0,0];
    this.vinylSeed=new Uint32Array(2);
    this.vinylHighPass=0;this.vinylLowPass=0;this.setVinylParameters(vinylDefaults(1));
    this.frame=0;this.phase=0;
    this.port.onmessage=({data})=>{
      if(data.bpm){this.beat=Math.round(sampleRate*60/data.bpm);return;}
      if(data.repeatHistoryReset===true){
        // Project LOAD/Clear/Undo retires captured performance audio and history eligibility.
        // Do not clear legacy FX's separate rolling-history semantics.
        this.repeatArmed=false;this.repeatStart=null;this.repeatHistoryFloor=this.frame;this.repeatMix=1;
        this.reverseArmed=false;this.reverseStart=null;
        this.resetAutoFilter(false);this.setAutoFilterParameters(autoFilterDefaults);
        this.vinylVariant=0;this.setVinylParameters(vinylDefaults(1));this.digitiseActive=false;this.digitiseAge=0;this.digitiseHeld.fill(0);this.digitiseHoldFrames=6;this.digitiseLevels=32;
        return;
      }
      if(Number.isFinite(data.repeatMix)){this.repeatMix=Math.max(0,Math.min(100,data.repeatMix))/100;return;}
      if(typeof data.performanceBeatRepeat==="boolean"){
        if(!data.performanceBeatRepeat){this.repeatArmed=false;this.repeatStart=null;}
        else{
          const division=[1,1.5,2,3,4,6,8,12].includes(data.repeatDivision)?data.repeatDivision:4;
          if(!this.repeatArmed||this.repeatDivision!==division){
            this.repeatArmed=true;this.repeatStart=null;this.repeatDivision=division;
            this.repeatLength=Math.min(this.size,Math.max(1,Math.round(this.beat/division)));
          }
        }
        return;
      }
      if(typeof data.performanceReverser==="boolean"){
        if(!data.performanceReverser){this.reverseArmed=false;this.reverseStart=null;}
        else{
          const division=[1,2,4,8].includes(data.reverserDivision)?data.reverserDivision:1;
          if(!this.reverseArmed||this.reverseDivision!==division){
            this.reverseArmed=true;this.reverseStart=null;this.reverseDivision=division;
            this.reverseLength=Math.min(this.size,Math.max(1,Math.round(this.beat/division)));
          }
        }
        return;
      }
      if(data.phaserParameters){
        const values=data.phaserParameters;
        if(["rate","depth","feedback","centre"].every(key=>Number.isInteger(values[key])&&values[key]>=0&&values[key]<=(key==="rate"?6:100)))
          this.phaserSettings={...values};
        return;
      }
      if(typeof data.performancePhaser==="boolean"){
        const variant=data.performancePhaser?(data.phaserVariant===2?2:1):0;
        if(variant!==this.phaserVariant){
          this.phaserVariant=variant;this.phaserFeedback.fill(0);this.phaserSettings=phaserDefaults(variant);this.phaserPhase=this.phase/(2*Math.PI);
          for(const state of this.phaserState)state.fill(0);
        }
        return;
      }
      if(data.vinylParameters){
        const values=data.vinylParameters;
        if(["wobble","crackle","hiss","filter"].every(key=>Number.isInteger(values[key])&&values[key]>=0&&values[key]<=100))
          this.setVinylParameters(values);
        return;
      }
      if(typeof data.performanceVinyl==="boolean"){
        const variant=data.performanceVinyl?(data.vinylVariant===2?2:1):0;
        if(variant!==this.vinylVariant){
          this.vinylVariant=variant;this.vinylAge=0;
          this.vinylBass.fill(0);this.vinylTone.fill(0);this.vinylCrackle.fill(0);
          this.vinylSeed[0]=0x51c1733;this.vinylSeed[1]=0x2e817914;
          this.setVinylParameters(vinylDefaults(variant));
        }
        return;
      }
      if(data.autoFilterParameters){
        const values=data.autoFilterParameters;
        if(Object.keys(autoFilterLimits).every(key=>Number.isInteger(values[key])&&values[key]>=0&&values[key]<=autoFilterLimits[key]))
          this.setAutoFilterParameters(values);
        return;
      }
      if(typeof data.performanceAutoFilter==="boolean"){
        if(data.performanceAutoFilter!==this.autoFilterActive)this.resetAutoFilter(data.performanceAutoFilter);
        return;
      }
      if(data.digitiseParameters){
        const {sampleReduction,bitcrush}=data.digitiseParameters;
        if(Number.isInteger(sampleReduction)&&sampleReduction>=0&&sampleReduction<=100&&Number.isInteger(bitcrush)&&bitcrush>=0&&bitcrush<=100){
          // Simulator listening curve: 50/50 preserves the previously shipped
          // six-frame, 1/32 amplitude quantisation. Zero independently bypasses.
          const frames=1+Math.round(sampleReduction/10);
          const levels=bitcrush===0?0:2**Math.max(1,Math.round(10-bitcrush/10));
          if(frames!==this.digitiseHoldFrames||levels!==this.digitiseLevels){
            this.digitiseHoldFrames=frames;this.digitiseLevels=levels;this.digitiseAge=0;
          }
        }
        return;
      }
      if(typeof data.performanceDigitise==="boolean"){
        if(data.performanceDigitise!==this.digitiseActive){
          this.digitiseActive=data.performanceDigitise;this.digitiseAge=0;this.digitiseHeld.fill(0);
        }
        return;
      }
      if(typeof data.performanceGater==="boolean"){
        if(!data.performanceGater)this.gaterStart=null;
        else {
          const division=[1,1.5,2,3,4,6,8,12].includes(data.gaterDivision)?data.gaterDivision:4;
          if(this.gaterStart===null||this.gaterDivision!==division)this.gaterStart=this.frame;
          this.gaterDivision=division;
        }
        return;
      }
      if(data.value===1)this.cc=data.cc;
      else if(this.cc===data.cc)this.cc=0;
    };
  }
  setVinylParameters(values){
    const heavy=this.vinylVariant===2,defaults=vinylDefaults(this.vinylVariant);
    const scale=values.filter/defaults.filter;
    if(!values.filter||!this.vinylSettings?.filter){this.vinylBass.fill(0);this.vinylTone.fill(0);}
    this.vinylSettings={...values};
    // Listening-model calibration retains the original light/heavy presets.
    this.vinylWow=(heavy?.0035:.0011)*values.wobble/defaults.wobble;
    this.vinylFlutter=(heavy?.00028:.00007)*values.wobble/defaults.wobble;
    this.vinylHissGain=values.hiss*.0001;
    this.vinylCrackleRate=.32*values.crackle;
    this.vinylCrackleGain=(heavy?.065:.022)*values.crackle/defaults.crackle;
    if(!values.crackle)this.vinylCrackle.fill(0);
    this.vinylHighPass=1-Math.exp(-2*Math.PI*(heavy?140:50)*scale/sampleRate);
    this.vinylLowPass=scale?1-Math.exp(-2*Math.PI*Math.min(sampleRate*.45,(heavy?3000:6500)/scale)/sampleRate):1;
  }
  setAutoFilterParameters(values){
    this.autoFilterSettings={...values};
    // Browser calibration: frequency 80/depth 40 reproduces 350–3600 Hz.
    this.autoFilterCenter=50*39.5**(values.frequency/80);
    this.autoFilterSweep=this.autoFilterCenter*(1625/1975)*(values.depth/40);
    const resonance=values.resonance;
    this.autoFilterDamping=1/(resonance<=63?.5+(.707-.5)*resonance/63:.707+(4-.707)*(resonance-63)/37);
  }
  resetAutoFilter(active){
    this.autoFilterActive=active;this.autoFilterPhase=0;
    for(const state of this.autoFilterState)state.fill(0);
  }
  captureRepeat(){
    const n=this.repeatLength, start=(this.frame+this.size-n)%this.size;
    const first=Math.min(n,this.size-start);
    for(let ch=0;ch<2;ch++){
      // Freeze the dry stereo segment rather than rereading a mutable ring
      // after more than its two seconds of history have elapsed.
      this.repeat[ch].set(this.history[ch].subarray(start,start+first),0);
      if(first<n)this.repeat[ch].set(this.history[ch].subarray(0,n-first),first);
    }
    this.repeatStart=this.frame;
  }
  vinylRandom(ch){
    return (this.vinylSeed[ch]=(Math.imul(this.vinylSeed[ch],1664525)+1013904223)>>>0)/4294967296;
  }
  process(inputs,outputs){
    const input=inputs[0],out=outputs[0];
    const performing=this.gaterStart!==null,cc=performing?44:(this.repeatArmed||this.reverseArmed||this.phaserVariant||this.vinylVariant||this.digitiseActive||this.autoFilterActive)?0:this.cc;
    const slice=Math.max(1,Math.round(this.beat/(performing?this.gaterDivision:4)));
    for(let i=0;i<out[0].length;i++,this.frame++){
      if(this.repeatArmed&&this.repeatStart===null&&this.frame-this.repeatHistoryFloor>=this.repeatLength)this.captureRepeat();
      const repeatIndex=this.repeatStart===null?-1:(this.frame-this.repeatStart)%this.repeatLength;
      if(this.reverseArmed&&this.frame-this.repeatHistoryFloor>=this.reverseLength){
        if(this.reverseStart===null||this.frame-this.reverseStart>=this.reverseLength)this.reverseStart=this.frame;
      }
      const reversePos=this.frame%this.reverseSize;
      const reverseIndex=this.reverseStart===null?-1:
        (this.reverseStart-1-(this.frame-this.reverseStart)+this.reverseSize)%this.reverseSize;
      const pos=this.frame%this.size,within=(performing?this.frame-this.gaterStart:this.frame)%slice;
      const lfo=cc===46||cc===56||cc===60?Math.sin(this.phase):0;
      const phaseLfo=this.phaserVariant?Math.sin(2*Math.PI*this.phaserPhase):0;
      if(this.phaserVariant)this.phaserPhase=(this.phaserPhase+1/(4*this.beat*autoFilterBars[this.phaserSettings.rate]))%1;
      this.phase=(this.phase+Math.PI/this.beat)%(2*Math.PI);
      const vinylHeavy=this.vinylVariant===2,age=this.vinylAge;
      let delayInt=0,frac=0,vinylPos=0,vinylAt=0;
      if(this.vinylVariant){
        // A modulated fractional delay gives real wow and flutter. Do not
        // compute it on the dry path, and read only this activation's input.
        const delay=sampleRate*(.009+this.vinylWow*Math.sin(2*Math.PI*.71*age/sampleRate)+
          this.vinylFlutter*Math.sin(2*Math.PI*5.3*age/sampleRate));
        delayInt=Math.floor(delay);frac=delay-delayInt;vinylPos=this.frame%this.vinylSize;
        vinylAt=(vinylPos+this.vinylSize-delayInt)%this.vinylSize;
        this.vinylAge++;
      }
      let a1=0,a2=0,a3=0;
      if(this.autoFilterActive){
        // Tempo-relative shape; edits retain phase. A topology-preserving
        // state-variable filter has stable LP/BP/HP outputs at high Q.
        const {shape,rate}=this.autoFilterSettings,phase=this.autoFilterPhase;
        const lfo=shape===1?(phase<.5?0:1):shape===2?phase:shape===3?1-phase:1-Math.abs(2*phase-1);
        const cutoff=Math.max(30,Math.min(sampleRate*.45,this.autoFilterCenter+(2*lfo-1)*this.autoFilterSweep));
        const g=Math.tan(Math.PI*cutoff/sampleRate),k=this.autoFilterDamping;
        a1=1/(1+g*(g+k));a2=g*a1;a3=g*a2;
        this.autoFilterPhase=(phase+1/(4*this.beat*autoFilterBars[rate]))%1;
      }
      for(let ch=0;ch<out.length;ch++){
        const x=(input[ch]||input[0])?.[i]||0,h=this.history[ch];
        h[pos]=x;
        let y=repeatIndex<0?x:x*(1-this.repeatMix)+this.repeat[ch][repeatIndex]*this.repeatMix;
        // Reverser receives Repeat's output continuously. Each completed prior
        // segment runs backwards once, then the next newer segment takes over.
        const reverse=this.reverseHistory[ch];
        reverse[reversePos]=y;
        if(reverseIndex>=0)y=reverse[reverseIndex];
        // Stock listening model: a four-stage, tempo-modulated all-pass path.
        // The heavy preset has wider modulation, a wetter blend and feedback.
        // Its state is independent of legacy FX and unaffected by Gater holds.
        if(this.phaserVariant){
          const heavy=this.phaserVariant===2,{depth,feedback,centre}=this.phaserSettings;
          const a=Math.max(-.95,Math.min(.95,.15+.47*centre/60+.004*depth*phaseLfo));
          const state=this.phaserState[ch],wet=heavy?.5:.35;
          let z=y+.008*feedback*this.phaserFeedback[ch];
          for(let j=0;j<state.length;j++){const next=state[j]-a*z;state[j]=z+a*next;z=next;}
          this.phaserFeedback[ch]=z;y=(1-wet)*y+wet*z;
        }
        if(this.vinylVariant){
          // Separate stereo state, with no previous-project audio accessible
          // until this activation has filled the needed fraction of the delay.
          const tape=this.vinylHistory[ch];tape[vinylPos]=y;
          if(age>=delayInt+1)y=(1-frac)*tape[vinylAt]+frac*tape[(vinylAt+this.vinylSize-1)%this.vinylSize];
          this.vinylBass[ch]+=this.vinylHighPass*(y-this.vinylBass[ch]);
          this.vinylTone[ch]+=this.vinylLowPass*(y-this.vinylBass[ch]-this.vinylTone[ch]);
          const hiss=(2*this.vinylRandom(ch)-1)*this.vinylHissGain;
          if(this.vinylRandom(ch)<this.vinylCrackleRate/sampleRate)
            this.vinylCrackle[ch]+=(this.vinylRandom(ch)<.5?-1:1)*this.vinylCrackleGain;
          this.vinylCrackle[ch]*=vinylHeavy?.93:.88;
          y=(vinylHeavy?.87:.95)*this.vinylTone[ch]+hiss+this.vinylCrackle[ch];
        }
        if(this.autoFilterActive){
          const state=this.autoFilterState[ch];
          const v3=y-state[1],band=a1*state[0]+a2*v3,low=state[1]+a2*state[0]+a3*v3;
          state[0]=2*band-state[0];state[1]=2*low-state[1];
          const type=this.autoFilterSettings.type;
          y=type===0?low:type===1?band:y-this.autoFilterDamping*band-low;
        }
        // Stock custom Digitise listening model: independently quantise the
        // current stereo mix and hold it for six frames. Its phase is local
        // to activation; other performance effects do not reset it.
        if(this.digitiseActive){
          if(this.digitiseAge%this.digitiseHoldFrames===0)this.digitiseHeld[ch]=this.digitiseLevels?Math.round(y*this.digitiseLevels)/this.digitiseLevels:y;
          y=this.digitiseHeld[ch];
        }
        switch(cc){
          case 39:
            if(Math.floor(this.frame/slice)%2)y=h[(pos+this.size-slice)%this.size];
            break;
          case 42:
            y=h[(pos+this.size-1-2*within)%this.size];
            break;
          case 44:
            y*=Math.max(0,Math.min(1,performing&&this.frame-this.gaterStart<slice?1:within/32,(slice*.58-within)/32));
            break;
          case 46:
            this.low[ch]+=(.015+.22*(1+lfo))*(x-this.low[ch]);y=this.low[ch];break;
          case 53:
            if(this.frame%6===0)this.held[ch]=Math.round(x*32)/32;
            y=this.held[ch];break;
          case 56:{
            const a=.65+lfo*.25,state=this.phaseState[ch];
            for(let j=0;j<state.length;j++){const next=state[j]-a*y;state[j]=y+a*next;y=next;}
            y=(x+y)*.5;break;
          }
          case 60:{
            const delay=Math.round(sampleRate*(.003+.001*lfo));
            y=.85*h[(pos+this.size-delay)%this.size];
            if(Math.random()<.00035)y+=(Math.random()-.5)*.07;
            break;
          }
        }
        out[ch][i]=y;
      }
      if(this.digitiseActive)this.digitiseAge++;
    }
    return true;
  }
}
registerProcessor("rhythm-grid-fx",RhythmGridFX);
