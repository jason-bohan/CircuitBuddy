import {Tape} from "./tape-dsp.js";

class BuddyTape extends AudioWorkletProcessor {
  static get parameterDescriptors(){
    return Object.entries({drive:.34,wow:.29,flutter:.15,mix:.72})
      .map(([name,defaultValue])=>({name,defaultValue,minValue:0,maxValue:1,automationRate:"k-rate"}));
  }
  constructor(){super();this.tape=new Tape(sampleRate);}
  process(inputs,outputs,parameters){
    const {drive,wow,flutter,mix}=parameters;
    this.tape.process(inputs[0],outputs[0],{drive:drive[0],wow:wow[0],flutter:flutter[0],mix:mix[0]});
    return true;
  }
}
registerProcessor("buddy-tape",BuddyTape);
