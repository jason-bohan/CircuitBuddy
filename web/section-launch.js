import {SectionCue} from "./section-cue.js";

// Live launch for Next playable slice 3 (docs/ONE_INSTRUMENT_DESIGN.md §2).
// One SectionLauncher owns the launch boundary. It counts the shared MIDI
// clock from exactly one source and decides the bar on which a cued section
// starts; the tracks never decide it themselves. Each track keeps its own
// player (a JacquardTake or anything with the same phrase/origin/tick/state
// fields). At the boundary every track the section owns swaps to its phrase
// and restarts at step one on the same pulse, or none of them do.
//
// Call clock(code,source) for each realtime byte BEFORE the players get it.
export class SectionLauncher {
  #cue;
  #tracks=new Map();   // name -> {player, connected}
  #sections=new Map(); // section -> Map(track name -> phrase)
  #owner=null;         // the clock source that decides the boundary
  #tick=-1;
  #running=false;
  #onEvent;

  constructor({sections,initial,tracks,onEvent=()=>{}}){
    this.#cue=new SectionCue(sections,initial,Object.keys(tracks));
    for(const [name,player] of Object.entries(tracks))this.#tracks.set(name,{player,connected:true});
    for(const s of sections)this.#sections.set(s,new Map());
    // The section that is playing at start is whatever the players hold now.
    for(const [name,t] of this.#tracks)this.#sections.get(initial).set(name,t.player.phrase);
    this.#onEvent=onEvent;
  }
  get live(){return this.#cue.live;}
  get owner(){return this.#owner;}
  get tick(){return this.#tick;}
  // Section phrases reference saved patterns; storing one doesn't copy or play it.
  store(section,track,phrase){
    if(!this.#sections.has(section) || !this.#tracks.has(track))return false;
    if(phrase==null){this.#sections.get(section).delete(track);return true;}
    if(!Number.isSafeInteger(phrase.bars) || phrase.bars<1 || !phrase.notes)return false;
    this.#sections.get(section).set(track,phrase);
    if(section===this.live)this.#tracks.get(track).player.phrase=phrase;
    return true;
  }
  // A track's phrase for a section: the player's own phrase while that section
  // is live (edits land there), otherwise the stored one, or undefined. Given a
  // player, only if that track is still that player (a reassigned lane is not).
  phrase(section,track,player){
    const t=this.#tracks.get(track);if(!t || !this.#sections.has(section) || (player && t.player!==player))return undefined;
    return section===this.live?t.player.phrase:this.#sections.get(section).get(track);
  }
  // A player that loses its connection can't prepare a section.
  connect(track,connected=true){
    const t=this.#tracks.get(track);if(!t)return false;
    t.connected=connected;
    const cue=this.#cue.pending;
    if(cue)this.#cue.prepare(cue.id,track,connected);
    return true;
  }
  // Why a track can't take the section at the boundary, or null if it can.
  blocker(section,track){
    const t=this.#tracks.get(track);
    if(!t.connected)return "disconnected";
    if(!this.#sections.get(section)?.has(track))return "no-pattern";
    if(t.player.state && t.player.state!=="idle")return "recording";
    return null;
  }
  cue(section){
    const cue=this.#cue.queue(section);
    if(!cue)return null;
    // Confirm the connections now, so a disconnect before the bar can withdraw
    // that player's confirmation. Patterns and recording state can still change.
    for(const [name,t] of this.#tracks)this.#cue.prepare(cue.id,name,t.connected);
    const {waiting}=this.pending;
    this.#onEvent({kind:"cued",id:cue.id,section,at:cue.at});
    return {...cue,waiting};
  }
  cancel(){
    const id=this.#cue.pending?.id;
    if(!this.#cue.cancel())return false;
    this.#onEvent({kind:"cancelled",id});return true;
  }
  get pending(){
    const cue=this.#cue.pending;if(!cue)return null;
    const blocked={};
    for(const name of this.#tracks.keys()){
      const why=this.blocker(cue.section,name);
      if(why)blocked[name]=why;
      else if(cue.waiting.includes(name))blocked[name]="withdrawn";
    }
    return {...cue,waiting:Object.keys(blocked),blocked};
  }
  // FM-1 / Rhythm display text: "Live: Verse" or "Live: Verse / Next: Fill".
  status(){
    const p=this.pending;
    const waiting=p?.waiting.map(name=>p.blocked[name]==="withdrawn"?name+" needs a new cue":name);
    return "Live: "+this.live+(p?" / Next: "+p.section+(waiting.length?" (waiting: "+waiting.join(", ")+")":""):"");
  }
  clock(code,source="Rhythm"){
    if(code===250 || code===251){
      // A second source's Start would double-count ticks and move the boundary.
      if(this.#running && source!==this.#owner)return null;
      this.#owner=source;
      if(code===250){
        const id=this.#cue.pending?.id;
        this.#tick=-1;this.#cue.stop();this.#cue.start();
        if(id)this.#onEvent({kind:"cancelled",id,reason:"start"});
      }
      else if(!this.#running){this.#cue.start();if(this.#tick>=0)this.#cue.tick(this.#tick);}
      this.#running=true;return null;
    }
    if(source!==this.#owner)return null;
    if(code===252){
      if(!this.#running)return null;
      const id=this.#cue.pending?.id;
      this.#running=false;this.#cue.stop();
      // A cue never survives Stop; the next Start begins on the live section.
      if(id){const e={kind:"cancelled",id,reason:"stop"};this.#onEvent(e);return e;}
      return null;
    }
    if(code!==248 || !this.#running)return null;
    const position=++this.#tick;
    const cue=this.#cue.pending;
    if(cue && position===cue.at && this.#tracks.size===0){
      // Keep the request visible until its boundary, but do not report a
      // section as live when a drum-only rack has no synth to switch.
      this.#cue.cancel();
      this.#cue.tick(position);
      const event={kind:"skipped",id:cue.id,section:cue.section,at:cue.at,reason:"no-eligible-tracks"};
      this.#onEvent(event);return event;
    }
    let blocked;
    if(cue && position===cue.at){
      blocked=this.pending.blocked;
      for(const name of Object.keys(blocked))this.#cue.prepare(cue.id,name,false);
    }
    const event=this.#cue.tick(position);
    if(!event)return null;
    if(event.kind==="skipped" && event.reason==="not-ready")event.blocked=blocked;
    if(event.kind==="launch"){
      const from=this.#sections.get(event.from),to=this.#sections.get(event.section);
      for(const [name,{player}] of this.#tracks){
        // Edits and undo may have replaced the live phrase object; keep it.
        from.set(name,player.phrase);
        player.silence?.();          // release the outgoing section's gates first
        player.phrase=to.get(name);
        player.owned=true;player.polyBar=-1;
        // The player's next pulse is the boundary: it plays position 0 there.
        player.origin=player.tick+1;
      }
    }
    this.#onEvent(event);return event;
  }
}
