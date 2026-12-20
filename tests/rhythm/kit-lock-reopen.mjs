// Run the bridge's archive and kit player against a temporary simulated card.
import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import {mkdtemp, readdir, readFile, rm, writeFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {mock} from "node:test";
import {fileURLToPath} from "node:url";
import {newKit} from "../../web/drum-kit.js";
import {engineSlots} from "../../web/engine-slots.js";

if (typeof mock.module !== "function") {
  const run = spawnSync(process.execPath, ["--experimental-test-module-mocks", "--no-warnings",
    fileURLToPath(import.meta.url)], {stdio: "inherit"});
  process.exit(run.status ?? 1);
}

const pack = 0, project = 2, clocksPerLap = 8 * 96;

function newSession(liveJacquard) {
  const drafts = new Map();
  globalThis.localStorage = {
    getItem: key => drafts.get(key) ?? null,
    setItem: (key, value) => drafts.set(key, value),
    removeItem: key => drafts.delete(key),
  };
  const packets = [];
  // A Follow returns one stable binding for this session.
  const followedProject = {pack, project};
  const binding = () => followedProject;
  const kit = {binding, sendKitHit(packet) { packets.push([...packet]); return true; }};
  const fm = {send() {}};
  const rack = engineSlots({kit, fm, report() {}});
  rack.project();
  const recorder = liveJacquard({fm, binding, ports: () => ({}), report() {}, slots: rack});
  return {rack, recorder, packets};
}

function enterPhrase(rack) {
  rack.setKit(newKit(Array.from({length: 16}, (_, i) => i)));
  // A grid edit on the final step extends the phrase. Leave that grid row empty.
  rack.receiveCR([163, 127, 0]);
  assert.equal(rack.snapshot()[0].phrase.bars, 8);
  rack.selectKitSound(1);
  assert.equal(rack.editKitSound("start", 4), 4);
  assert.equal(rack.editKitSound("cutoff", -19), 108);
  for (const step of [0, 1, 16, 48, 80, 126, 127]) assert(rack.toggleKitStep(step, 0));
  for (const step of [4, 20, 36, 52, 68, 80, 84, 100, 116, 127]) assert(rack.toggleKitStep(step, 1));
  assert(rack.toggleKitStep(124, 15));

  for (const [step, sound, edits] of [
    [16, 0, [["start", 32, 32]]],
    [48, 0, [["cutoff", -82, 45]]],
    [80, 0, [["start", 56, 56], ["cutoff", -62, 65]]],
    [80, 1, [["start", -4, 0], ["cutoff", 19, 127]]],
    [127, 0, [["start", 72, 72], ["cutoff", -89, 38]]],
  ]) {
    assert(rack.holdKitHit(step, sound));
    for (const [control, delta, expected] of edits) {
      assert.equal(rack.editKitSound(control, delta), expected);
    }
    rack.releaseKitHit();
  }
}

function play({rack, packets}) {
  const hits = [];
  rack.receiveCR([250]);
  for (let tick = 0; tick < 2 * clocksPerLap; tick++) {
    rack.receiveCR([248]);
    for (const packet of packets.splice(0)) hits.push({tick, packet});
  }
  rack.receiveCR([252]);
  return hits;
}

function checkDispatch(hits) {
  // These are wire values, independent of the function that builds hit packets.
  const steps = [
    [0, 0], [1, 0], [4, 1, 4, 108], [16, 0, 32, 127], [20, 1, 4, 108], [36, 1, 4, 108],
    [48, 0, 0, 45], [52, 1, 4, 108], [68, 1, 4, 108], [80, 0, 56, 65], [80, 1],
    [84, 1, 4, 108], [100, 1, 4, 108], [116, 1, 4, 108], [124, 15], [126, 0],
    [127, 0, 72, 38], [127, 1, 4, 108],
  ];
  const expected = [0, clocksPerLap].flatMap(lap => steps.map(([step, sample, ...shape]) => ({
    tick: lap + step * 6, packet: [240, 125, 67, 66, 88, pack, sample, 96, ...shape, 247],
  })));
  assert.deepEqual(hits, expected);
}

const card = await mkdtemp(join(tmpdir(), "buddy-kit-locks-"));
try {
  // Only the file transport is simulated. Archive naming, RIFF encoding,
  // discovery, validation and rack restoration belong to liveJacquard.
  const files = await import("../../web/rhythm-sample.js");
  const directory = async () => (await readdir(card)).map((name, id) => ({name, id}));
  mock.module("../../web/rhythm-sample.js", {exports: {...files,
    rhythmDirectory: directory,
    async saveRhythmTake(access, target, stem, bytes) {
      assert.equal(target, pack);
      const name = stem + ".wav";
      await writeFile(join(card, name), bytes, {flag: "wx"});
      return (await directory()).find(row => row.name === name);
    },
    async fetchRhythmSample(access, target, id) {
      assert.equal(target, pack);
      return readFile(join(card, (await directory())[id].name));
    },
  }});
  const {liveJacquard} = await import("../../web/jacquard-live.js");
  const first = newSession(liveJacquard);
  enterPhrase(first.rack);
  const original = first.rack.snapshot();
  const before = play(first);
  checkDispatch(before);
  const row = await first.recorder.archive({});
  const bytes = await readFile(join(card, row.name));
  assert.equal(bytes.toString("ascii", 0, 4), "RIFF");
  assert.equal(bytes.toString("ascii", 46, 50), "cbSQ");
  first.recorder.stop();
  first.rack.stop();

  const fresh = newSession(liveJacquard);
  assert.equal(fresh.rack.snapshot()[0], null);
  assert.deepEqual(play(fresh), [], "empty browser state cannot replay the original take");
  assert.deepEqual(await fresh.recorder.restore({}), row);
  assert.deepEqual(fresh.rack.snapshot(), original);
  const after = play(fresh);
  checkDispatch(after);
  assert.deepEqual(after, before);
  fresh.recorder.stop();
  fresh.rack.stop();

  const {assertKitLockAudio} = await import("../helpers/kit-lock-audio.mjs");
  await assertKitLockAudio(before, after);
  console.log("Kit lock archive: 18 hits per eight-bar lap, two laps identical after cold reopen.");
} finally {
  await rm(card, {recursive: true, force: true});
}
