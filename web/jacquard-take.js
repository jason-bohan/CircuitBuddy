/* Rhythm clock is 24 PPQN. Onsets use sixteenths; automation and gates use ticks.
 * Fixed takes wrap on the armed lane. Growing takes advance past its end. */
export const blankPhrase=()=>({version:1,bars:1,notes:{},chords:{},automation:{}});
// Hysteresis keeps a sustained input from firing Record more than once.
export function lineInputEdge(onRise){
  let quiet=true;
  return samples=>{
    let energy=0;for(const sample of samples)energy+=sample*sample;
    const rms=Math.sqrt(energy/samples.length);
    if(quiet && rms>.025){quiet=false;onRise();}
    if(rms<.012)quiet=true;
  };
}
// Repeated focus messages precede an encoder edit. Keep the bar from pad-down
// even if transport crosses a bar line before the musician turns the knob.
export class HeldSteps {
  constructor(){this.steps=[];}
  select(pitch,step,bar){
    const previous=this.steps.find(hit=>(hit.keyPitch===pitch || hit.pitch===pitch) && hit.step===step);
    if(previous)return previous;
    const hit={keyPitch:pitch,pitch,step,bar};this.steps.push(hit);return hit;
  }
  release(pitch,step){
    this.steps=this.steps.filter(hit=>(hit.keyPitch!==pitch && hit.pitch!==pitch) || (step!==undefined && hit.step!==step));
    return this.steps.at(-1)??null;
  }
  clear(){this.steps=[];}
}
export class JacquardTake {
  #undoCandidate;
  #undoCheckpoint;
  #undoQueued;
  constructor(onChange=()=>{}, onMidi=()=>{}, lengthMode=()=>"grow"){
    this.lengthMode=lengthMode;
    this.phrase=blankPhrase();this.state="idle";this.mode="overdub";
    this.tick=-1;this.running=false;this.position=0;this.onChange=onChange;this.onMidi=onMidi;
    this.voices=new Map();this.loopTails=new Map();this.held=new Map();this.owned=false;
  }
  arm(waitInput=false){
    // A new pass supersedes a queued undo; it must never land on the pass that follows.
    this.cancelUndo("changed");
    this.state=waitInput?"input":"armed";this.held.clear();this.onChange();
  }
  start(firstInput=false){
    if(this.state!=="armed" && this.state!=="input")return;
    // Take one in-memory checkpoint, not a snapshot on every MIDI tick.
    this.#undoCandidate={phrase:this.phrase,before:JSON.stringify(this.phrase),owned:this.owned,origin:this.origin||0};
    if(firstInput)this.loopTails.clear();
    const elapsed=Math.max(0,this.tick)-(this.origin||0);
    const loop=this.phrase.bars*96;
    this.origin=Math.max(0,this.tick)-(firstInput?0:((elapsed%loop)+loop)%loop);
    this.position=Math.max(0,this.tick-this.origin);this.state="record";
    this.fixedLoop=this.lengthMode()==="fixed";
    this.written=new Set();this.recordedNotes=new WeakMap();this.touchedCC=new Map();this.firstPosition=this.position;
    this.fixedTicks=this.phrase.bars*96;this.hasNotes=false;this.lastErase=-1;this.punched=false;this.owned=true;this.advance();this.onChange();
  }
  pitches(s){return [this.phrase.notes[s],...(this.phrase.chords?.[s]||[])].filter(Boolean);}
  store(s,notes){this.phrase.chords??={};
    if(notes.length)this.phrase.notes[s]=notes[0];else delete this.phrase.notes[s];
    if(notes.length>1)this.phrase.chords[s]=notes.slice(1);else delete this.phrase.chords[s];
    this.polyBar=-1;
  }
  toggle(s,pitch){
    const all=this.pitches(s),n=all.find(n=>n.pitch===pitch);
    if(!n && all.length>=4)return false;
    this.store(s,n?all.filter(v=>v!==n):[...all,{pitch,velocity:96,gate:5}]);
    this.owned=true;this.onChange();return true;
  }
  off(pitch){if(this.voices.delete(pitch))this.onMidi([142,pitch,0]);}
  silence(){this.loopTails.clear();for(const p of this.voices.keys())this.off(p);}
  advance(){
    const t=this.position,s=Math.floor(t/6);
    if(this.hasNotes && !this.fixedLoop)this.phrase.bars=Math.max(this.phrase.bars,1+Math.floor(t/96));
    if(this.mode==="replace"){
      if(!this.punched || t%6===0){if(this.hasNotes && !this.written.has(s))this.store(s,[]);}
      if(t%6===0 && this.lastErase!==t){
        for(const [cc,written] of this.touchedCC){
          const bucket=this.phrase.automation[t];
          if(bucket && !written.has(t))delete bucket[cc];
        }
      }
      this.lastErase=t;
    }
    this.punched=true;
    for(const h of this.held.values())h.note.gate=Math.max(1,this.gateTime()-h.start);
  }
  playEvents(t){
    // Snapshot the gates that actually survived the wrap. Durations are
    // relative to this lap, so pinned bars can still show the same history.
    if(t===0){
      this.loopTails.clear();
      for(const [pitch,end] of this.voices){
        if(end>this.tick)this.loopTails.set(pitch,end-this.tick);
      }
    }
    for(const [pitch,end] of this.voices)if(this.tick>=end)this.off(pitch);
    const changes=this.phrase.automation[t];
    if(changes)for(const [cc,v] of Object.entries(changes))this.onMidi([190,Number(cc),v]);
    if(t%6===0)for(const n of this.pitches(t/6)){
      if(this.held.has(n.pitch) || this.state==="record" && this.recordedNotes.get(n)>=this.tick)continue;
      this.off(n.pitch);
      if(n.scan!==undefined)this.onMidi([174,n.pitch,n.scan]);
      this.onMidi([158,n.pitch,n.velocity],n);this.voices.set(n.pitch,this.tick+n.gate); // n carries any per-hit locks
    }
  }
  clock(code){
    if(code===250 || code===251){if(!this.running){this.running=true;if(code===250){this.tick=-1;this.origin=0;}}
      if(this.state==="armed")this.start();return;}
    if(code===252){this.silence();this.running=false;if(this.#undoQueued)this.#landUndo();return;}
    if(code!==248 || !this.running)return;
    this.tick++;
    if(this.#undoQueued && this.tick%96===0)this.#landUndo();   // the pair's bar line
    if(this.state==="record"){
      this.position=Math.max(0,this.tick-this.origin);if(this.fixedLoop || !this.hasNotes)this.position%=this.fixedTicks;this.advance();
      this.playEvents(this.position);
    }else if(this.owned && this.state!=="record"){
      this.position=((this.tick-(this.origin||0))%(96*this.phrase.bars)+96*this.phrase.bars)%(96*this.phrase.bars);
      this.playEvents(this.position);
    }else for(const [pitch,end] of this.voices)if(this.tick>=end)this.off(pitch);   // an undone first take still ends its gates
    if(this.state==="record" || this.owned)this.onChange();
  }
  sync(pulse){if(!this.running && pulse>=0 && pulse<96){this.running=true;this.tick=pulse;}}
  key(pitch,velocity){
    if(pitch<29 || pitch>103)return;
    if(velocity && this.state==="input")this.start(true);
    if(this.state!=="record")return;
    if(!velocity){this.release(pitch);return;}
    if(!this.hasNotes){
      if(this.mode==="replace"){
        // Until the first note, an automation pass loops. Use elapsed transport
        // ticks to find the punched interval before rebasing at the playhead.
        const first=Math.floor(this.firstPosition/6);
        const last=Math.floor(Math.max(0,this.tick-this.origin)/6);
        const loopSteps=this.fixedTicks/6;
        const end=Math.min(last+1,first+loopSteps);
        for(let step=first;step<end;step++)this.store(step%loopSteps,[]);
      }
      // Before the first clock tick is -1; the first pulse will play tick 0.
      if(!this.fixedLoop)this.origin=Math.max(0,this.tick)-this.position;
      this.hasNotes=true;
    }
    this.release(pitch);this.off(pitch);
    const rounded=Math.round(this.position/6);
    const s=this.fixedLoop?rounded%(this.fixedTicks/6):rounded;
    const all=this.mode==="replace" && !this.written.has(s)?[]:this.pitches(s);
    const index=all.findIndex(n=>n.pitch===pitch);if(index<0 && all.length>=4)return;
    const note={pitch,velocity,gate:1};if(index<0)all.push(note);else all[index]=note;
    this.store(s,all);this.written.add(s);
    // Skip the quantized attack we just played live, including one rounded into the next lap.
    this.recordedNotes.set(note,this.fixedLoop?Math.max(0,this.tick)+rounded*6-this.position:Infinity);
    this.phrase.bars=Math.max(this.phrase.bars,Math.floor(s/16)+1);
    this.held.set(pitch,{start:this.gateTime(),note});this.onChange();
  }
  gateTime(){return this.fixedLoop?Math.max(0,this.tick):this.position;}
  release(pitch){
    const pitches=pitch===undefined?[...this.held.keys()]:[pitch];
    for(const p of pitches){const h=this.held.get(p);if(h){h.note.gate=Math.max(1,this.gateTime()-h.start);this.held.delete(p);}}
    this.onChange();
  }
  control(cc,v,initial){if(this.state!=="record")return;
    const span=this.hasNotes?this.phrase.bars*96:this.fixedTicks;
    const tick=(Math.round(this.position/6)*6)%span;
    if(!this.touchedCC.has(cc)){
      this.touchedCC.set(cc,new Set());
      if(initial!==undefined && tick!==0 && !Object.values(this.phrase.automation).some(bucket=>cc in bucket)){
        (this.phrase.automation[0]??={})[cc]=initial;
        this.touchedCC.get(cc).add(0);
      }
    }
    this.touchedCC.get(cc).add(tick);
    (this.phrase.automation[tick]??={})[cc]=v;this.onChange();}
  finish(){
    const recorded=this.state==="record";
    this.release();this.state="idle";this.recordedNotes=undefined;
    const candidate=this.#undoCandidate;this.#undoCandidate=undefined;
    if(recorded && candidate?.phrase===this.phrase){
      const after=JSON.stringify(this.phrase);
      if(candidate.before!==after)this.#undoCheckpoint={...candidate,after};
    }
    this.silence();this.onChange();return recorded;
  }
  undoLastTake(){
    if(this.running || this.state!=="idle" || !this.#undoCheckpoint)return false;
    this.silence();return this.#restore();
  }
  // A loaded project swaps the phrase. A later pad edit changes its contents.
  // Neither is part of the recording pass, so never roll either one back.
  get canUndo(){
    const previous=this.#undoCheckpoint;
    return this.state==="idle" && !!previous && previous.phrase===this.phrase && previous.after===JSON.stringify(this.phrase);
  }
  #restore(){
    const previous=this.#undoCheckpoint;this.#undoCheckpoint=undefined;
    if(!previous || previous.phrase!==this.phrase || previous.after!==JSON.stringify(this.phrase))return false;
    this.phrase=JSON.parse(previous.before);this.owned=previous.owned;this.origin=previous.origin;
    const loop=this.phrase.bars*96,elapsed=Math.max(0,this.tick)-this.origin;
    this.position=((elapsed%loop)+loop)%loop;
    this.onChange();return true;
  }
  /* Undo from an instrument: stopped, at once; playing, at the next bar line of the
   * shared transport, before that downbeat's events. Notes already sounding keep
   * their own gates there; nothing is cut. done(applied) reports the outcome.
   * Returns "now", "queued" or false (nothing to undo, or a take in progress). */
  requestUndo(done=()=>{}){
    if(!this.canUndo)return false;
    if(!this.running){this.silence();const applied=this.#restore();done(applied);return applied?"now":false;}
    this.#undoQueued=done;return "queued";
  }
  get undoQueued(){return !!this.#undoQueued;}
  // done(false,reason): "changed" when a new pass supersedes it, or the caller's reason (e.g. "dropped").
  cancelUndo(reason="dropped"){
    const done=this.#undoQueued;this.#undoQueued=undefined;done?.(false,reason);
  }
  #landUndo(){
    const done=this.#undoQueued;this.#undoQueued=undefined;
    done(this.state==="idle" && this.#restore());
  }
  frame(bar=Math.floor(this.position/96)){
    const start=bar*96;
    const pairs=Array(32).fill(0);let carry=0,carryTicks=0;
    for(let step=bar*16;step<(bar+1)*16;step++){const n=this.phrase.notes[step];if(!n)continue;
      const i=2*(step%16);pairs[i]=n.pitch;pairs[i+1]=Math.min(n.gate,96-(step%16)*6);}
    if(this.polyBar!==bar || this.polyPhrase!==this.phrase){
      this.polyBar=bar;this.polyPhrase=this.phrase;this.carryStep=-1;
      const latest=new Map();
      if(bar>0)for(const key of Object.keys(this.phrase.notes)){
        const step=Number(key);
        if(step>=bar*16)continue;
        this.carryStep=Math.max(this.carryStep,step);
        for(const note of this.pitches(step)){
          const prior=latest.get(note.pitch);
          if(!prior || step>prior[0])latest.set(note.pitch,[step,note]);
        }
      }
      // A held gate can grow on each clock, so retain the live note reference.
      this.past=latest;
    }
    if(this.carryStep>=0){
      const n=this.phrase.notes[this.carryStep];
      carryTicks=Math.min(96,Math.max(0,this.carryStep*6+n.gate-start));
      carry=carryTicks?n.pitch:0;
    }
    const segments=[],lastByPitch=[];
    const append=(pitch,begin,end,attack)=>{
      if(end<=begin)return;
      const previous=lastByPitch[pitch];
      if(previous)previous[2]=Math.min(previous[2],begin-previous[1]);
      const segment=[pitch,begin,end-begin,attack];
      segments.push(segment);lastByPitch[pitch]=segment;
    };
    for(const [pitch,end] of this.loopTails){
      if(!this.past.has(pitch))append(pitch,0,Math.min(96,end-start),0);
    }
    for(const [step,note] of this.past.values())append(note.pitch,0,Math.min(96,step*6+note.gate-start),0);
    for(let s=bar*16;s<(bar+1)*16;s++){
      const at=s*6-start;
      for(const note of this.pitches(s))append(note.pitch,at,Math.min(96,at+note.gate),1);
    }
    // A downbeat attack can cut an incoming tail to zero. The wire format
    // takes positive lengths only; the new attack already describes that pitch.
    return {bar,step:bar===Math.floor(this.position/96)?Math.floor(this.position%96/6):127,
      carry,carryTicks,pairs,segments:segments.filter(segment=>segment[2]>0)};
  }
}
