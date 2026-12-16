import {engineSlots} from "./engine-slots.js";
import {newKit,placePads,kitShape} from "./drum-kit.js";
import {names,demoSample} from "./drum-simulator.js";

// Browser controls beside the existing bridge. The instrument uses its native kit panel.
export function mountDrumKit(linked){
  const el=id=>document.getElementById(id);
  if(location.hash==="#polyKit")el("polyKit").open=true;
  const choices=(id,rows)=>el(id).replaceChildren(...rows.map(([value,label])=>new Option(label,value)));
  const numbers=(count,label)=>Array.from({length:count},(_,i)=>[i,label(i)]);
  choices("kitSound",numbers(16,i=>"Sound "+(i+1)));
  choices("fingerNumber",numbers(8,i=>"Pad "+(i+1)));
  choices("kitAnchor",numbers(32,i=>"Row "+(1+(i>>3))+", column "+(1+i%8)));
  let rack,rows,ctx,node,timer,sim,running=false,projectKey,linkedMode=false;
  const controls={start:"kitStart",cutoff:"kitCutoff",drive:"kitDrive"};
  const clearButtons=document.querySelectorAll("[data-kit-clear]");
  const drafts=new Map(),file="CircuitBuddy.DrumSimulator.project.1";
  const message=text=>{el("kitFeedback").textContent=text;};
  function stop(){
    clearInterval(timer);running=false;
    sim?.receiveCR([252]);node?.port.postMessage("stop");
    el("kitLoop").textContent="Play simulator loop";
  }
  const bindingKey=()=>JSON.stringify(linked()?.binding()||null);
  function edit(){
    if(linkedMode && (linked()?.rack!==rack || bindingKey()!==projectKey))throw Error("Reopen the followed project");
    return rack.kitState();
  }
  function guarded(f){return async()=>{try{await f();}catch(e){message(e.message);}};}
  function draw(){
    const k=edit(),pad=+el("fingerNumber").value,sound=+el("kitSound").value;
    el("kitShape").selectedIndex=k.shape;el("kitAnchor").value=k.positions[k.shape===4?pad:0];
    el("kitSample").value=k.sounds[sound]??"";
    const phrase=rack.snapshot()[0]?.phrase,barCount=phrase?.bars??1;
    if(el("kitStep").length!==barCount*16)choices("kitStep",numbers(barCount*16,i=>String(i+1)));
    const step=+el("kitStep").value;
    const hits=[phrase?.notes[step],...(phrase?.chords?.[step]||[])];
    const hit=hits.find(n=>n?.pitch===48+sound);
    el("kitToggle").setAttribute("aria-pressed",String(!!hit));
    el("kitToggle").textContent=hit?"Remove hit":"Add hit";
    if(!hit && el("kitHold").checked)releaseHold();
    const held=el("kitHold").checked;
    el("kitEditScope").textContent=held?`Step ${step+1} · Sound ${sound+1}`:`Sound ${sound+1} · Base settings`;
    for(const [id,inputId] of Object.entries(controls)){
      const base=k[id]?.[sound]??kitShape[id].plain;
      const locked=held && hit[id]!==undefined;
      const value=locked?hit[id]:base;
      el(inputId).value=value;
      const readout=el(inputId+"Readout");
      readout.dataset.locked=String(locked);
      readout.textContent=locked?`Locked ${value} · Base ${base}`:(held?"Inherited ":"Base ")+base;
    }
    for(const button of clearButtons)button.disabled=hit?.[button.dataset.kitClear]===undefined;
    el("kitClearLocks").disabled=!Object.keys(controls).some(id=>hit?.[id]!==undefined);
    k.pads.forEach((s,i)=>{
      const b=tiles[i],pos=k.positions[i];
      const name=rows.find(r=>r.id===k.sounds[s])?.name??"Empty";
      b.type="button";b.textContent=String(s+1);b.title="Pad "+(i+1)+" · "+name;
      b.setAttribute("aria-label",b.title);
      b.style.gridArea=(1+(pos>>3))+"/"+(1+pos%8);
      b.style.setProperty("--pad",["#20c8a0","#e04868","#4070e8","#a45ce0","#68d884","#e06cb6","#3cb6e8","#b4a0dc"][i]);
    });
  }
  const tiles=Array.from({length:8},(_,i)=>{
    const b=document.createElement("button");
    let owner;
    const down=guarded(()=>{
      if(owner)return;
      const k=edit();owner=rack;
      if(k.pads[i]!==+el("kitSound").value){releaseHold();message("");}
      el("fingerNumber").value=i;el("kitSound").value=k.pads[i];
      owner.finger(i,100);b.setAttribute("aria-pressed","true");draw();
    });
    function up(){if(owner){owner.finger(i,0);owner=null;}b.setAttribute("aria-pressed","false");}
    b.onpointerdown=e=>{if(e.button===0){b.setPointerCapture(e.pointerId);down();}};
    b.onpointerup=b.onpointercancel=b.onlostpointercapture=b.onblur=up;
    b.onkeydown=e=>{if(["Space","Enter"].includes(e.code)){e.preventDefault();if(!e.repeat)down();}};
    b.onkeyup=e=>{if(["Space","Enter"].includes(e.code)){e.preventDefault();up();}};
    b.onclick=e=>{if(e.detail===0 && !owner){down();up();}};
    b.setAttribute("aria-pressed","false");return b;
  });
  el("fingerGrid").replaceChildren(...tiles);
  function releaseHold(){
    el("kitHold").checked=false;rack?.releaseKitHit();
  }
  function open(next,files,isLinked){
    releaseHold();
    rack=next;rows=files;linkedMode=isLinked;projectKey=bindingKey();
    choices("kitSample",[["","Empty"],...rows.map(r=>[r.id,r.name])]);
    el("kitTitle").textContent=isLinked?"Drum kit · followed project":"Drum kit · simulator";
    for(const id of ["kitLoop","kitSave","kitLoad"])el(id).hidden=isLinked;
    el("kitControls").hidden=false;draw();
  }
  el("simulateKit").onclick=guarded(async()=>{
    if(!ctx)ctx=new AudioContext();
    await ctx.resume();
    if(!node){
      await ctx.audioWorklet.addModule("./drum-worklet.js");
      const response=await fetch("./drum-engine.wasm");
      if(!response.ok)throw Error("Could not load drum mixer");
      const module=await WebAssembly.compile(await response.arrayBuffer());
      const samples=names.map((_,i)=>demoSample(i,ctx.sampleRate));
      node=new AudioWorkletNode(ctx,"buddy-drum-engine",{numberOfInputs:0,numberOfOutputs:1,outputChannelCount:[1],
        processorOptions:{module,samples}});
      node.connect(ctx.destination);
    }
    if(!sim){
      const kit={binding:()=>({pack:0,project:0}),sendKitHit(packet){node.port.postMessage(packet);return true;}};
      sim=engineSlots({kit,fm:{send(){}},report:message,storage:{getItem:k=>drafts.get(k),setItem:(k,v)=>drafts.set(k,v)}});
      sim.setKit(newKit(names.map((_,i)=>i)));
    }
    open(sim,names.map((name,id)=>({name,id})),false);message("Simulator audio ready");
  });
  el("linkedKit").onclick=guarded(()=>{
    const k=linked();
    if(!k?.binding()){message("Follow a Rhythm project first");return;}
    stop();open(k.rack,k.sampleList(),true);
    message("Assignments use the followed project draft. Archive it from the recording panel. Playback needs the polyphonic Rhythm endpoint.");
  });
  const change=(id,f)=>el(id).onchange=guarded(()=>{const k=edit();f(k);rack.setKit(k);draw();});
  el("kitSound").onchange=el("fingerNumber").onchange=el("kitStep").onchange=guarded(()=>{releaseHold();draw();message("");});
  change("kitSample",k=>{const v=el("kitSample").value;k.sounds[+el("kitSound").value]=v===""?null:+v;});
  el("mapFinger").onclick=guarded(()=>{const k=edit();k.pads[+el("fingerNumber").value]=+el("kitSound").value;rack.setKit(k);draw();});
  change("kitShape",k=>{k.shape=el("kitShape").selectedIndex;if(k.shape<4)k.positions=placePads(k.shape,k.positions[0]);});
  change("kitAnchor",k=>{
    const pos=+el("kitAnchor").value,pad=+el("fingerNumber").value;
    if(k.shape!==4)k.positions=placePads(k.shape,pos);
    else{const other=k.positions.indexOf(pos);if(other>=0)k.positions[other]=k.positions[pad];k.positions[pad]=pos;}
  });
  el("kitAudition").onclick=guarded(()=>{edit();if(!rack.strikeSound(+el("kitSound").value,100))message("Empty sound or Rhythm renderer unavailable");});
  el("kitToggle").onclick=guarded(()=>{const k=edit();if(!rack.snapshot()[0]?.kit)rack.setKit(k);
    rack.toggleKitStep(+el("kitStep").value,+el("kitSound").value);draw();message("");});
  // One gesture, two scopes: with the hit held, the controls write locks on that hit only.
  function hold(){
    rack.releaseKitHit();rack.selectKitSound(+el("kitSound").value);
    if(el("kitHold").checked && !rack.holdKitHit(+el("kitStep").value,+el("kitSound").value)){
      el("kitHold").checked=false;message("No hit for this sound on this step");return false;
    }
    return true;
  }
  el("kitHold").onchange=guarded(()=>{edit();hold();draw();});
  for(const [id,input] of Object.entries(controls))el(input).onchange=guarded(()=>{
    edit();const target=+el(input).value;
    if(!hold()){draw();return;}
    draw();
    rack.editKitSound(id,target-el(input).value);draw();
  });
  function clearLocks(ids,feedback){
    edit();el("kitHold").checked=true;
    if(!hold()){draw();return;}
    for(const id of ids)rack.clearKitLock(id);
    draw();message(feedback);
  }
  for(const button of clearButtons){
    const id=button.dataset.kitClear,label=el(controls[id]).labels[0].textContent;
    button.onclick=guarded(()=>clearLocks([id],label+" lock cleared"));
  }
  el("kitClearLocks").onclick=guarded(()=>clearLocks(Object.keys(controls),"Hit locks cleared"));
  el("kitLoop").onclick=guarded(()=>{if(running){stop();return;}running=true;sim.receiveCR([250]);sim.receiveCR([248]);
    timer=setInterval(()=>sim.receiveCR([248]),60000/(120*24));el("kitLoop").textContent="Stop simulator loop";});
  el("kitSave").onclick=guarded(()=>{localStorage.setItem(file,JSON.stringify(sim.snapshot()));message("Simulator project saved");});
  el("kitLoad").onclick=guarded(()=>{const data=localStorage.getItem(file);if(!data)throw Error("Save a simulator project first");
    stop();releaseHold();sim.restore(JSON.parse(data));draw();message("Simulator project reloaded");});
  window.addEventListener("pagehide",stop);
}
