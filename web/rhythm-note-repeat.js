// Repeat attacks use audio time, not the timing of individual DOM timer wakes.
export const rhythmRepeatRates=Object.freeze([
 ...[4,8,16,32].map(n=>({label:`1/${n} triplet`,beats:8/(3*n)})),
 ...[4,8,16,32].map(n=>({label:`1/${n}`,beats:4/n})),
]);
export class RhythmNoteRepeat{
 constructor({now,bpm}){
  this.now=now;this.bpm=bpm;
  this.latch=false;this.latched=null;this.held=new Map();this.voices=new Map();
  this.timer=null;this.interval=0;
 }
 get rate(){return this.latch?this.latched:[...this.held.values()].at(-1)??null;}
 holdRate(owner,rate){
  if(this.held.has(owner))return;
  this.held.set(owner,rate);
  if(this.latch)this.latched=rate;
  this.refresh();
 }
 releaseRate(owner){if(this.held.delete(owner))this.refresh();}
 toggleLatch(){
  this.latched=this.latch?null:this.rate;
  this.latch=!this.latch;
  this.refresh();
 }
 start(owner,emit,at){
  this.release(owner);
  this.voices.set(owner,{emit,next:at+this.interval,pending:[]});
  this.refresh(true);
 }
 release(owner){
  const voice=this.voices.get(owner);
  if(!voice)return;
  this.cancelPending(voice,this.now());
  this.voices.delete(owner);
  this.clock();
 }
 cancelPending(voice,now){
  for(const hit of voice.pending)if(hit.at>now)hit.cancel?.();
  voice.pending=[];
 }
 reset(){
  this.held.clear();this.latch=false;this.latched=null;
  for(const owner of this.voices.keys())this.release(owner);
  this.refresh();
 }
 clock(){
  const active=this.interval>0&&this.voices.size>0;
  if(active&&this.timer===null)this.timer=setInterval(()=>this.tick(),12);
  else if(!active&&this.timer!==null){clearInterval(this.timer);this.timer=null;}
 }
 refresh(startingVoice=false){
  const next=this.rate===null?0:rhythmRepeatRates[this.rate].beats*60/this.bpm();
  const changed=next!==this.interval;
  if(changed){
   this.interval=next;
   const now=this.now();
   for(const voice of this.voices.values()){this.cancelPending(voice,now);voice.next=now+next;}
  }
  this.clock();
  // Let the pad handler attach its recording take, then fill the audio
  // window before a delayed first timer wake can miss a fast repeat.
  if((startingVoice||changed)&&this.timer!==null)queueMicrotask(()=>this.schedule());
 }
 tick(){
  this.refresh();
  this.schedule();
 }
 schedule(){
  if(!this.interval)return;
  const now=this.now();
  for(const voice of this.voices.values()){
   voice.pending=voice.pending.filter(hit=>hit.at>now);
   // If a tab was stalled, skip missed attacks instead of bunching them up.
   if(voice.next<now)voice.next+=Math.ceil((now-voice.next)/this.interval)*this.interval;
   // Schedule into a bounded 90 ms audio window: a delayed UI timer
   // should not lose an attack that can already be prepared and cancelled.
   while(voice.next<=now+.09){
    const at=voice.next;
    voice.pending.push({at,cancel:voice.emit(at)});
    voice.next+=this.interval;
   }
  }
 }
}
