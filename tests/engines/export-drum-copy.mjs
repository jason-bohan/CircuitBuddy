import test from "node:test";
import assert from "node:assert/strict";
import {spawnSync, execFileSync} from "node:child_process";
import {mkdtemp, mkdir, readFile, writeFile, rm} from "node:fs/promises";
import {join} from "node:path";
import {tmpdir} from "node:os";
import {fileURLToPath} from "node:url";
import {decodePhraseWave, phraseWave} from "../../web/jacquard-live.js";
import {blankPhrase} from "../../web/jacquard-take.js";

const cwd = fileURLToPath(new URL("../..", import.meta.url));
const step = (track, index, pattern = 0) => 0x2e4 + (track - 1) * 0x5140 + pattern * 0xa28 + index * 8;
const empty = [0, 6, 0, 0, 7, 255, 0, 0];
const row = (velocity) => [72, 6, 1, velocity, 7, 255, 0, 0];
const other = {type: 3, clip: "AAABAA==",
  phrase: {...blankPhrase(), notes: {4: {pitch: 60, velocity: 70, gate: 6}}}};
const source = {...blankPhrase(), rackOnly: true, engineSlots: [null, {type: 2, patch: [61, 2, 90]}, null, other]};
const archiveName = "100_JQ7-saved.wav";
const py = (code, ...args) => execFileSync("python3", ["-B", "-c", code, ...args], {cwd});
async function fixture(t) {
  const root = await mkdtemp(join(tmpdir(), "cb-export-test-"));
  t.after(() => rm(root, {recursive: true, force: true}));
  const pack = join(root, "03_Test Pack"), pcm = join(pack, "PCM"), native = join(pack, "Sessions");
  const out = join(root, "Drum copy.zip");
  await mkdir(pcm, {recursive: true});
  await mkdir(native);
  const data = py("import sys; from tools.afterglow_pack import session; sys.stdout.buffer.write(session(120))");
  for (const track of [1, 3]) {
    data[0x28cec + track - 1] = 0;
    for (let i = 0; i < 32; i++) data.set(empty, step(track, i));
  }
  data.set(row(90), step(1, 0));
  data.set(row(74), step(3, 0));
  data.set(row(110), step(3, 20));
  const original = join(native, "06_Legacy.ncs"), archive = join(pcm, archiveName);
  for (let i = 0; i < 8; i++) {
    await writeFile(i === 6 ? original : join(native, `0${i}_Busy.ncs`), data);
  }
  py("import wave, sys; w=wave.open(sys.argv[1], 'wb'); w.setparams((1,2,48000,0,'NONE','not compressed')); w.writeframes(b'\\x01\\x00'*512); w.close()", join(pcm, "00_Kick.wav"));
  await writeFile(archive, phraseWave(source));
  await writeFile(join(pcm, "101_JQ9-stale.wav"), phraseWave(source));
  const drafts = join(root, "drafts.json");
  await writeFile(drafts, JSON.stringify(["CircuitBuddy.Slots.4.9", "CircuitBuddy.Jacquard.4.10"]));
  const run = (...override) => spawnSync(process.execPath, ["tools/export_drum_copy.mjs",
    "--pack-copy", pack, "--pack", "4", "--source-project", "7", "--archive", archiveName,
    "--track", "1", "--track", "3", "--draft-keys", drafts, "--output", out, ...override],
  {cwd, encoding: "utf8"});
  return {run, out, pack, pcm, original, archive, data, drafts};
}
const member = (zip, name) => name ?
  py("import sys, zipfile; sys.stdout.buffer.write(zipfile.ZipFile(sys.argv[1]).read(sys.argv[2]))", zip, name) :
  py("import sys, zipfile; print(chr(10).join(zipfile.ZipFile(sys.argv[1]).namelist()))", zip).toString().trim().split("\n").sort();

test("exports a fresh paired archive and native project, keeping Ring-track bytes", async t => {
  const f = await fixture(t);
  const result = f.run();
  assert.equal(result.status, 0, result.stderr);
  const report = JSON.parse(result.stdout), expected = Buffer.from(f.data);
  assert.deepEqual(report.destination, {project: 12, sample_slot: 1});
  const projectFile = "Sessions/11_Buddy Drum Copy.ncs", archiveFile = "PCM/01_JQ12-drum-copy.wav";
  assert.deepEqual(member(f.out), [archiveFile, projectFile, "manifest.json"].sort());
  assert.deepEqual(JSON.parse(member(f.out, "manifest.json")), report);
  for (const [track,i] of [[1,0],[3,0],[3,20]]) expected.set(empty, step(track, i));
  expected.fill(0, 16, 48);
  expected.write("Buddy Drum Copy", 16, "ascii");
  const converted = member(f.out, projectFile);
  assert.deepEqual(converted, expected);
  const saved = decodePhraseWave(member(f.out, archiveFile));
  assert.equal(saved.rackOnly, true);
  assert.deepEqual(saved.engineSlots.slice(1, 4), source.engineSlots.slice(1));
  assert.deepEqual(saved.engineSlots[0].phrase.notes, {
    0: {pitch: 48, velocity: 90, gate: 6}, 20: {pitch: 50, velocity: 110, gate: 6},
  });
  assert.deepEqual(saved.engineSlots[0].phrase.chords[0], [{pitch: 50, velocity: 74, gate: 6}]);
  assert.equal(saved.engineSlots[0].kit.output, "fm1");
  assert.equal(saved.engineSlots[0].kit.sounds[0], saved.engineSlots[0].kit.sounds[2]);
  assert.deepEqual(await readFile(f.original), f.data);
  assert.deepEqual(new Uint8Array(await readFile(f.archive)), phraseWave(source));
  const firstZip = await readFile(f.out);
  assert.notEqual(f.run().status, 0);
  assert.deepEqual(await readFile(f.out), firstZip, "existing export must not be replaced");
});

test("refuses wrong pack, busy Buddy lane, source draft, nontrivial timing and missing archive", async t => {
  const f = await fixture(t);
  const refuse = async (match, ...args) => {
    const result = f.run(...args);
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, match);
    await assert.rejects(readFile(f.out), {code: "ENOENT"});
  };
  await refuse(/numbered pack/, "--pack", "3");
  const chain = Buffer.from(f.data);
  chain[0x2c5] = 1;
  await writeFile(f.original, chain);
  await refuse(/chain/);
  const another = Buffer.from(f.data);
  another.set(row(90), step(1, 0, 1));
  await writeFile(f.original, another);
  await refuse(/Pattern 1 only/);
  await writeFile(f.original, f.data);
  await writeFile(f.drafts, '["CircuitBuddy.Slots.4.6"]');
  await refuse(/source project has a browser draft/);
  await writeFile(f.drafts, '[]');
  await writeFile(f.archive, phraseWave({...source, engineSlots: [{type: 1, phrase: blankPhrase()}]}));
  await refuse(/Buddy Track 1/);
  await writeFile(f.archive, phraseWave({...source, rackOnly: false}));
  await refuse(/rack-only/);
  await writeFile(f.archive, phraseWave(source));
  const old = join(f.pcm, "102_JQ7-older.wav");
  await writeFile(old, phraseWave(source));
  await refuse(/unambiguous saved source archive/);
  await rm(old);
  py("import wave, sys; w=wave.open(sys.argv[1], 'wb'); w.setparams((1,2,48000,0,'NONE','not compressed')); w.writeframes(bytes(40000)); w.close()", join(f.pcm, "00_Kick.wav"));
  await refuse(/exceed the installed FM-1 kit pool/);
  await rm(f.archive);
  await refuse(/source archive/);
});
