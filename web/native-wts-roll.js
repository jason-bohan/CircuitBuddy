import {HeldSteps, JacquardTake} from "./jacquard-take.js";

// Simulator rehearsal of the existing WTS bridge protocol. The lab saves its
// validated compact snapshot only on explicit simulated-card Save.
// The pinned guest owns the edit gestures; the same take/held-step machinery
// used by the bridge owns its audible notes and 24-PPQN gates.
export class NativeWtsRoll {
  constructor(onMidi) {
    this.onMidi=onMidi;
    this.heldSteps=new HeldSteps();
    this.focusEpoch=0;
    this.reset();
  }
  get count() {
    return Object.keys(this.take.phrase.notes).reduce((total,step)=>total+this.take.pitches(step).length,0);
  }
  get hasPlayback() {return Boolean(this.count||this.take.voices.size);}
  clearFocus() {this.heldSteps.clear();this.focus=null;this.focusEpoch++;}
  stop() {this.take?.clock(252);this.clearFocus();}
  reset() {
    this.stop();
    this.take=new JacquardTake(()=>{},this.onMidi,()=>"fixed");
  }
  snapshot() {
    return Array.from({length:16},(_,step)=>this.take.pitches(step).map(n=>[step,n.pitch,n.velocity,n.gate,...(n.scan===undefined?[]:[n.scan])])).flat();
  }
  restore(notes) {
    this.reset();
    for(const [step,pitch,velocity,gate,scan] of notes)
      this.take.store(step,[...this.take.pitches(step),{pitch,velocity,gate,...(scan===undefined?{}:{scan})}]);
    this.take.owned=Boolean(notes.length);
  }
  focusedNote() {
    return this.focus&&this.take.pitches(this.focus.step).find(n=>n.pitch===this.focus.pitch);
  }
  scanView(base) {
    const note=this.focusedNote();
    if(!note)return null;
    return {token:this.focusEpoch,step:this.focus.step,pitch:note.pitch,scan:note.scan??base,locked:note.scan!==undefined};
  }
  editScan(token,base,delta,clear=false) {
    const note=this.focusedNote();
    if(!note||token!==this.focusEpoch)return false;
    if(clear){if(note.scan===undefined)return false;delete note.scan;}
    else {
      if(!Number.isSafeInteger(delta)||!delta)return false;
      note.scan=Math.max(0,Math.min(127,(note.scan??base)+delta));
    }
    this.take.owned=true;
    return true;
  }
  receive(word) {
    const status=word&255,pitch=(word>>>8)&127,value=(word>>>16)&127;
    if(status<166||status>172||pitch<29||pitch>103)return false;
    const previous=this.focus;
    if(status===170) {
      if(value>16)return false;
      this.focus=value?this.heldSteps.select(pitch,value-1,0):this.heldSteps.release(pitch);
    }else if(status===172) {
      if(value<1||value>16)return false;
      this.focus=this.heldSteps.release(pitch,value-1);
    }else if(status===171) {
      if(value<1||value>16)return false;
      this.take.toggle(value-1,pitch);
    }else if(this.focus&&(pitch===this.focus.pitch||pitch===this.focus.keyPitch)){
      const voices=this.take.pitches(this.focus.step),n=voices.find(v=>v.pitch===this.focus.pitch);
      if(n){
        const delta=value-64;
        if(status===166){
          const next=Math.max(29,Math.min(103,n.pitch+delta));
          if(!voices.some(v=>v!==n&&v.pitch===next)){if(n.pitch!==next)this.focusEpoch++;this.focus.pitch=n.pitch=next;}
        }else if(status===167)n.velocity=Math.max(1,Math.min(127,n.velocity+delta));
        else if(status===168)n.gate=Math.max(1,Math.min(96,n.gate+delta));
        else if(status===169)n.gate=Math.max(1,Math.min(96,value));
        this.take.polyBar=-1;
        this.take.owned=true;
      }
    }
    if(previous!==this.focus||status===171)this.focusEpoch++;
    return true;
  }
  pulse(tick) {
    if(!Number.isInteger(tick)||tick<0)return;
    if(!this.take.running)this.take.clock(250);
    // A late or newly activated rehearsal uses the current shared transport
    // phase, not a fresh downbeat. Never replay the missed ticks.
    if(tick<=this.take.tick)return;
    this.take.tick=tick-1;
    this.take.clock(248);
  }
  silence() {this.take.silence();}
}
