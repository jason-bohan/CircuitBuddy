import assert from "node:assert/strict";
import {test} from "node:test";
import {SONG_FEATURES} from "../../web/song-manifest.js";
import {createSongBrowser} from "../../web/song-browser.js";

const A="11111111-1111-4111-8111-111111111111",B="22222222-2222-4222-8222-222222222222";
const sha=c=>({algorithm:"sha256",value:c.repeat(64)});
function record(id=A,pack=0,{revision=1,name="Same Café",missing=false,libraryId="card-A",route="dock"}={}){
  const binding={libraryId,packId:"pack-"+pack,packSlot:pack,projectSlot:6};
  const features=Object.fromEntries(SONG_FEATURES.map(key=>[key,{state:"absent",files:[]}]));
  features.project={state:"present",files:["native"]};
  features.takes={state:"present",files:["parts","take"]};
  const files=[
    {id:"native",kind:"ncs",locator:{space:"project",slot:6,name:"05_Test.ncs"},size:100,checksum:sha("a")},
    route==="bridge"?
      {id:"parts",kind:"cbSQ",locator:{space:"pcm",slot:10,name:"10_Bridge.wav"},size:250,checksum:sha("b")}:
      {id:"parts",kind:"cbpt",locator:{space:"pcm",slot:10,name:"10_CB Parts 06-0001.wav"},size:250,checksum:sha("b"),generation:1},
    {id:"take",kind:"take",locator:{space:"pcm",slot:11,name:"11_CB Take 01.wav"},size:500,checksum:sha("c")}
  ];
  const manifest={version:1,songId:id,revision,name,route,binding,files,features};
  return {stage:"committed",manifest,readback:structuredClone(manifest),evidence:{binding:structuredClone(binding),
    files:files.filter(f=>!missing||f.id!=="take").map(f=>({...structuredClone(f),state:"verified"})),
    features:Object.fromEntries(Object.entries(features).map(([key,f])=>[key,f.state]))}};
}
const recs=()=>[record(),record(B,4,{route:"bridge"})];
const context=(sequence=100,extra={})=>({connected:true,libraryId:"card-A",linkEpoch:10,sequence,
  packInventory:[{packId:"pack-0",packSlot:0},{packId:"pack-4",packSlot:4}],
  transport:"stopped",queued:false,edits:"clean",...extra});
function ready(browser,records=recs(),libraryId="card-A"){
  const scan=browser.beginScan(libraryId);
  assert.equal(browser.snapshot().status,"scanning");
  assert.equal(browser.completeScan(scan,records),true);
  return browser.snapshot();
}
function pick(browser,id){
  const view=browser.snapshot(),row=view.rows.find(r=>r.songId===id);
  assert.ok(row);
  assert.equal(browser.select(view.viewId,row.key),true);
  return browser.snapshot();
}
test("same-title rows use unambiguous pack/project labels; select by identity and filter by title",()=>{
  const b=createSongBrowser(),v=ready(b);
  assert.equal(v.selectedKey,null);
  assert.equal(v.rows.length,2);
  assert.equal(v.rows[0].name,v.rows[1].name);
  assert.deepEqual(v.rows.map(r=>r.location),["Pack 01 / Project 06","Pack 05 / Project 06"]);
  assert.equal(b.setFilter(v.viewId,"CAFE\u0301"),true);
  assert.equal(b.snapshot().rows.length,2);
  assert.equal(b.select(v.viewId,v.rows[0].key),false);
  const selected=pick(b,B);
  assert.equal(selected.detail.songId,B);
  assert.equal(selected.detail.revisions[0].files.find(f=>f.id==="take").state,"verified");
  const plan=b.beginOpen(selected.viewId,context());
  assert.equal(plan.state,"await-owner-selection");
  assert.equal(plan.target.songId,B);
  assert.equal(plan.target.binding.packSlot,4);
  assert.equal(plan.automatic,false);
  assert.equal(b.takeHandoff(plan.openId,context()),null);
});
test("missing or conflicting revisions stay inspectable, but cannot be selected for Open",()=>{
  const b=createSongBrowser();
  let v=ready(b,[record(A,0,{missing:true}),record(B,4),{stage:"legacy",name:"Old",binding:record().manifest.binding}]);
  assert.equal(v.rows.length,3);
  v=pick(b,A);
  assert.equal(v.detail.revisions[0].files.find(f=>f.id==="take").state,"missing");
  assert.equal(v.detail.revisions[0].features.takes,"incomplete");
  assert.equal(b.beginOpen(v.viewId,context()),null);
  assert.equal(v.rows.find(r=>r.name==="Old").openable,false);
  v=ready(b,[record(),record(B,0)]);
  assert.ok(v.rows.every(r=>r.state==="ambiguous-binding"&&!r.openable));
  v=pick(b,A);assert.equal(b.beginOpen(v.viewId,context()),null);
  v=ready(b,[record(),record(A,0,{name:"Conflicting"}),record(B,4)]);
  assert.equal(v.rows.find(r=>r.songId===A).state,"ambiguous-revision");
});
test("old verified revision is explicitly labeled and failed newer dependencies are visible",()=>{
  const b=createSongBrowser();
  ready(b,[record(),record(A,0,{revision:2,name:"New title",missing:true})]);
  const v=pick(b,A);
  assert.equal(v.rows[0].revision,1);
  assert.equal(v.rows[0].newerUnverified,true);
  assert.equal(v.rows[0].name,"Same Café");
  assert.equal(v.detail.revisions[0].revision,2);
  assert.equal(v.detail.revisions[0].state,"incomplete");
  assert.equal(v.detail.revisions[1].state,"verified");
  const plan=b.beginOpen(v.viewId,context());
  assert.equal(plan.target.revision,1);
});
test("scan refresh, filter and card changes retire stale rows and late scan results",()=>{
  const b=createSongBrowser();
  let v=ready(b),old=pick(b,A);
  const scanA=b.beginScan("card-A"),scanB=b.beginScan("card-B");
  assert.equal(b.completeScan(scanA,recs()),false);
  assert.equal(b.beginOpen(old.viewId,context()),null);
  assert.equal(b.completeScan(scanB,recs()),true); // wrong-card records rejected by SM2
  assert.equal(b.snapshot().rows.length,0);
  v=ready(b);
  assert.equal(b.select(v.viewId,v.rows[0].key),true);
  assert.equal(b.setFilter(b.snapshot().viewId,"not found"),true);
  assert.equal(b.snapshot().selectedKey,null);
  assert.equal(b.snapshot().rows.length,0);
  assert.equal(b.move(b.snapshot().viewId,1),false);
  assert.equal(b.setFilter(b.snapshot().viewId,""),true);
  assert.equal(b.move(b.snapshot().viewId,1),true);
  assert.equal(b.snapshot().detail.songId,A);
  assert.equal(b.move(b.snapshot().viewId,1),true);
  assert.equal(b.snapshot().detail.songId,B);
  b.beginScan(null);assert.equal(b.snapshot().rows.length,0);
});
test("SM6 manual gate survives only the current explicit Open attempt (A→B→A)",()=>{
  const b=createSongBrowser();ready(b);
  const open=id=>b.beginOpen(pick(b,id).viewId,context());
  const first=open(A),second=open(B),third=open(A);
  assert.notEqual(first.openId,third.openId);
  const where=record().manifest.binding;
  const owner=(plan,seq)=>({kind:"owner-confirmed",requestId:plan.requestId,linkEpoch:10,sequence:seq,
    context:context(seq,{binding:where}),binding:where,settled:true});
  assert.equal(b.observeOpen(first.openId,owner(first,101)),null);
  assert.equal(b.observeOpen(second.openId,owner(second,101)),null);
  assert.equal(b.observeOpen(third.openId,owner(third,101)).state,"await-readback");
  const proof={kind:"revision-verified",requestId:third.requestId,linkEpoch:10,sequence:102,
    confirmationSequence:101,context:context(102,{binding:where}),record:record()};
  assert.equal(b.observeOpen(third.openId,proof).state,"manual-ready");
  const result=b.takeHandoff(third.openId,context(102,{binding:where}));
  assert.equal(result.target.songId,A);
  assert.equal(result.authority,"owner-confirmed-not-device-verified");
  assert.equal(b.takeHandoff(third.openId,context(102,{binding:where})),null);
  const fourth=open(A);
  assert.equal(b.cancelOpen(first.openId),false);
  assert.equal(b.cancelOpen(fourth.openId),true);
  assert.equal(b.observeOpen(fourth.openId,owner(fourth,101)),null);
  assert.equal(b.takeHandoff(fourth.openId,context()),null);
});
test("detached rows and immutable internal index cannot be altered by UI data",()=>{
  const b=createSongBrowser(),records=recs();
  const view=ready(b,records);records[0].manifest.name="Changed";
  view.rows[0].songId=B;view.rows[0].openable=false;
  const selected=pick(b,A);selected.detail.revisions[0].files[0].state="corrupt";
  const plan=b.beginOpen(b.snapshot().viewId,context());
  assert.equal(plan.target.songId,A);assert.equal(plan.target.name,"Same Café");
  b.beginScan("card-A");
  assert.equal(b.observeOpen(plan.openId,{requestId:plan.requestId}),null);
});

test("unverified inventory, running transport and invalid scan cannot authorize Open",()=>{
  const b=createSongBrowser();
  const scan=b.beginScan("card-A");
  assert.equal(b.completeScan(scan,null),false);
  assert.equal(b.snapshot().status,"scan-failed");
  assert.equal(b.snapshot().rows.length,0);
  ready(b);
  for(const extra of [{transport:"running"},{queued:true},{edits:"unresolved"},{libraryId:"card-B"}]){
    const v=pick(b,A),plan=b.beginOpen(v.viewId,context(100,extra));
    assert.equal(plan.state,"blocked");
    assert.equal(b.beginOpen(v.viewId,context()),null); // old UI event cannot retry
    assert.equal(b.takeHandoff(plan.openId,context()),null);
  }
  const selected=pick(b,A);
  const plan=b.beginOpen(selected.viewId,context());
  const view=b.snapshot();
  assert.equal(b.setFilter(view.viewId,"Same"),true);
  assert.equal(b.observeOpen(plan.openId,{kind:"owner-confirmed"}),null);
  assert.equal(b.snapshot().selectedKey,null);
});
