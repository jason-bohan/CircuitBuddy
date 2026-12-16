const tau=2*Math.PI;
const unit=(value)=>Number.isFinite(value)?Math.max(0,Math.min(1,value)):0;

// Independent stereo delay lines. Slow wow is shared; faster flutter has
// opposite phase on the two channels. No random noise or feedback is added.
export class Tape {
  constructor(rate){
    this.rate=rate;
    this.length=Math.ceil(.024*rate)+2;
    this.lines=[new Float32Array(this.length),new Float32Array(this.length)];
    this.head=0;this.wowPhase=0;this.flutterPhase=0;
    this.controlSlew=1-Math.exp(-1/(.004*rate));
    this.smooth=1-Math.exp(-1/(.012*rate));
  }
  process(input,output,params){
    const drive=unit(params.drive),wow=unit(params.wow),flutter=unit(params.flutter),mix=unit(params.mix);
    let d=this.drive??drive,w=this.wow??wow,f=this.flutter??flutter,m=this.mix??mix;
    let driveTarget=this.driveTarget??drive,wowTarget=this.wowTarget??wow,flutterTarget=this.flutterTarget??flutter;
    let head=this.head,wp=this.wowPhase,fp=this.flutterPhase;
    const rate=this.rate,size=this.length,k=this.smooth;
    for(let i=0;i<output[0].length;i++){
      // Ease the start and end of knob moves so the tape read head changes speed continuously.
      driveTarget+=(drive-driveTarget)*this.controlSlew;
      wowTarget+=(wow-wowTarget)*this.controlSlew;
      flutterTarget+=(flutter-flutterTarget)*this.controlSlew;
      d+=(driveTarget-d)*k;w+=(wowTarget-w)*k;f+=(flutterTarget-f)*k;m+=(mix-m)*k;
      const slow=.004*w*Math.sin(wp),fast=.00055*f*Math.sin(fp);
      const gain=1+7*d,normal=Math.tanh(gain);
      for(let c=0;c<output.length;c++){
        const x=input[c]?.[i]??0,line=this.lines[c];
        line[head]=x;
        const read=(head+size-(.009+slow+(c?-fast:fast))*rate)%size;
        const n=Math.floor(read),fraction=read-n;
        const y=line[n]+(line[(n+1)%size]-line[n])*fraction;
        const wet=y+d*(Math.tanh(y*gain)/normal-y);
        output[c][i]=m<1e-7?x:x+(wet-x)*m;
      }
      if(++head===size)head=0;
      wp+=tau*.58/rate;if(wp>=tau)wp-=tau;
      fp+=tau*7.2/rate;if(fp>=tau)fp-=tau;
    }
    this.head=head;this.wowPhase=wp;this.flutterPhase=fp;
    this.driveTarget=driveTarget;this.wowTarget=wowTarget;this.flutterTarget=flutterTarget;
    this.drive=d;this.wow=w;this.flutter=f;this.mix=m;
  }
}
