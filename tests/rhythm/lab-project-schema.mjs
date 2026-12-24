import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {
  DEFAULT_TEMPO, DEFAULT_PATTERN_LENGTH, STEPS_PER_LANE, LANE_COUNT,
  isIntInRange, normalizeTempo, blankStep, blankSteps, blankTracks, migrateProject,
} from '../../web/lab-project-schema.js';

const colours = ["#ffa977","#80d3ff","#8ce5a6","#e1b2ff","#ff878c","#f1ce80","#a3b6ff","#82d9ce"];
const macroDefaults = [64,0,127,64,0,0,127,0];
const validStep = s => s && typeof s.on === "boolean" && isIntInRange(s.velocity,1,127) && isIntInRange(s.repeats,1,4);
const validSteps = (a,n) => Array.isArray(a) && a.length === n && a.every(validStep);
const schema = {validSteps, macroDefaults, laneColours: colours};

// The fresh-project tempo matches the page's #tempo input, so New / Clear and a reload agree.
const indexHtml = readFileSync(new URL('../../web/index.html', import.meta.url), 'utf8');
assert.match(indexHtml, new RegExp(`id="tempo"[^>]*value="${DEFAULT_TEMPO}"`));
const labJs = readFileSync(new URL('../../web/lab.js', import.meta.url), 'utf8');
assert.ok(!/\$\("tempo"\)\.value=120/.test(labJs), "New / Clear must reset to DEFAULT_TEMPO, not 120");
assert.ok(labJs.includes('$("tempo").value=DEFAULT_TEMPO'));

assert.equal(normalizeTempo("not a number"), DEFAULT_TEMPO);
assert.equal(normalizeTempo(""), DEFAULT_TEMPO);
assert.equal(normalizeTempo("99.6"), 100);
assert.equal(normalizeTempo(10), 40);
assert.equal(normalizeTempo(999), 240);

assert.deepEqual(blankStep(), {on:false, velocity:96, repeats:1});
const steps = blankSteps();
assert.equal(steps.length, LANE_COUNT * STEPS_PER_LANE);
steps[0].on = true;
assert.equal(steps[1].on, false, "blank steps are independent objects");
const tracks = blankTracks(macroDefaults, colours);
assert.equal(tracks.length, 8);
tracks[0].macro[0] = 1;
assert.equal(tracks[1].macro[0], 64, "each track gets its own macro array");
assert.deepEqual(tracks[7], {macro: macroDefaults, mute:false, color:"#82d9ce", sound:7});

// Reference: the inline upgrade web/lab.js used before the schema module.
function legacyMigrate(p) {
  const stride = 64, names = colours;
  if(p.version===1&&validSteps(p.steps,32)){const old=p.steps;p.steps=Array.from({length:128},(_,i)=>(i>>4)<4&&i%16<8?old[(i>>4)*8+i%16]:{on:false,velocity:96,repeats:1});p.tracks=names.map(()=>({macro:[...macroDefaults],mute:false}));p.version=2;}
  if(p.version===2&&validSteps(p.steps,128)){
    const old=p.steps;p.steps=Array.from({length:8*stride},(_,i)=>i%stride<16?old[Math.floor(i/stride)*16+i%stride]:{on:false,velocity:96,repeats:1});
    p.tracks=p.tracks.map((track,i)=>({...track,color:colours[i],sound:i}));p.patternLength=16;p.version=3;
  }
  return p;
}
const marked = (count, seed) => Array.from({length:count}, (_, i) => ({on: (i * seed) % 3 === 0, velocity: 1 + (i * seed) % 127, repeats: 1 + i % 4}));
const v1 = () => ({version:1, bpm:120, steps: marked(32, 7)});
const v2 = () => ({version:2, bpm:90, steps: marked(128, 5), tracks: colours.map((_, i) => ({macro:[i,1,2,3,4,5,6,7], mute: i % 2 === 0}))});
for (const make of [v1, v2]) {
  const upgraded = migrateProject(make(), schema);
  assert.deepEqual(upgraded, legacyMigrate(make()));
  assert.equal(upgraded.version, 3);
  assert.equal(upgraded.patternLength, DEFAULT_PATTERN_LENGTH);
  assert.equal(upgraded.steps.length, 8 * STEPS_PER_LANE);
}
// Version 1 lanes 1-4 keep their 8 steps in place; everything else is blank.
const fromV1 = migrateProject(v1(), schema), original = v1().steps;
assert.deepEqual(fromV1.steps[STEPS_PER_LANE * 2 + 5], original[2 * 8 + 5]);
assert.deepEqual(fromV1.steps[STEPS_PER_LANE * 5], blankStep());

// Bad or current projects pass through untouched for the caller's version 3 check.
const broken = {version:2, steps: marked(10, 3), tracks: []};
assert.deepEqual(migrateProject(structuredClone(broken), schema), broken);
const current = {version:3, patternLength:32, steps: blankSteps(), tracks};
assert.equal(migrateProject(current, schema), current);
assert.equal(current.patternLength, 32);

console.log("Simulator project schema: tempo default, blank project and v1/v2 upgrades match.");
