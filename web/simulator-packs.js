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
