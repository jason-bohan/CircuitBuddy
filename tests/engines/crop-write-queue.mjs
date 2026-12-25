import assert from "node:assert/strict";
import {saveRhythmTake} from "../../web/rhythm-sample.js";

const wav=Buffer.alloc(46);
wav.write("RIFF");wav.writeUInt32LE(38,4);wav.write("WAVEfmt ",8);
wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);
wav.writeUInt32LE(48000,24);wav.writeUInt32LE(96000,28);wav.writeUInt16LE(2,32);
wav.writeUInt16LE(16,34);wav.write("data",36);wav.writeUInt32LE(2,40);

async function checkCancelledWrite(changeAt,expectedCommands){
  const input=Object.assign(new EventTarget(),{name:"Circuit Rhythm",state:"connected",open:async()=>{}});
  const prefix=[240,0,32,41,1,99,3];
  const reply=(...body)=>input.dispatchEvent(new MessageEvent("midimessage",{
    data:Uint8Array.from([...prefix,...body,247])
  }));
  let current=true,opens=0;
  const commands=[];
  const output={name:input.name,state:"connected",open:async()=>{},send(packet){
    const cmd=packet[7];commands.push(cmd);
    if(cmd===64){
      opens++;
      if(changeAt==="open" && opens===6)current=false;
      reply(4);
    }else if(cmd===11 && packet[8]===2){
      reply(11,2,1);
      reply(12,2,7,80);
    }else if(cmd===11 && packet[8]===5){
      if(changeAt==="directory")current=false;
      reply(11,5,7,0,0);
    }else if(cmd===11 && packet[8]===3){
      reply(11,3,7,0,0);
    }else assert.equal(cmd,65,"A stale crop reached the Rhythm write protocol");
  }};
  let release;
  const gate=new Promise(resolve=>{release=resolve;});
  Object.defineProperty(navigator,"locks",{configurable:true,value:{
    request(name,operation){assert.equal(name,"circuitbuddy-rhythm-files");return gate.then(operation);}
  }});
  const save=saveRhythmTake({inputs:[input],outputs:[output]},7,"Cut 1",wav,()=>current);
  if(changeAt==="queued")current=false;
  release();
  await assert.rejects(save,/Project or pad changed/);
  assert.deepEqual(commands,expectedCommands);
}

await checkCancelledWrite("queued",[]);
const twoDirectories=[64,11,65,64,11,65];
await checkCancelledWrite("directory",twoDirectories);
await checkCancelledWrite("open",[...twoDirectories,64,11,65,64,11,65,64,11,65,64,65]);
console.log("A crop cancelled in the file queue, during directory lookup or during transfer open never writes a slot.");
