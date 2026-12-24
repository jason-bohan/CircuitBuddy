export function simulatorPacks({paint, message, openProject, activePack, activeProject}) {
  let mode="", entries=[], pack=activePack, selected, request=0, offset=0;
  const packs=()=>[...new Set(entries.map(e=>e.pack))];
  function cells(){
    if(mode==="projects")return entries.filter(e=>e.pack===pack).map(e=>({index:e.slot-1,name:e.project}));
    // The hardware reserves the first pad for internal memory. Card pack 00 follows it.
    return packs().map(name=>({index:1+Number(name.slice(0,2)), name}));
  }
  function close(){request++;mode="";paint();}
  async function open(kind){
    if(mode===kind){close();return;}
    const token=++request;
    mode="loading";paint();
    try{
      const response=await fetch("/api/simulator/packs",{cache:"no-store"});
      if(!response.ok)throw Error("Pack list unavailable");
      const listing=await response.json();
      if(token!==request)return;
      entries=listing;mode=kind;pack=activePack;
      const choices=cells();
      selected=choices.find(c=>c.name===(kind==="packs"?pack:activeProject))??choices[0];
      offset=Math.floor((selected?.index??0)/32)*32;
      paint();
    }catch{
      if(token===request){close();message("Could not read packs from the simulator card");}
    }
  }
  function confirm(){
    if(!selected)return;
    if(mode==="packs"){
      const next=selected.name;
      const projects=entries.filter(e=>e.pack===next).sort((a,b)=>a.slot-b.slot);
      const project=projects.find(e=>next===activePack&&e.project===activeProject)??projects[0];
      if(project)openProject(next,project.project);
    }else if(mode==="projects")openProject(pack,selected.name);
  }
  return {
    open,close,confirm,active:()=>Boolean(mode),
    bank(d){
      if(!mode)return false;
      if(cells().some(c=>Math.floor(c.index/32)===offset/32+d)){offset+=32*d;paint();}
      return true;
    },
    press(i){
      if(!mode)return false;
      const cell=cells().find(c=>c.index===i+offset);
      if(cell){selected=cell;if(mode==="projects")confirm();else paint();}
      return true;
    },
    draw(pads,info){
      if(!mode)return;
      const choices=mode==="loading"?[]:cells();
      pads.forEach((pad,i)=>{
        const cell=choices.find(c=>c.index===i+offset);
        const current=Boolean(cell&&cell.index===selected?.index);
        pad.classList.toggle("on",Boolean(cell));pad.classList.remove("head","held","hit-muted");
        pad.style.outline=current?"2px solid white":"";
        pad.style.setProperty("--ink",current?"#ffffff":"#80d3ff");
        pad.title=cell?.name??"Empty";pad.setAttribute("aria-label",pad.title);
        pad.setAttribute("aria-pressed",String(current));
      });
      info.textContent=mode==="loading"?"Reading simulator card…":mode==="packs"
        ?"Packs · "+(selected?selected.name+" · Press Play to load":"No saved packs")
        :pack+" · "+(selected?selected.name+" · Tap a project to load":"No saved projects");
    }
  };
}

// Song Manager uses the same server-indexed identities as the physical-style pad picker.
export function bindSongLibrary({openProject,activePack,activeProject}){
  const open=document.getElementById("openSong"), dialog=document.getElementById("songLibrary");
  const search=document.getElementById("songSearch"), list=document.getElementById("songList");
  const count=document.getElementById("songCount");
  let songs=[],request;

  function render(){
    const query=search.value.trim().toLowerCase();
    const matches=songs.filter(s=>s.project.toLowerCase().includes(query)||s.pack.toLowerCase().includes(query));
    list.replaceChildren();
    count.textContent=matches.length===1?"1 song":matches.length+" songs";
    if(!matches.length){
      count.textContent=songs.length?"No matches. Try a different song or pack.":"No songs yet. Use Save project to add your first song.";
      return;
    }
    for(const song of matches){
      const row=document.createElement("button");
      const slot=document.createElement("span"), title=document.createElement("strong"), pack=document.createElement("span");
      slot.className="song-slot";
      slot.textContent=String(song.slot).padStart(2,"0");
      slot.setAttribute("aria-label","Slot "+song.slot);
      title.textContent=song.project;
      pack.className="song-pack";
      pack.textContent=song.pack;
      row.append(slot,title,pack);
      if(song.pack===activePack&&song.project===activeProject){
        row.setAttribute("aria-current","true");
        const current=document.createElement("span");
        current.className="song-current";
        current.textContent="Current";
        row.append(current);
      }
      row.onclick=()=>openProject(song.pack,song.project);
      list.append(row);
    }
    list.scrollTop=0;
  }

  open.hidden=false;
  document.getElementById("closeLibrary").onclick=()=>dialog.close();
  dialog.onclose=()=>{if(!dialog.open)request?.abort();};
  dialog.onkeydown=e=>{
    e.stopPropagation();
    if(e.key==="ArrowDown"||e.key==="ArrowUp"){
      const row=e.target.closest("#songList button");
      if(e.target!==search&&!row)return;
      e.preventDefault();
      if(e.key==="ArrowDown")(row?row.nextElementSibling:list.firstElementChild)?.focus();
      else if(row)(row.previousElementSibling??search).focus();
    }
    if(e.target===search&&e.key==="Enter"&&!e.isComposing&&list.childElementCount===1)
      list.firstElementChild.click();
  };
  search.oninput=render;
  open.onclick=async()=>{
    const op=request=new AbortController();
    search.value="";
    search.readOnly=true;
    songs=[];
    list.replaceChildren();
    count.textContent="Reading simulated card…";
    dialog.showModal();
    try{
      const response=await fetch("/api/simulator/packs",{cache:"no-store",
        signal:AbortSignal.any([op.signal,AbortSignal.timeout(8000)])});
      if(!response.ok)throw Error();
      const entries=await response.json();
      if(op!==request||!dialog.open)return;
      songs=entries.sort((a,b)=>a.project.localeCompare(b.project)||a.pack.localeCompare(b.pack));
      search.readOnly=false;
      render();
    }catch{
      if(op===request&&dialog.open)count.textContent="Could not read the simulated card. Close and reopen to retry.";
    }
  };
}
