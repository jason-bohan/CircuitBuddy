import {MIDI_SERVICE,MIDI_CHAR,traceRequest,BleTraceDecoder,describeEvent} from "./dock-diagnostics.js";
const $=id=>document.getElementById(id);
let link=null,connecting=false,connectEpoch=0,frames=[],count=0,session=null,last=null,gaps=0,localLost=0,remoteLost=0;
const LIMIT=4096,WRITE_TIMEOUT_MS=4000;
let previousTrace=false;  // retained export while a requested replacement has no accepted frame
// Only an accepted same-session empty frame shows the firmware queue was
// empty at that observed boundary. This is not a flush or completion receipt.
function traceTail(){
  const frame=frames[frames.length-1];
  return {lastFrame:frame?.frame??null,queueSeenEmpty:frame?.events.length===0};
}
function paint(){
  $("connect").disabled=!!link||connecting;$("disconnect").disabled=!link;
  $("start").disabled=!link||!link.ready||link.capturing||link.busy;
  $("stop").disabled=!link?.capturing;
  $("download").disabled=!frames.length;
  $("download").textContent=previousTrace?"Download previous trace JSON":"Download trace JSON";
  const tail=traceTail();
  const prefix=previousTrace?"Previous trace · ":"";
  $("tail").textContent=prefix+(tail.lastFrame===null?"No trace tail":
    tail.queueSeenEmpty?`Queue seen empty at frame ${tail.lastFrame} — check expected events and loss.`:
    link?.capturing&&!previousTrace?"Partial snapshot — wait for an empty heartbeat, then download again.":
      "Partial snapshot — no trailing empty heartbeat received.");
  $("loss").textContent=session===null?"No trace":`${prefix}Session ${session} · firmware lost: ${remoteLost}${remoteLost===16383?" or more":""} · missing frames: ${gaps} · viewer dropped: ${localLost}`;
}
function record(l,frame){
  if(link!==l || !l.capturing)return;
  // The firmware increments its u14 session on each real Start. A BLE
  // notification from the previous trace can still be in flight after Stop.
  // Ignore that session (and older ones) without refreshing the watchdog.
  if(l.retiredSession!==null){
    const advance=(frame.session-l.retiredSession+16384)%16384;
    if(advance===0||advance>=8192)return;
  }
  // A Start write is not a receipt. Only a decoded, non-retired frame
  // replaces the last exportable capture, even when that frame is empty.
  if(l.awaitingFrame){
    l.awaitingFrame=false;previousTrace=false;
    frames=[];count=0;session=last=null;gaps=localLost=remoteLost=0;
  }
  if(session!==frame.session){
    if(session!==null){$("status").textContent="New trace session; start a fresh capture.";l.capturing=false;clearInterval(l.timer);paint();return;}
    session=frame.session;l.lastSession=session;last=null;
  }
  if(last!==null){const diff=(frame.frame-last+16384)%16384;if(!diff||diff>8192)return;gaps+=diff-1;}
  else gaps+=frame.frame; // firmware starts from frame zero
  last=frame.frame;remoteLost=frame.dropped;
  frames.push(frame);count+=frame.events.length;
  while(count>LIMIT || frames.length>LIMIT){const old=frames.shift();count-=old.events.length;localLost+=old.events.length;}
  $("events").textContent=frames.slice(-200).flatMap(f=>f.events.map(e=>`${e.ms} ms  ${describeEvent(e)}`)).slice(-200).join("\n");
  $("status").textContent="Trace active — FM-1 dock events";
  l.lastFrame=performance.now();paint();
}
function retire(l,message){
  if(link!==l)return;
  link=null;clearInterval(l.timer);l.decoder.reset();
  l.device.removeEventListener("gattserverdisconnected",l.lost);
  l.characteristic?.removeEventListener("characteristicvaluechanged",l.receive);
  if(l.device.gatt.connected)l.device.gatt.disconnect();
  $("status").textContent=message;paint();
}
async function write(l,enabled){
  if(link!==l || !l.ready)return;
  // No note, CC, project or storage messages are ever sent by this page.
  const bytes=traceRequest(enabled,Math.floor(performance.now()));
  // Web Bluetooth exposes a promise even for a write without response.
  // Never queue another write behind one that has stopped settling. The
  // caller retires this link; a late settlement cannot revive it.
  let timer;
  const timeout=new Promise((_,reject)=>{
    timer=setTimeout(()=>reject(new Error("diagnostic write timed out — trace retained")),WRITE_TIMEOUT_MS);
  });
  try{await Promise.race([l.characteristic.writeValueWithoutResponse(bytes),timeout]);}
  finally{clearTimeout(timer);}
}
$("connect").onclick=async()=>{
  if(link||connecting)return;
  if(!navigator.bluetooth){$("status").textContent="Web Bluetooth unavailable; use supported Edge or Chrome on localhost.";return;}
  connecting=true;paint();let l;const epoch=++connectEpoch;
  try{
    const device=await navigator.bluetooth.requestDevice({filters:[{services:[MIDI_SERVICE]}]});
    if(epoch!==connectEpoch)return;
    l={device,capturing:false,ready:false,busy:false,timer:null,lastSession:null,retiredSession:null,awaitingFrame:false};
    link=l;l.decoder=new BleTraceDecoder(frame=>record(l,frame));
    l.lost=()=>retire(l,"Bluetooth disconnected — trace retained");
    device.addEventListener("gattserverdisconnected",l.lost);
    const gatt=await device.gatt.connect();if(link!==l){if(device.gatt.connected)device.gatt.disconnect();return;}
    const service=await gatt.getPrimaryService(MIDI_SERVICE);if(link!==l)return;
    l.characteristic=await service.getCharacteristic(MIDI_CHAR);if(link!==l)return;
    l.receive=e=>{if(link===l){const v=e.target.value;l.decoder.receive(new Uint8Array(v.buffer,v.byteOffset,v.byteLength));}};
    l.characteristic.addEventListener("characteristicvaluechanged",l.receive);
    await l.characteristic.startNotifications();if(link!==l)return;
    l.ready=true;$("status").textContent="Bluetooth connected — ready to start a trace";
  }catch(e){if(l)retire(l,"Bluetooth: "+e.message);else $("status").textContent="Bluetooth: "+e.message;}
  finally{if(epoch===connectEpoch){connecting=false;paint();}}
};
$("start").onclick=async()=>{
  const l=link;if(!l?.ready||l.capturing||l.busy)return;
  l.retiredSession=l.lastSession;
  previousTrace=frames.length>0;l.awaitingFrame=true;
  l.decoder.reset();l.capturing=true;l.busy=true;l.lastFrame=performance.now();paint();
  $("status").textContent="Waiting for diagnostic frames…";
  try{
    await write(l,true);if(link!==l||!l.capturing)return;
    l.timer=setInterval(async()=>{
      if(link!==l||!l.capturing)return;
      if(performance.now()-l.lastFrame>6000){
        if(l.busy){retire(l,"Bluetooth: diagnostic write timed out — trace retained");return;}
        clearInterval(l.timer);l.capturing=false;l.busy=true;
        try{await write(l,false);}catch(e){retire(l,"Bluetooth: "+e.message);}
        finally{l.busy=false;}
        if(link===l){$("status").textContent="No diagnostic frames — check the FM-1 firmware and dock connection.";paint();}
        return;
      }
      if(l.busy)return;
      l.busy=true;try{await write(l,true);}catch(e){retire(l,"Bluetooth: "+e.message);}
      finally{l.busy=false;paint();}
    },2000);
  }catch(e){retire(l,"Bluetooth: "+e.message);}
  finally{l.busy=false;paint();}
};
$("stop").onclick=async()=>{
  const l=link;if(!l?.capturing)return;
  clearInterval(l.timer);l.capturing=false;
  // A keepalive might already be in flight; disconnect if busy so the
  // 4.5-second firmware lease expires without another request.
  if(l.busy){retire(l,"Trace stopped — Bluetooth disconnected; retained events remain available.");return;}
  l.busy=true;$("status").textContent="Stopping trace…";paint();
  try{await write(l,false);if(link===l)$("status").textContent="Trace stopped";}
  catch(e){retire(l,"Bluetooth: "+e.message);}
  finally{l.busy=false;paint();}
};
$("disconnect").onclick=()=>{if(link)retire(link,"Disconnected — trace retained");};
$("download").onclick=()=>{
  const blob=new Blob([JSON.stringify({schema:"circuitbuddy-dock-trace-v1",session,gaps,localLost,remoteLost,tail:traceTail(),frames},null,2)],{type:"application/json"});
  const u=URL.createObjectURL(blob);const a=document.createElement("a");a.href=u;a.download=previousTrace?"circuitbuddy-dock-trace-previous.json":"circuitbuddy-dock-trace.json";a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);
};
window.addEventListener("pagehide",()=>{connectEpoch++;connecting=false;if(link)retire(link,"Disconnected");});
paint();
