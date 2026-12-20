// Parameter locks step 4: an eight-bar kit phrase with Start and cutoff locks in
// every bar, stacked hits and bar-boundary hits, rendered through the real bridge
// lane and the compiled kit mixer, saved to a simulated Rhythm card, reopened in
// a fresh session and rendered again. The same slots round-trip through the desktop
// store (tools/project_store.py). A corrupt lock is refused whole by both.
import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import {mkdtemp, readdir, readFile, rm, writeFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {mock} from "node:test";
import {fileURLToPath} from "node:url";
import {newKit, hitPacket} from "../../web/drum-kit.js";
import {engineSlots, validateSlots} from "../../web/engine-slots.js";
import {SimulatedRhythm, names, demoSample} from "../../web/drum-simulator.js";

if (typeof mock.module !== "function") {
  const run = spawnSync(process.execPath, ["--experimental-test-module-mocks", "--no-warnings",
    fileURLToPath(import.meta.url)], {stdio: "inherit"});
  process.exit(run.status ?? 1);
}

const pack = 0, project = 2, bars = 8, laps = 2;
const clocksPerStep = 6, clocksPerLap = bars * 16 * clocksPerStep, framesPerClock = 200;
const module = await WebAssembly.compile(await readFile(new URL("../../web/drum-engine.wasm", import.meta.url)));
const samples = names.map((_, id) => demoSample(id, 8000));

// ---- The phrase, declared once. Sound n plays sample n.
const base = {start: {1: 4, 3: 20}, cutoff: {1: 108, 2: 80}};
const hits = [];
for (let bar = 0; bar < bars; bar++) {
  const at = bar * 16;
  hits.push([at, 0], [at + 4, 1], [at + 8, 2], [at + 15, 2]); // kick on every downbeat, hat on every bar's last step
  if (bar % 2) hits.push([at + 12, 3]);
}
hits.push([64, 1], [64, 2], [64, 3], [96, 1], [127, 0], [127, 1], [124, 15]); // stacks: four on bar 5's downbeat, kick+snare on 7, three on the final step
const locks = [ // [step, sound, {start, cutoff}]: at least one per bar, most on a bar edge
  [0, 0, {start: 10}],
  [15, 2, {cutoff: 30}],
  [16, 0, {start: 32, cutoff: 60}],
  [31, 2, {start: 100}],
  [32, 0, {cutoff: 45}],
  [36, 1, {start: 0, cutoff: 127}],     // snare locked back to the plain sample over its shaped base
  [47, 2, {start: 64, cutoff: 20}],
  [48, 0, {start: 90}],
  [64, 0, {start: 56, cutoff: 65}],     // four-hit stack: three locked differently, sound 3 inherits
  [64, 1, {cutoff: 40}],
  [64, 2, {start: 12}],
  [79, 2, {cutoff: 127}],
  [80, 0, {start: 5}],
  [96, 0, {cutoff: 33}],
  [96, 1, {start: 70, cutoff: 70}],
  [111, 2, {start: 127, cutoff: 0}],    // both range ends
  [112, 0, {start: 40}],
  [116, 1, {cutoff: 90}],
  [127, 0, {start: 72, cutoff: 38}],    // last step: wraps into the next lap's locked kick
  [127, 2, {start: 30}],
];
const lockAt = new Map(locks.map(([step, sound, values]) => [step + ":" + sound, values]));
for (const [step] of locks) assert(hits.some(([s, n]) => s === step), "a lock needs its hit");
assert.equal(new Set(locks.map(([step]) => step >> 4)).size, bars, "locks in all eight bars");

// Wire packets the lane must send, built from the declaration (lock, else base, else plain).
function expectedTrace(withLocks = true) {
  const steps = hits.map(([step, sound]) => {
    const lock = withLocks ? lockAt.get(step + ":" + sound) ?? {} : {};
    return {step, packet: hitPacket(pack, sound, 96, lock.start ?? base.start[sound] ?? 0, lock.cutoff ?? base.cutoff[sound] ?? 127)};
  });
  return sortTrace(Array.from({length: laps}, (_, lap) => steps.map(({step, packet}) =>
    ({tick: lap * clocksPerLap + step * clocksPerStep, packet}))).flat());
}
const sortTrace = trace => trace.slice().sort((a, b) => a.tick - b.tick || a.packet[6] - b.packet[6]);

// ---- A bridge session whose kit output feeds the compiled mixer.
function newSession(liveJacquard) {
  const drafts = new Map();
  globalThis.localStorage = {
    getItem: key => drafts.get(key) ?? null,
    setItem: (key, value) => drafts.set(key, value),
    removeItem: key => drafts.delete(key),
  };
  const rhythm = new SimulatedRhythm(module, samples), packets = [];
  // A Follow returns one stable binding for this session.
  const followedProject = {pack, project};
  const binding = () => followedProject;
  const kit = {binding, sendKitHit(packet) {
    packets.push([...packet]); assert(rhythm.receive(packet), "the compiled mixer accepts " + packet); return true;
  }};
  const fm = {send() {}};
  const rack = engineSlots({kit, fm, report() {}});
  rack.project();
  const recorder = liveJacquard({fm, binding, ports: () => ({}), report() {}, slots: rack});
  return {rack, recorder, packets, rhythm};
}

function enterPhrase(rack) {
  rack.setKit(newKit(Array.from({length: 16}, (_, i) => i)));
  rack.receiveCR([163, 127, 0]); // an edit on the final grid step extends the phrase to eight bars
  assert.equal(rack.snapshot()[0].phrase.bars, bars);
  for (const id of ["start", "cutoff"]) for (const [sound, value] of Object.entries(base[id])) {
    rack.selectKitSound(+sound);
    assert.equal(rack.editKitSound(id, value - (id === "start" ? 0 : 127)), value, "base " + id);
  }
  for (const [step, sound] of hits) assert(rack.toggleKitStep(step, sound));
  for (const [step, sound, values] of locks) {
    assert(rack.holdKitHit(step, sound));
    for (const [id, value] of Object.entries(values)) {
      const inherited = base[id][sound] ?? (id === "start" ? 0 : 127);
      assert.equal(rack.editKitSound(id, value - inherited), value, `lock ${id} on step ${step + 1}, sound ${sound + 1}`);
    }
    rack.releaseKitHit();
  }
}

// Two continuous laps from Start, the mixer rendered between clocks.
function play({rack, packets, rhythm}) {
  packets.length = 0; rhythm.core.kit_clear();
  const audio = new Float32Array(laps * clocksPerLap * framesPerClock), trace = [];
  rack.receiveCR([250]);
  for (let tick = 0; tick < laps * clocksPerLap; tick++) {
    rack.receiveCR([248]);
    for (const packet of packets.splice(0)) trace.push({tick, packet});
    rhythm.render(audio.subarray(tick * framesPerClock, (tick + 1) * framesPerClock));
  }
  rack.receiveCR([252]); rhythm.core.kit_clear();
  return {trace, audio};
}

// An independent offline render of a trace, for the lock-off control.
function render(trace) {
  const rhythm = new SimulatedRhythm(module, samples), pcm = new Float32Array(laps * clocksPerLap * framesPerClock);
  let frame = 0;
  for (const {tick, packet} of trace) {
    const onset = tick * framesPerClock;
    rhythm.render(pcm.subarray(frame, onset)); assert(rhythm.receive(packet)); frame = onset;
  }
  rhythm.render(pcm.subarray(frame));
  return pcm;
}
const stepWindow = (pcm, step) => pcm.subarray(step * clocksPerStep * framesPerClock, (step + 1) * clocksPerStep * framesPerClock);
const sameSamples = (a, b) => a.length === b.length && a.every((v, i) => Object.is(v, b[i]));

// ---- The desktop store: same slots, save and load in tools/project_store.py.
function python() {
  for (const cmd of [process.env.PYTHON, "python3", "python"].filter(Boolean)) {
    if (spawnSync(cmd, ["-c", "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)"]).status === 0) return cmd;
  }
  throw Error("Python 3 is needed for the desktop store half of this test");
}
function desktopStore(engines, corrupt) {
  const run = spawnSync(python(), ["-B", fileURLToPath(new URL("../helpers/multilock_store.py", import.meta.url))],
    {input: JSON.stringify({rhythm: {pack, project}, engines, corrupt}), encoding: "utf8"});
  assert.equal(run.status, 0, run.stderr);
  return JSON.parse(run.stdout);
}

// Corruptions of a single lock value; each must refuse the whole project.
const corruptions = [
  ["kick Start lock 128 on bar 5's stack", s => { s[0].phrase.notes[64].start = 128; }, /start lock/],
  ["stacked snare cutoff lock -1", s => { s[0].phrase.chords[64][0].cutoff = -1; }, /cutoff lock/],
  ["final-step cutoff lock as text", s => { s[0].phrase.notes[127].cutoff = "38"; }, /cutoff lock/],
  ["fractional Start lock on a bar's last hat", s => { s[0].phrase.notes[111].start = 12.5; }, /start lock/],
];

const card = await mkdtemp(join(tmpdir(), "buddy-multilock-"));
try {
  const files = await import("../../web/rhythm-sample.js");
  const directory = async () => (await readdir(card)).sort().map((name, id) => ({name, id}));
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
  const {liveJacquard, phraseWave, decodePhraseWave} = await import("../../web/jacquard-live.js");

  // 1-2. Build and render.
  const first = newSession(liveJacquard);
  enterPhrase(first.rack);
  const original = structuredClone(first.rack.snapshot());
  const before = play(first);
  assert.deepEqual(sortTrace(before.trace), expectedTrace(), "every hit carries its lock or its sound's base");
  assert.equal(before.trace.length, laps * hits.length);
  // The locks are audible: with them removed, every locked step's PCM changes.
  const unlocked = render(expectedTrace(false));
  for (const [step, sound] of locks) {
    for (const lap of [0, 1]) assert(!sameSamples(stepWindow(before.audio, lap * 128 + step), stepWindow(unlocked, lap * 128 + step)),
      `lock on step ${step + 1}, sound ${sound + 1} changes lap ${lap + 1}`);
  }
  // Unlocked bars-worth of material is untouched by the locks elsewhere: step 8 (hat) in lap 1 has no lock and no tail from one.
  assert(sameSamples(stepWindow(before.audio, 8), stepWindow(unlocked, 8)));

  // 3. Save through the bridge's SD archive path.
  const row = await first.recorder.archive({});
  const bytes = await readFile(join(card, row.name));
  assert.equal(bytes.toString("ascii", 46, 50), "cbSQ");
  first.recorder.stop(); first.rack.stop();

  // 4-5. Reconnect with empty browser storage, restore, re-render: sample-identical.
  const fresh = newSession(liveJacquard);
  assert.equal(fresh.rack.snapshot()[0], null);
  assert.deepEqual(await fresh.recorder.restore({}), row);
  assert.deepEqual(fresh.rack.snapshot(), original);
  const after = play(fresh);
  assert.deepEqual(after.trace, before.trace);
  assert(sameSamples(after.audio, before.audio), "16 bars of PCM, including the wrap, match sample for sample after reopening");
  fresh.recorder.stop(); fresh.rack.stop();

  // 6. The desktop store keeps the same lock data.
  const corrupt = corruptions.map(([label, change]) => { const s = structuredClone(original); change(s); return [label, s]; });
  const desktop = desktopStore(original, corrupt);
  assert.deepEqual(desktop.loaded, original, "project_store save/load keeps every lock and base value");
  const lockData = slots => {
    const {phrase, kit} = slots[0];
    return {start: kit.start, cutoff: kit.cutoff, hits: [...Object.entries(phrase.notes).map(([s, n]) => [+s, n]),
      ...Object.entries(phrase.chords ?? {}).flatMap(([s, extra]) => extra.map(n => [+s, n]))]
      .map(([s, n]) => [s, n.pitch - 48, n.start, n.cutoff]).filter(([, , a, b]) => a !== undefined || b !== undefined)
      .sort((a, b) => a[0] - b[0] || a[1] - b[1])};
  };
  assert.deepEqual(lockData(desktop.loaded), lockData(original));
  assert.deepEqual(lockData(original).hits, locks.map(([s, n, v]) => [s, n, v.start, v.cutoff]).sort((a, b) => a[0] - b[0] || a[1] - b[1]));

  // 7. A corrupt lock value is refused whole by the desktop store (save and load) ...
  for (const [[label, , pattern], [name, saveError, loadError]] of corruptions.map((c, i) => [c, desktop.refused[i]])) {
    assert.equal(name, label);
    assert.match(saveError ?? "", pattern, "desktop save refuses " + label);
    assert.match(loadError ?? "", pattern, "desktop load refuses " + label);
  }
  // ... and by the bridge: the slot validator, the archive decoder, and a restore from the card.
  const witness = newSession(liveJacquard);
  witness.rack.restore(structuredClone(original));
  for (const [label, slots] of corrupt) {
    assert.throws(() => validateSlots(structuredClone(slots)), /lock/, label);
    assert.throws(() => witness.rack.restore(structuredClone(slots)), /lock/, label);
    assert.deepEqual(witness.rack.snapshot(), original, "a refused restore leaves the rack untouched: " + label);
    assert.throws(() => decodePhraseWave(phraseWave({...decodePhraseWave(bytes), engineSlots: slots})), /lock/, label);
  }
  witness.recorder.stop(); witness.rack.stop();
  for (const [index, [label, slots]] of corrupt.entries()) {
    // A newer archive with the bad lock: the bridge skips all of it and reopens the last complete one.
    const name = `JQ${project + 1}-zz${index}.wav`;
    await writeFile(join(card, name), phraseWave({...decodePhraseWave(bytes), engineSlots: slots}));
    const session = newSession(liveJacquard);
    const restored = await session.recorder.restore({});
    assert.equal(restored.name, row.name, label);
    assert.equal(restored.recoveredFrom, name, label);
    assert.deepEqual(session.rack.snapshot(), original, label);
    assert(sameSamples(play(session).audio, before.audio), "the recovered archive renders identically: " + label);
    session.recorder.stop(); session.rack.stop();
    await rm(join(card, name));
  }
  // Only the corrupt archive on the card: restore fails and nothing of it is loaded.
  await rm(join(card, row.name));
  await writeFile(join(card, `JQ${project + 1}-zz.wav`), phraseWave({...decodePhraseWave(bytes), engineSlots: corrupt[0][1]}));
  const empty = newSession(liveJacquard);
  await assert.rejects(empty.recorder.restore({}), /No complete phrase archive.*start lock/);
  assert.equal(empty.rack.snapshot()[0], null);
  empty.recorder.stop(); empty.rack.stop();

  console.log(`Multi-lock reopen: ${locks.length} locks over eight bars, ${hits.length} hits per lap, two laps sample-identical after the SD archive; desktop store keeps the locks; ${corruptions.length} corrupt locks refused whole by bridge and desktop.`);
} finally {
  await rm(card, {recursive: true, force: true});
}
