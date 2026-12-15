import {SectionCue} from "./section-cue.js";

const sections=["Verse","Fill"];
const clocksPerSixteenth=6;
const fillEnding=[68,86,108];

export function fillSnareVelocity(absoluteSixteenth){
  if(!Number.isSafeInteger(absoluteSixteenth) || absoluteSixteenth<0)return 0;
  return fillEnding[absoluteSixteenth%16-13]??0;
}

export class LabSectionCue {
  #cue;

  constructor(){this.stop();}

  get live(){return this.#cue.live;}
  get pending(){return this.#cue.pending?.section??null;}

  start(){
    this.stop();
    this.#cue.start();
    // Buddy Grid waits for the first bar wrap even if a pad lands before pulse zero.
    this.#cue.tick(0);
  }
  stop(){this.#cue=new SectionCue(sections,"Verse",["Rhythm"]);}
  choose(section){
    if(!sections.includes(section)||this.live==="Fill")return false;
    if(this.pending)return this.#cue.cancel();
    return this.#queue(section);
  }
  #queue(section){
    const cue=this.#cue.queue(section);
    if(!cue)return false;
    return this.#cue.prepare(cue.id,"Rhythm");
  }
  advance(absoluteSixteenth){
    if(!Number.isSafeInteger(absoluteSixteenth) || absoluteSixteenth<0)return null;
    const position=absoluteSixteenth*clocksPerSixteenth;
    // The return is part of the Fill. Honor it even if the next notification
    // arrives after its downbeat (for example after a suspended browser tab).
    if(this.live==="Fill" && position>this.#cue.pending.at){
      const returned=this.#cue.tick(this.#cue.pending.at);
      this.#cue.tick(position);
      return returned;
    }
    const event=this.#cue.tick(position);
    if(event?.kind==="launch" && event.section==="Fill")this.#queue("Verse");
    return event;
  }
}
