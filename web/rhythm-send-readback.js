// Passive observations on the documented Circuit Rhythm sampler-part MIDI CCs.
const labels={31:"reverb",32:"delay"};
const empty=()=>Array.from({length:8},(_,i)=>({track:i+1,delay:null,reverb:null}));
const validMap=m=>Array.isArray(m) && m.length===8 && new Set(m).size===8 &&
  Array.from(m).every(c=>Number.isInteger(c) && c>=0 && c<15); // MIDI ch.16 is reserved for project selection.
export function rhythmSendReadback(publish=()=>{}){
  let owner=null,map=null,tracks=empty();
  const snapshot=()=>({source:"rhythm-midi-cc",active:!!map,tracks:tracks.map(t=>({...t}))});
  function bind(binding,channels){
    const next=binding && validMap(channels)?channels:null;
    if(owner===binding && (next===map || next && map && next.every((c,i)=>c===map[i])))return;
    owner=binding;map=next?.slice()??null;tracks=empty();publish(snapshot());
  }
  function receive(d){
    if(!map || d?.length!==3 || !Number.isInteger(d[0]) || d[0]<176 || d[0]>=191 ||
       !Number.isInteger(d[1]) || !Object.hasOwn(labels,d[1]) ||
       !Number.isInteger(d[2]) || d[2]<0 || d[2]>127)return false;
    const i=map.indexOf(d[0]-176);
    if(i<0)return false;
    const type=labels[d[1]];
    if(tracks[i][type]!==d[2]){tracks[i][type]=d[2];publish(snapshot());}
    return true;
  }
  return {bind,receive,snapshot};
}
