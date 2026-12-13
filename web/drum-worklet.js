import {SimulatedRhythm} from "./drum-simulator.js";
class DrumProcessor extends AudioWorkletProcessor {
  constructor({processorOptions}){
    super();
    this.rhythm=new SimulatedRhythm(processorOptions.module,processorOptions.samples);
    this.port.onmessage=({data})=>{
      if(data==="stop")this.rhythm.core.kit_clear();
      else this.rhythm.receive(data);
    };
  }
  process(inputs,outputs){
    this.rhythm.render(outputs[0][0]);
    return true;
  }
}
registerProcessor("buddy-drum-engine",DrumProcessor);
