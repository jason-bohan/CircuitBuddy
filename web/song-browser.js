// SM7 read-only browser/controller for independently observed song revisions.
// Never loads files, changes transport/project, or writes to the card.
import {rebuildSongIndex} from "./song-manifest.js";
import {createSongSelectionGate} from "./song-selection.js";

const token=value=>typeof value==="string"&&/^[A-Za-z0-9_-]{1,96}$/.test(value);
const folded=value=>value.normalize("NFC").toLowerCase();
const cmp=(a,b)=>a<b?-1:a>b?1:0;
const two=value=>String(value).padStart(2,"0");
const location=binding=>binding?
  `Pack ${two(binding.packSlot+1)} / Project ${two(binding.projectSlot)}`:"Location unknown";
function songRow(song){
  const revision=song.latest??song.revisions.find(r=>r.manifest)??null;
  const verified=song.state==="verified"&&song.latest?.state==="verified";
  // A blocked ambiguous row may show a known candidate for inspection, but is
  // never an openable row. In particular do not derive identity from its title.
  return {key:"song:"+song.id,songId:song.id,name:revision?.name??"Unknown title",
    revision:revision?.revision??null,binding:revision?.binding??null,
    location:location(revision?.binding),state:song.state,
    route:revision?.manifest?.route??null,
    openable:verified&&["dock","bridge"].includes(revision.manifest.route),
    newerUnverified:verified&&song.revisions.some(r=>r.revision>song.latest.revision)};
}
function revisionDetail(r){
  return {revision:r.revision,name:r.name??null,state:r.state,binding:r.binding??null,
    features:r.features??{},files:r.manifest?.files.map(file=>({
      id:file.id,kind:file.kind,locator:file.locator,
      state:r.files?.find(f=>f.id===file.id)?.state??"unverified"
    }))??[]};
}
function orderRows(index){
  const rows=index.songs.map(songRow);
  index.legacy.forEach((entry,i)=>rows.push({
    key:"legacy:"+i,songId:null,revision:null,name:entry.name,binding:entry.binding,
    location:location(entry.binding),state:"legacy-unverified",route:null,openable:false,newerUnverified:false
  }));
  return rows.sort((a,b)=>cmp(folded(a.name),folded(b.name))||
    cmp(a.binding?.packSlot??64,b.binding?.packSlot??64)||
    cmp(a.binding?.projectSlot??65,b.binding?.projectSlot??65)||cmp(a.key,b.key));
}

export function createSongBrowser(){
  let serial=0,viewId=0,scanId=0,libraryId=null,status="idle",index=null;
  let rows=[],filter="",selectedKey=null,active=null;
  function next(){
    if(serial===Number.MAX_SAFE_INTEGER)throw Error("Song browser counter exhausted");
    return ++serial;
  }
  function changed(){
    active=null;
    viewId=next();
  }
  const visible=()=>rows.filter(row=>folded(row.name+" "+row.location).includes(folded(filter)));
  const current=()=>visible().find(row=>row.key===selectedKey);
  function detail(){
    const row=current();
    if(!row)return null;
    const song=index?.songs.find(s=>s.id===row.songId);
    return {...row,revisions:song?.revisions.map(revisionDetail)??[]};
  }
  function plan(){
    return active?{openId:active.id,...active.gate.snapshot()}:null;
  }
  function snapshot(){
    return structuredClone({viewId,scanId,libraryId,status,filter,selectedKey,rows:visible(),
      detail:detail(),rejected:index?.rejected??[],open:plan()});
  }
  // A new scan first clears all cached choices; a delayed scan cannot populate
  // a newer card. The adapter must supply the actual observed library ID and
  // call beginScan(null) on disconnect/unknown card.
  function beginScan(observedLibrary){
    libraryId=token(observedLibrary)?observedLibrary:null;
    scanId=next();status=libraryId?"scanning":"unknown-library";
    index=null;rows=[];selectedKey=null;filter="";
    changed();
    return scanId;
  }
  function completeScan(id,records){
    if(id!==scanId||status!=="scanning")return false;
    try{
      index=rebuildSongIndex(records,{libraryId});
      rows=orderRows(index);status="ready";
    }catch{
      index=null;rows=[];status="scan-failed";
    }
    changed();
    return status==="ready";
  }
  function setFilter(id,value){
    if(id!==viewId||status!=="ready"||typeof value!=="string"||
      new TextEncoder().encode(value).length>64)return false;
    filter=value;
    // No implicit selection after filtering. A fresh explicit SELECT is needed.
    selectedKey=null;changed();return true;
  }
  function select(id,key){
    if(id!==viewId||status!=="ready"||!visible().some(row=>row.key===key))return false;
    selectedKey=key;changed();return true;
  }
  function move(id,delta){
    if(id!==viewId||status!=="ready"||!Number.isSafeInteger(delta)||!delta)return false;
    const choices=visible();
    if(!choices.length)return false;
    const old=choices.findIndex(row=>row.key===selectedKey);
    const at=old<0?(delta>0?0:choices.length-1):Math.max(0,Math.min(choices.length-1,old+delta));
    selectedKey=choices[at].key;changed();return true;
  }
  function beginOpen(id,context){
    const row=current();
    if(id!==viewId||status!=="ready"||!row?.openable)return null;
    changed();
    // Each attempt has a browser-level ID in addition to the SM6 request ID,
    // so late replies cannot target a replacement gate even if its serial is 1.
    active={id:next(),gate:createSongSelectionGate()};
    active.gate.begin(index,{songId:row.songId,revision:row.revision},context);
    return plan();
  }
  function observeOpen(id,event){
    if(!active||active.id!==id)return null;
    active.gate.observe(event);
    return plan();
  }
  function takeHandoff(id,context){
    if(!active||active.id!==id)return null;
    const result=active.gate.takeHandoff(context);
    if(result)changed();
    return result;
  }
  function cancelOpen(id){
    if(!active||active.id!==id)return false;
    changed();return true;
  }
  return {beginScan,completeScan,setFilter,select,move,beginOpen,observeOpen,takeHandoff,cancelOpen,snapshot};
}
