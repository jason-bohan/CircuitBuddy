import {SectionCue} from "./section-cue.js";

const sections=["Verse","Fill"];
const clocksPerSixteenth=6;
const fillEnding=[68,86,108];

export function fillSnareVelocity(absoluteSixteenth){
  if(!Number.isSafeInteger(absoluteSixteenth) || absoluteSixteenth<0)return 0;
  return fillEnding[absoluteSixteenth%16-13]??0;
}

export class LabSectionCue {
  #cue=new SectionCue(sections,"Verse",["Rhythm"]);

  get live(){return this.#cue.live;}
  get pending(){return this.#cue.pending?.section??null;}

  start(){
    this.#cue.stop();
    this.#cue.start();
    // Buddy Grid waits for the first bar wrap even if a pad lands before pulse zero.
    this.#cue.tick(0);
  }
  stop(){this.#cue.stop();}
  choose(section){
    if(!sections.includes(section))return false;
    if(this.pending)return this.#cue.cancel();
    const cue=this.#cue.queue(section);
    if(!cue)return false;
    return this.#cue.prepare(cue.id,"Rhythm");
  }
  advance(absoluteSixteenth){
    if(!Number.isSafeInteger(absoluteSixteenth) || absoluteSixteenth<0)return null;
    return this.#cue.tick(absoluteSixteenth*clocksPerSixteenth);
  }
}
