import assert from "node:assert/strict";
import {test} from "node:test";
import {SONG_FEATURES, validateSongManifest, verifySongRevision, rebuildSongIndex} from "../../web/song-manifest.js";

const A="11111111-1111-4111-8111-111111111111",B="22222222-2222-4222-8222-222222222222";
const hash=hex=>({algorithm:"sha256",value:hex.repeat(64)});
const binding={libraryId:"card-A",packId:"pack-A",packSlot:4,projectSlot:6};
const file=(id,kind,space,slot,name,hex)=>({id,kind,locator:{space,slot,name},size:128,checksum:hash(hex)});
const native=file("native","ncs","project",6,"05_Backbeat.ncs","a");
const part={...file("parts","cbpt","pcm",10,"10_CB Parts 06-0001.wav","b"),generation:1};
const take=file("take","take","pcm",11,"11_CB Take 01.wav","c");
const features=()=>Object.fromEntries(SONG_FEATURES.map(key=>[key,{state:"absent",files:[]}]));
function fixture(overrides={}){
  const tree=features();
  for(const key of ["project","patterns","mixer","fx"])tree[key]={state:"present",files:["native"]};
  for(const key of ["engineAssignments","patches","verseFill","arp","kit"])tree[key]={state:"present",files:["parts"]};
  tree.takes={state:"present",files:["parts","take"]};
  return {version:1,songId:A,revision:1,name:"Night / Café?",route:"dock",binding:{...binding},
    files:[structuredClone(native),structuredClone(part),structuredClone(take)],features:tree,...overrides};
}
function record(manifest,patch={}){
  return {stage:"committed",manifest,readback:structuredClone(manifest),
    evidence:{binding:structuredClone(manifest.binding),files:manifest.files.map(f=>({...structuredClone(f),state:"verified"})),
      features:Object.fromEntries(Object.entries(manifest.features).map(([key,f])=>[key,f.state]))},...patch};
}
const audit=(records,libraryId="card-A")=>rebuildSongIndex(records,{libraryId});

test("strict versioned manifest names and typed file ownership",()=>{
  const m=fixture();
  const parsed=validateSongManifest(m);
  assert.deepEqual(parsed,m);
  assert.notEqual(parsed,m);
  const bad=[
    {...m,version:2},{...m,route:["dock"]},{...m,name:" "},{...m,name:"a".repeat(65)},{...m,name:"bad\nname"},
    {...m,songId:"Night"},{...m,revision:0},{...m,binding:{...binding,projectSlot:0}},
    {...m,binding:{...binding,libraryId:""}},{...m,files:[...m.files,m.files[0]]},
    {...m,files:[...m.files,{...take,id:"dup"}]},
    {...m,files:[native,{...part,kind:"cbSQ"},take]},
    {...m,files:[{...native,locator:{...native.locator,slot:7}},part,take]},
    {...m,files:[native,{...part,generation:2},take]},
    {...m,files:[native,part,{...take,checksum:hash("z")}]},
    {...m,files:[native,part,{...take,locator:{...take.locator,name:"11_bad:stream.wav"}}]},
    {...m,features:{...m.features,takes:{state:"present",files:["parts"]}}},
    {...m,features:{...m.features,takes:{state:"present",files:["not-present"]}}},
    {...m,features:{...m.features,project:{state:"absent",files:[]}}},
    {...m,features:{...m.features,buddyPlayKnobs:{state:"present",files:["native"]}}},
    {...m,features:{...m.features,samples:{state:"present",files:["native"]}}}
  ];
  for(const input of bad)assert.throws(()=>validateSongManifest(input));
  const omitted=fixture();delete omitted.features.mixer;
  assert.throws(()=>validateSongManifest(omitted));
});

test("observed dependency status, not a name or claimed manifest, controls verification",()=>{
  const m=fixture();
  assert.equal(verifySongRevision(record(m)).state,"verified");
  const changed=record(m);changed.evidence.files[2].checksum=hash("d");
  assert.equal(verifySongRevision(changed).state,"incomplete");
  assert.equal(verifySongRevision(changed).files.find(x=>x.id==="take").state,"changed");
  const missing=record(m);missing.evidence.files.pop();
  assert.equal(verifySongRevision(missing).files.find(x=>x.id==="take").state,"missing");
  const wrong=record(m);wrong.evidence.binding.libraryId="card-B";
  assert.equal(verifySongRevision(wrong).state,"wrong-binding");
  const reused=record(m);reused.evidence.files[0].checksum=hash("d");
  assert.equal(verifySongRevision(reused).state,"incomplete");
  const unsupported=fixture();unsupported.features.arrangement={state:"unsupported",files:[]};
  assert.equal(verifySongRevision(record(unsupported)).state,"incomplete");
  const absentUnverified=record(m);delete absentUnverified.evidence.features.arrangement;
  assert.equal(verifySongRevision(absentUnverified).features.arrangement,"unverified");
  assert.equal(verifySongRevision(absentUnverified).state,"incomplete");
  const noCoverage=record(m);delete noCoverage.evidence.features.patches;
  assert.equal(verifySongRevision(noCoverage).state,"incomplete");
  const malformed=record(m);malformed.evidence.files.push(malformed.evidence.files[2]);
  assert.equal(verifySongRevision(malformed).state,"incomplete");
});

test("index rebuild ignores staged/torn publication and uses only a verified revision",()=>{
  const first=fixture(),second=fixture({revision:2,name:"Renamed"});
  const staged=record(second,{stage:"staged"});
  const torn=record(second,{readback:{...second,name:"other"}});
  const failed=record(second);failed.evidence.files[2].state="corrupt";
  let idx=audit([staged,torn,record(first)]);
  assert.equal(idx.songs[0].latest.revision,1);
  assert.equal(idx.songs[0].latest.name,first.name);
  assert.ok(idx.rejected.length===2);
  idx=audit([record(first),failed]);
  assert.equal(idx.songs[0].latest.revision,1);
  assert.equal(idx.songs[0].revisions.find(x=>x.revision===2).state,"incomplete");
  idx=audit([record(second),record(first)]);
  assert.equal(idx.songs[0].id,A);
  assert.equal(idx.songs[0].latest.name,"Renamed");
  assert.equal(idx.songs[0].latest.revision,2);
  assert.deepEqual(idx,audit([record(first),record(second)]));
});

test("distinct song IDs retain duplicate titles; wrong card and reused slot cannot silently open",()=>{
  const first=fixture(),other=fixture({songId:B,binding:{...binding,packId:"pack-B",packSlot:5}});
  const idx=audit([record(first),record(other)]);
  assert.equal(idx.songs.length,2);
  assert.equal(idx.songs[0].latest.name,idx.songs[1].latest.name);
  assert.notEqual(idx.songs[0].id,idx.songs[1].id);
  assert.equal(audit([record(first)],"card-B").songs.length,0);
  const reused=fixture({songId:B});
  const collision=audit([record(first),record(reused)]);
  assert.equal(collision.songs.length,2);
  assert.ok(collision.songs.every(x=>x.latest===null));
  assert.ok(collision.songs.every(x=>x.state==="ambiguous-binding"));
});

test("duplicate or conflicting revisions are not selected; legacy entries remain explicitly unverified",()=>{
  const m=fixture(),conflict=fixture({name:"Other"});
  let idx=audit([record(m),record(conflict)]);
  assert.equal(idx.songs[0].latest,null);
  assert.equal(idx.songs[0].state,"ambiguous-revision");
  idx=audit([record(m),record(m)]);
  assert.equal(idx.songs[0].latest.revision,1);
  idx=audit([{stage:"legacy",name:"Old song",binding:{...binding}}]);
  assert.equal(idx.songs.length,0);
  assert.equal(idx.legacy.length,1);
  assert.equal(idx.legacy[0].state,"unverified");
  assert.equal(idx.legacy[0].name,"Old song");
});

test("bridge, simulator and desktop sources are distinct; observed coverage is explicit",()=>{
  for(const [route,kind,space,slot,name] of [
    ["bridge","ncs","project",6,"05_Backbeat.ncs"],
    ["simulator","simulator","simulator",null,"Backbeat.json"],
    ["desktop","desktop","desktop",null,"song-0.json"]
  ]){
    const tree=features(),root=file("project",kind,space,slot,name,"e");
    tree.project={state:"present",files:["project"]};
    const song=fixture({route,files:[root],features:tree});
    assert.equal(verifySongRevision(record(song)).state,"verified");
    const duplicateName=fixture({route,files:[root],features:tree,name:"Another"});
    assert.equal(validateSongManifest(duplicateName).name,"Another");
    const unexpected=structuredClone(song);
    unexpected.files.push(part);
    unexpected.features.engineAssignments={state:"present",files:["parts"]};
    assert.throws(()=>validateSongManifest(unexpected));
  }
  const missingProject=fixture();
  missingProject.features.project={state:"missing",files:["native"]};
  assert.equal(verifySongRevision(record(missingProject)).state,"incomplete");
  const observedButDifferent=record(fixture());
  observedButDifferent.evidence.features.arrangement="present";
  assert.equal(verifySongRevision(observedButDifferent).state,"incomplete");
});
