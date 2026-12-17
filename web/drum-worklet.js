import {SimulatedRhythm} from "./drum-simulator.js";
class DrumProcessor extends AudioWorkletProcessor {
  constructor({processorOptions}){
    super();
    this.rhythm=new SimulatedRhythm(processorOptions.module,processorOptions.samples,processorOptions.pack??0);
    this.port.onmessage=({data})=>{
      if(data==="stop")this.rhythm.clear();
      else if(data&&data.type==="switchPack")this.rhythm.switchPack(data.samples,data.pack,data.generation);
      else this.rhythm.receive(data);
    };
  }
  process(inputs,outputs){
    this.rhythm.render(outputs[0][0]);
    return true;
  }
}
registerProcessor("buddy-drum-engine",DrumProcessor);
