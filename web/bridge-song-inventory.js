// Native directory names are location hints, not verified Song Manager revisions.
// The USB Bridge never loads or saves a project from this catalogue.
import {rhythmDirectory,rhythmProjects,fetchRhythmProject,fetchRhythmSample} from "./rhythm-sample.js";
import {nativeReferencedSampleSlots,sampleWrapper} from "./song-file-evidence.js";
import {songTitleLocator,decodeSongTitleRecord,SONG_TITLE_BYTES,NATIVE_PROJECT_BYTES} from "./song-title-record.js";
const online=pair=>pair?.input?.state==="connected"&&pair?.output?.state==="connected";
const stoppedError=playing=>Error(playing?"Rhythm reports playing. Press Stop before scanning native project names.":"No Stop observed on this connection. Press Stop on the Rhythm before scanning native project names.");

export function bridgeSongInventory({access,canScan=()=>true,onInvalidated=()=>{}}){
  let link=null,stop=null,playing=false,epoch=0;
  let catalog=new Set();
  function invalidate(reason){
    catalog.clear();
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
  function readScope(){
    const pair=link,interval=stop,ticket=++epoch;
    if(!online(pair)||!interval)throw stoppedError(playing);
    const permit=()=>ticket===epoch&&pair===link&&online(pair)&&stop===interval&&canScan();
    const check=()=>{if(!permit())throw Error("Song scan interrupted. Stop the Rhythm and scan again.");};
    return {check,options:{pair,permit,strict:true}};
  }
  function latestTitle(locators,project){
    const candidates=locators.filter(title=>title?.project===project);
    candidates.sort((a,b)=>a.generation-b.generation);
    // Only the head of an unbroken, unique title history may bind.
    if(!candidates.length)return null;
    return candidates.every((entry,i)=>entry.valid&&entry.generation===i+1)?candidates.at(-1):false;
  }
  async function scan({includeBuddyTitles=false,onProgress=()=>{}}={}){
    catalog.clear();
    const {check,options}=readScope();
    check();
    const packs=await rhythmDirectory(access,undefined,options);
    check();
    const songs=[];
    for(const [index,pack] of packs.entries()){
      check();
      if(includeBuddyTitles)onProgress(index+1,packs.length);
      const projects=await rhythmProjects(access,pack.id,options);
      check();
      if(!includeBuddyTitles){
        for(const project of projects)songs.push({pack:pack.id,packName:pack.name,project:project.id,name:project.name});
        continue;
      }
      const pcm=await rhythmDirectory(access,pack.id,options);
      check();
      const locators=pcm.map(songTitleLocator);
      for(const project of projects){
        const latest=latestTitle(locators,project.id);
        const row={pack:pack.id,packName:pack.name,project:project.id,name:project.name,nativeName:project.name,
          titleState:latest===null?"native":"unverified"};
        if(latest){
          const marker=await fetchRhythmSample(access,pack.id,latest.slot,{...options,allowShortFile:true,maximumSize:SONG_TITLE_BYTES});
          check();
          const native=await fetchRhythmProject(access,pack.id,project.id,{...options,maximumSize:NATIVE_PROJECT_BYTES});
          check();
          const title=decodeSongTitleRecord(marker,native,pack.id,project.id,latest.generation);
          if(title!==null){row.name=title;row.titleState="verified";}
        }
        songs.push(row);
      }
      // Match both inventories after observing the bytes. An unseen same-name
      // in-place edit is not a directory change; this is not an atomic snapshot.
      const pcmAgain=await rhythmDirectory(access,pack.id,options);check();
      const projectsAgain=await rhythmProjects(access,pack.id,options);check();
      if(JSON.stringify(pcmAgain)!==JSON.stringify(pcm)||JSON.stringify(projectsAgain)!==JSON.stringify(projects))
        throw Error("Rhythm project or sample directory changed. Scan again.");
    }
    // A different pack directory at the end invalidates the entire result.
    // Same-name in-place native content edits cannot be detected by this list.
    const confirmed=await rhythmDirectory(access,undefined,options);
    check();
    if(JSON.stringify(confirmed)!==JSON.stringify(packs))throw Error("Rhythm pack directory changed. Scan again.");
    catalog=new Set(songs.map(row=>Object.freeze(row)));
    return songs;
  }
  async function checkSamples(row,onProgress=()=>{}){
    const changed=()=>{throw Error("Song or directory changed. Scan again.");};
    if(!catalog.has(row))changed();
    const {check,options}=readScope(),{pack,project}=row;
    async function directories(){
      const packs=await rhythmDirectory(access,undefined,options);check();
      if(!packs.some(p=>p.id===pack&&p.name===row.packName))changed();
      const projects=await rhythmProjects(access,pack,options);check();
      if(!projects.some(p=>p.id===project&&p.name===(row.nativeName??row.name)))changed();
      const pcm=await rhythmDirectory(access,pack,options);check();
      return {packs,projects,pcm};
    }
    const before=await directories();
    const readProject=()=>fetchRhythmProject(access,pack,project,{...options,maximumSize:NATIVE_PROJECT_BYTES});
    const native=await readProject();check();
    const slots=nativeReferencedSampleSlots(native);
    if(row.titleState==="verified"){
      const latest=latestTitle(before.pcm.map(songTitleLocator),project);
      if(!latest)changed();
      const marker=await fetchRhythmSample(access,pack,latest.slot,{...options,maximumSize:SONG_TITLE_BYTES});
      check();
      if(decodeSongTitleRecord(marker,native,pack,project,latest.generation)!==row.name)changed();
    }
    const listed=new Set(before.pcm.map(p=>p.id)),issues=[];
    let done=0;
    for(const slot of slots){
      onProgress(++done,slots.size);
      if(!listed.has(slot)){issues.push("PCM "+slot+" missing");continue;}
      const bytes=await fetchRhythmSample(access,pack,slot,{...options,allowShortFile:true});
      check();
      try{sampleWrapper(bytes);}
      catch{issues.push("PCM "+slot+" invalid audio");}
    }
    const again=await readProject();check();
    if(again.length!==native.length||native.some((byte,i)=>again[i]!==byte))changed();
    const after=await directories();
    check();
    if(JSON.stringify(before)!==JSON.stringify(after))changed();
    return {total:slots.size,issues};
  }
  return {attach,observe,cancel,scan,checkSamples};
}

export function bindBridgeSongSearch(root){
  const scan=root.querySelector("#bridgeSongScan"),cancel=root.querySelector("#bridgeSongCancel");
  const search=root.querySelector("#bridgeSongFilter"),list=root.querySelector("#bridgeSongList");
  const buddy=root.querySelector("#bridgeSongBuddyTitles");
  const status=root.querySelector("#bridgeSongStatus"),guide=root.querySelector("#bridgeSongGuide");
  const inspect=root.querySelector("#bridgeSongCheck"),samples=root.querySelector("#bridgeSongSamples");
  let api=null,connected=false,serial=0,rows=[],selected=null;
  function select(row){
    selected=row;
    inspect.hidden=!row;
    samples.textContent="";
  }
  const label=row=>`Pack ${row.pack+1} · ${row.packName} · Project ${row.project+1}`;
  function render(){
    const query=search.value.trim().normalize("NFC").toLowerCase();
    const found=rows.filter(row=>(row.name+" "+(row.nativeName??"")+" "+label(row)).normalize("NFC").toLowerCase().includes(query));
    select(null);
    list.replaceChildren();
    guide.textContent="";
    for(const row of found){
      const button=document.createElement("button");
      button.type="button";
      button.textContent=row.name+" · "+label(row)+(row.titleState==="unverified"?" · Buddy title unverified":"");
      button.onclick=()=>{
        select(row);
        const evidence=row.titleState==="verified"?" Buddy title matched the saved native file during the scan.":
          row.titleState==="unverified"?" Buddy title could not be verified; showing native name.":"";
        guide.textContent=`On the Rhythm, select ${label(row)} (Projects page ${Math.floor(row.project/32)+1}, pad ${row.project%32+1}). This is a saved title only; project contents and Buddy files are not verified or loaded.`+evidence;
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
    select(null);
    list.replaceChildren();
    guide.textContent="";
    search.value="";
    search.disabled=true;
    cancel.disabled=true;
    inspect.disabled=list.inert=false;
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
    invalidate(buddy.checked?"Checking Buddy titles and native files…":"Reading saved title directories…");
    const id=serial;
    scan.disabled=true;cancel.disabled=false;
    try{
      const result=await api.scan({includeBuddyTitles:buddy.checked,onProgress:(done,total)=>{
        if(id===serial)status.textContent=`Checking Buddy titles · pack ${done} of ${total}…`;
      }});
      if(id!==serial||!connected||!root.open)return;
      rows=result;
      search.disabled=false;
      render();
    }catch(error){if(id===serial)status.textContent=error.message;}
    finally{if(id===serial){scan.disabled=!connected;cancel.disabled=true;}}
  };
  inspect.onclick=async()=>{
    if(!api||!connected||!selected||inspect.disabled)return;
    const id=serial;
    scan.disabled=inspect.disabled=search.disabled=list.inert=true;
    cancel.disabled=false;
    samples.textContent="Reading the saved project…";
    try{
      const {total,issues}=await api.checkSamples(selected,(done,count)=>{
        if(id===serial)samples.textContent=`Checking sample ${done} of ${count}…`;
      });
      if(id!==serial)return;
      samples.textContent=issues.length?
        issues.join(" · ")+". Check the assignments or restore the pack from backup, then scan again.":
        total?`Checked ${total} distinct sample ${total===1?"slot":"slots"} including Sample Flips. WAV format and transfer checks passed.`:
          "No assigned samples or stored Sample Flips found.";
    }catch(error){if(id===serial)invalidate("Sample check incomplete. "+error.message);}
    finally{
      if(id===serial){
        scan.disabled=inspect.disabled=search.disabled=list.inert=false;
        cancel.disabled=true;
      }
    }
  };
  cancel.onclick=()=>{api?.cancel();invalidate("Song scan cancelled.");};
  buddy.onchange=()=>{api?.cancel();invalidate("Title search mode changed. Scan again after Stop.");};
  root.addEventListener("toggle",()=>{if(!root.open){api?.cancel();invalidate();}});
  search.oninput=render;
  return {link,invalidate,setApi(value){api=value;invalidate();}};
}
