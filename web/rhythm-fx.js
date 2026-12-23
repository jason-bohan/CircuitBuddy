// Stereo listening models for the emulator. CC numbers follow the Rhythm programmer's reference.
class RhythmGridFX extends AudioWorkletProcessor {
  constructor(){
    super();
    this.cc=0;this.gaterStart=null;this.gaterDivision=4;
    this.repeatArmed=false;this.repeatStart=null;this.repeatDivision=4;this.repeatLength=0;this.repeatHistoryFloor=0;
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
    this.frame=0;this.phase=0;
    this.port.onmessage=({data})=>{
      if(data.bpm){this.beat=Math.round(sampleRate*60/data.bpm);return;}
      if(data.repeatHistoryReset===true){
        // Project LOAD/Clear/Undo retires captured performance audio and history eligibility.
        // Do not clear legacy FX's separate rolling-history semantics.
        this.repeatArmed=false;this.repeatStart=null;this.repeatHistoryFloor=this.frame;
        this.reverseArmed=false;this.reverseStart=null;
        return;
      }
      if(typeof data.performanceBeatRepeat==="boolean"){
        if(!data.performanceBeatRepeat){this.repeatArmed=false;this.repeatStart=null;}
        else{
          const division=[1,2,3,4,6,8].includes(data.repeatDivision)?data.repeatDivision:4;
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
          const division=data.reverserDivision===4?4:1;
          if(!this.reverseArmed||this.reverseDivision!==division){
            this.reverseArmed=true;this.reverseStart=null;this.reverseDivision=division;
            this.reverseLength=Math.min(this.size,Math.max(1,Math.round(this.beat/division)));
          }
        }
        return;
      }
      if(typeof data.performancePhaser==="boolean"){
        const variant=data.performancePhaser?(data.phaserVariant===2?2:1):0;
        if(variant!==this.phaserVariant){
          this.phaserVariant=variant;this.phaserFeedback.fill(0);
          for(const state of this.phaserState)state.fill(0);
        }
        return;
      }
      if(typeof data.performanceGater==="boolean"){
        if(!data.performanceGater)this.gaterStart=null;
        else {
          const division=[1,2,4,8].includes(data.gaterDivision)?data.gaterDivision:4;
          if(this.gaterStart===null||this.gaterDivision!==division)this.gaterStart=this.frame;
          this.gaterDivision=division;
        }
        return;
      }
      if(data.value===1)this.cc=data.cc;
      else if(this.cc===data.cc)this.cc=0;
    };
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
  process(inputs,outputs){
    const input=inputs[0],out=outputs[0];
    const performing=this.gaterStart!==null,cc=performing?44:(this.repeatArmed||this.reverseArmed||this.phaserVariant)?0:this.cc;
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
      const lfo=cc===46||cc===56||cc===60||this.phaserVariant?Math.sin(this.phase):0;
      this.phase=(this.phase+Math.PI/this.beat)%(2*Math.PI);
      for(let ch=0;ch<out.length;ch++){
        const x=(input[ch]||input[0])?.[i]||0,h=this.history[ch];
        h[pos]=x;
        let y=repeatIndex<0?x:this.repeat[ch][repeatIndex];
        // Reverser receives Repeat's output continuously. Each completed prior
        // segment runs backwards once, then the next newer segment takes over.
        const reverse=this.reverseHistory[ch];
        reverse[reversePos]=y;
        if(reverseIndex>=0)y=reverse[reverseIndex];
        // Stock listening model: a four-stage, tempo-modulated all-pass path.
        // The heavy preset has wider modulation, a wetter blend and feedback.
        // Its state is independent of legacy FX and unaffected by Gater holds.
        if(this.phaserVariant){
          const heavy=this.phaserVariant===2,a=.62+(heavy?.32:.18)*lfo;
          const state=this.phaserState[ch],wet=heavy?.5:.35;
          let z=y+(heavy?.16:0)*this.phaserFeedback[ch];
          for(let j=0;j<state.length;j++){const next=state[j]-a*z;state[j]=z+a*next;z=next;}
          this.phaserFeedback[ch]=z;y=(1-wet)*y+wet*z;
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
    }
    return true;
  }
}
registerProcessor("rhythm-grid-fx",RhythmGridFX);
