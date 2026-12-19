import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import {mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync, truncateSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {test} from "node:test";
import {fileURLToPath} from "node:url";

const cli=fileURLToPath(new URL("../../tools/inspect_buddy_archive.mjs",import.meta.url));
const run=(...args)=>spawnSync(process.execPath,[cli,...args],{encoding:"utf8",timeout:3000});
const phrase=()=>({version:1,bars:2,notes:{0:{pitch:60,velocity:90,gate:12}},
  chords:{0:[{pitch:64,velocity:83,gate:19}]},automation:{12:{74:84}}});

test("archive CLI usage",()=>{
  const help=run("--help");
  assert.equal(help.status,0,help.stderr);
  assert.match(help.stdout,/copied-archive\.wav/);
  assert.equal(run().status,2);
  assert.equal(run("file.wav","extra.wav").status,2);
});

test("inspects bridge-generated WAV archives without writing files",async()=>{
  const {phraseWave}=await import("../../web/jacquard-live.js");
  const folder=mkdtempSync(join(tmpdir(),"buddy-archive-inspector-"));
  try{
    const path=join(folder,"JQ4-mock.wav");
    const slots=[null,{type:2,patch:[17,2,90]},{type:3,phrase:phrase(),clip:"AAABAA=="},
      {type:7,patch:[2,85],phrase:phrase()}];
    function inspect(wav){
      const before=Buffer.from(wav);
      writeFileSync(path,wav);
      const result=run(path);
      assert.deepEqual(readFileSync(path),before);
      assert.deepEqual(readdirSync(folder),["JQ4-mock.wav"]);
      return result;
    }
    const full=phraseWave({...phrase(),engineSlots:slots});
    let r=inspect(full);
    assert.equal(r.status,0,r.stderr);
    assert.match(r.stdout,new RegExp(`Archive: ${full.length} bytes`));
    assert.match(r.stdout,/Phrase version: 1/);
    assert.match(r.stdout,/Primary WTS: 2 bars, 2 notes, 1 automation point/);
    assert.match(r.stdout,/Track 2: WTS/);
    assert.match(r.stdout,/Track 4: Organ/);
    assert.match(r.stdout,/Track 3: Resample .*2 embedded PCM frames/);
    assert.match(r.stdout,/Track 1: No saved assignment/);
    assert.match(r.stdout,/Not checked:.*native Rhythm project.*referenced samples.*audio/);

    r=inspect(phraseWave({...phrase(),rackOnly:true,engineSlots:slots}));
    assert.equal(r.status,0,r.stderr);
    assert.match(r.stdout,/Primary WTS: not stored \(rack-only archive\)/);
    assert.match(r.stdout,/Track 4: Organ/);
    r=inspect(phraseWave(phrase()));
    assert.equal(r.status,0,r.stderr);
    assert.match(r.stdout,/Engine assignments: not stored/);

    const plain=full.slice();
    plain.set([74,85,78,75],46); // No Buddy chunk.
    for(const invalid of [full.subarray(0,-1),plain,phraseWave({...phrase(),version:99}),
        phraseWave({...phrase(),rackOnly:true}),
        phraseWave({...phrase(),engineSlots:[null,null,{type:99,phrase:phrase()}]})]){
      r=inspect(invalid);
      assert.equal(r.status,1,r.stderr);
      assert.equal(r.stdout,"");
      assert.match(r.stderr,/Cannot inspect Buddy archive/);
    }
    assert.equal(run(folder).status,1);
    assert.equal(run(join(folder,"missing.wav")).status,1);
    truncateSync(path,16*1024*1024+1);
    assert.match(run(path).stderr,/16 MiB/);
    assert.equal(readFileSync(path).length,16*1024*1024+1);
  }finally{rmSync(folder,{recursive:true,force:true});}
});

test("compare uses decoded contents and reports equal-count edits by track",async()=>{
  const {phraseWave}=await import("../../web/jacquard-live.js");
  const folder=mkdtempSync(join(tmpdir(),"buddy-archive-compare-"));
  try{
    const before=join(folder,"before.wav"),after=join(folder,"after.wav");
    const song={...phrase(),engineSlots:[null,{type:2,patch:[17,2,90]},
      {type:3,phrase:phrase(),clip:"AAABAA=="},{type:7,patch:[2,85],phrase:phrase()}]};
    const original=phraseWave(song);
    writeFileSync(before,original);

    const check=(version,status)=>{
      writeFileSync(after,version);
      const r=run("compare",before,after);
      assert.equal(r.status,status,r.stdout+r.stderr);
      assert.deepEqual(readFileSync(before),Buffer.from(original));
      assert.deepEqual(readFileSync(after),Buffer.from(version));
      assert.deepEqual(readdirSync(folder),["after.wav","before.wav"]);
      return r;
    };

    const reordered=phraseWave({engineSlots:song.engineSlots,automation:song.automation,
      chords:song.chords,notes:{0:{gate:12,velocity:90,pitch:60}},bars:2,version:1});
    reordered[44]=9; // The ordinary WAV's dummy PCM is outside the Buddy payload.
    assert.notDeepEqual(reordered,original);
    const same=check(reordered,0);
    assert.match(same.stdout,/Same decoded contents/);
    assert.match(same.stdout,/Not checked:.*audio playback/);

    const changed=structuredClone(song);
    changed.engineSlots[2].clip="AAACAA=="; // Same frames, one sample changed.
    changed.engineSlots[3].phrase.chords[0][0].gate=20; // Same notes, one gate changed.
    const different=check(phraseWave(changed),3);
    assert.match(different.stdout,/Different decoded contents/);
    assert.match(different.stdout,/Track 3: embedded PCM/);
    assert.match(different.stdout,/Track 4: phrase/);
    assert.doesNotMatch(different.stdout,/Track [12]:/);

    assert.match(check(phraseWave({...song,rackOnly:true}),3).stdout,/Archive mode/);
    assert.match(check(phraseWave(phrase()),3).stdout,/Engine assignments: stored only in the first archive/);
    assert.match(check(phraseWave({...song,futureField:1}),3).stdout,/Other decoded archive fields/);

    const failure=check(original.subarray(0,-1),1);
    assert.equal(failure.stdout,"");
    assert.match(failure.stderr,/Second archive/);
    const reversed=run("compare",after,before);
    assert.equal(reversed.status,1);
    assert.equal(reversed.stdout,"");
    assert.match(reversed.stderr,/First archive/);
    assert.equal(run("compare",before).status,2);
    assert.equal(run(before).status,0); // Original one-argument inspector remains available.
  }finally{rmSync(folder,{recursive:true,force:true});}
});
