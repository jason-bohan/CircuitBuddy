import assert from "node:assert/strict";
import {test} from "node:test";
import {blankPhrase} from "../../web/jacquard-take.js";
import {materializeTrackTwoTake} from "../../web/track-two-take.js";
import {rehearseTrackTwoClock} from "../../web/track-two-clock.js";

const edge = (tick, key, pitch, velocity) => ({tick, key, pitch, velocity});

test("sealed Track 2 overdub keeps chord gates, existing notes, and Bass automation", () => {
    const baseline = blankPhrase();
    baseline.notes[8] = {pitch:42, velocity:83, gate:5};
    baseline.automation[48] = {16:77};
    const original = structuredClone(baseline);
    const edges = [
        edge(0, 0, 60, 96), edge(0, 3, 63, 75),
        edge(1, 4, 60, 85), // another key sounding the same pitch
        edge(3, 0, 60, 0), edge(4, 3, 63, 0), edge(8, 4, 60, 0),
        edge(90, 5, 65, 100), // let Stop close this one
    ];
    assert.equal(materializeTrackTwoTake(baseline, edges, 96, false), null);
    const phrase = materializeTrackTwoTake(baseline, edges, 96, true);
    assert.equal(phrase.bars, 1);
    assert.deepEqual(phrase.notes[0], {pitch:60, velocity:96, gate:8});
    assert.deepEqual(phrase.chords[0], [{pitch:63, velocity:75, gate:4}]);
    assert.deepEqual(phrase.notes[15], {pitch:65, velocity:100, gate:6});
    assert.deepEqual(phrase.notes[8], original.notes[8]);
    assert.deepEqual(phrase.automation, original.automation);
    assert.deepEqual(baseline, original, "the candidate does not edit the previous phrase");

    const generation = Symbol(), played = [];
    let tick = -1;
    const clock = rehearseTrackTwoClock({
        generation: () => generation,
        press(owner, pitch, velocity) {
            assert.equal(owner, generation);
            played.push([tick, pitch, velocity]);
            return {pitch};
        },
        release({pitch}) {played.push([tick, pitch, 0]);},
    }, generation, phrase);
    clock(250);
    for (tick = 0; tick < 96; tick++) clock(248);
    clock(252);
    assert.deepEqual(played, [
        [0,60,96], [0,63,75], [4,63,0], [8,60,0], [48,42,83], [53,42,0], [90,65,100], [96,65,0],
    ]);
});

test("empty, inconsistent and over-capacity captures never produce a partial phrase", () => {
    const baseline = blankPhrase(), original = structuredClone(baseline);
    const press = edge(4, 0, 60, 96);
    const bad = [
        [],
        [edge(4, 0, 60, 0)],
        [press, edge(5, 0, 61, 0)],
        [press, edge(5, 0, 60, 96)],
        [press, edge(3, 0, 60, 0)],
        [press, edge(13, 0, 60, 0)],
        [null],
        [edge(0, 0, 104, 96)],
        Array.from({length:5}, (_, i) => edge(0, i, 60+i, 95)),
    ];
    for (const edges of bad) assert.equal(materializeTrackTwoTake(baseline, edges, 12, true), null);
    assert.equal(materializeTrackTwoTake(baseline, [press], 97, true), null);
    assert.equal(materializeTrackTwoTake({...baseline, bars:9}, [press], 12, true), null);
    assert.deepEqual(baseline, original);
});

test("near the end of a fixed loop, quantization wraps without growing the phrase", () => {
    const phrase = materializeTrackTwoTake(blankPhrase(), [edge(95, 4, 67, 81)], 96, true);
    assert.equal(phrase.bars, 1);
    assert.deepEqual(phrase.notes, {0:{pitch:67, velocity:81, gate:1}});
});
