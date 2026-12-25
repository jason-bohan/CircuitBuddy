// Native directory names are location hints, not verified Song Manager revisions.
// The USB Bridge never loads or saves a project from this catalogue.
import {rhythmDirectory,rhythmProjects} from "./rhythm-sample.js";
const online=pair=>pair?.input?.state==="connected"&&pair?.output?.state==="connected";
const stoppedError=playing=>Error(playing?"Rhythm reports playing. Press Stop before scanning native project names.":"No Stop observed on this connection. Press Stop on the Rhythm before scanning native project names.");

export function bridgeSongInventory({access,canScan=()=>true,onInvalidated=()=>{}}){
  let link=null,stop=null,playing=false,epoch=0;
  function invalidate(reason){
    epoch++;
    onInvalidated(reason);
  }
  function attach(input,output){
    if(online({input,output})&&link?.input===input&&link?.output===output)return;
    link=online({input,output})?{input,output}:null;
    stop=null;playing=false;
    invalidate("Rhythm connection changed.");
  }
  function observe(input,data){
    if(!online(link)||input!==link.input)return;
    if(data.length===1 && [250,251,252].includes(data[0])){
      playing=data[0]!==252;
      stop=playing?null:{};
      invalidate(stop?"Rhythm stopped. Scan again.":"Rhythm started. Scan again after Stop.");
    }else if(data.length===3 && data[0]===175 && data[1]===112 && data[2]>=24 && data[2]<=31){
      // Buddy Grid reports kit playback even if realtime MIDI is disabled.
      // Positive evidence revokes Stop; idle kit flags, exit and F8 do not grant it.
      if(stop||!playing){playing=true;stop=null;invalidate("Rhythm reports playing. Scan again after Stop.");}
    }else if(data.length===2 && data[0]===207){
      invalidate("Rhythm project changed. Scan again.");
    }
  }
  function cancel(){invalidate("Song scan cancelled.");}
  async function scan(){
    const pair=link,interval=stop,ticket=++epoch;
    if(!online(pair)||!interval)throw stoppedError(playing);
    const permit=()=>ticket===epoch&&pair===link&&online(pair)&&stop===interval&&canScan();
    const check=()=>{if(!permit())throw Error("Song scan interrupted. Stop the Rhythm and scan again.");};
    const options={pair,permit,strict:true};
    check();
    const packs=await rhythmDirectory(access,undefined,options);
    check();
    const songs=[];
    for(const pack of packs){
      const projects=await rhythmProjects(access,pack.id,options);
      check();
      for(const project of projects)songs.push({pack:pack.id,packName:pack.name,project:project.id,name:project.name});
    }
    // A different pack directory at the end invalidates the entire result.
    // Same-name in-place native content edits cannot be detected by this list.
    const confirmed=await rhythmDirectory(access,undefined,options);
    check();
    if(JSON.stringify(confirmed)!==JSON.stringify(packs))throw Error("Rhythm pack directory changed. Scan again.");
    return songs;
  }
  return {attach,observe,cancel,scan};
}

export function bindBridgeSongSearch(root){
  const scan=root.querySelector("#bridgeSongScan"),cancel=root.querySelector("#bridgeSongCancel");
  const search=root.querySelector("#bridgeSongFilter"),list=root.querySelector("#bridgeSongList");
  const status=root.querySelector("#bridgeSongStatus"),guide=root.querySelector("#bridgeSongGuide");
  let api=null,connected=false,serial=0,rows=[];
  const label=row=>`Pack ${row.pack+1} · ${row.packName} · Project ${row.project+1}`;
  function render(){
    const query=search.value.trim().normalize("NFC").toLowerCase();
    const found=rows.filter(row=>(row.name+" "+label(row)).normalize("NFC").toLowerCase().includes(query));
    list.replaceChildren();
    guide.textContent="";
    for(const row of found){
      const button=document.createElement("button");
      button.type="button";
      button.textContent=row.name+" · "+label(row);
      button.onclick=()=>{
        guide.textContent=`On the Rhythm, select ${label(row)} (Projects page ${Math.floor(row.project/32)+1}, pad ${row.project%32+1}). This is a saved title only; project contents and Buddy files are not verified or loaded.`;
      };
      const entry=document.createElement("li");
      entry.append(button);
      list.append(entry);
    }
    status.textContent=found.length===1?"1 saved title":found.length+" saved titles";
  }
  function invalidate(reason="Scan saved titles after Stop."){
    serial++;
    rows=[];
    list.replaceChildren();
    guide.textContent="";
    search.value="";
    search.disabled=true;
    cancel.disabled=true;
    scan.disabled=!connected||!api;
    status.textContent=reason;
  }
  function link(ready){
    connected=ready;
    root.hidden=!ready;
    if(!ready){root.open=false;invalidate("Rhythm disconnected.");}
    else scan.disabled=!api;
  }
  scan.onclick=async()=>{
    if(!api||!connected)return;
    invalidate("Reading saved title directories…");
    const id=serial;
    scan.disabled=true;cancel.disabled=false;
    try{
      const result=await api.scan();
      if(id!==serial||!connected||!root.open)return;
      rows=result;
      search.disabled=false;
      render();
    }catch(error){if(id===serial)status.textContent=error.message;}
    finally{if(id===serial){scan.disabled=!connected;cancel.disabled=true;}}
  };
  cancel.onclick=()=>{api?.cancel();invalidate("Song scan cancelled.");};
  root.addEventListener("toggle",()=>{if(!root.open){api?.cancel();invalidate();}});
  search.oninput=render;
  return {link,invalidate,setApi(value){api=value;invalidate();}};
}
