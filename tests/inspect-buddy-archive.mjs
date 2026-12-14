import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import {mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync, truncateSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {test} from "node:test";
import {fileURLToPath} from "node:url";

const cli=fileURLToPath(new URL("../tools/inspect_buddy_archive.mjs",import.meta.url));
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
  const {phraseWave}=await import("../web/jacquard-live.js");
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
