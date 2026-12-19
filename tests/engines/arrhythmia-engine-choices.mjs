import assert from "node:assert/strict";
import { rhythmEngineChoices } from "../../web/arrhythmia-engine-choices.js";

const labels = ["303", "Formant", "Rings", "FM"];
for (const [i, loaded] of ["303", "formant", "rings", "fm"].entries()) {
    const picker = rhythmEngineChoices({ loaded, assignedTrack: 4, selectedTrack: 2 });
    assert.deepEqual(picker.rows.map(row => row.label), labels);
    assert.deepEqual(picker.rows.map(row => row.available), labels.map((_, n) => i === n));
    assert.equal(picker.loaded, labels[i]);
    assert.equal(picker.assignedTrack, 4);
    assert.equal(picker.selectedTrack, 2);
    assert.match(picker.message, /Only one Arrhythmia engine can be active/);
    assert.match(picker.message, /Buddy Track 4/);
}
for (const loaded of [null, "other", "", "Organ", 303]) {
    const picker = rhythmEngineChoices({ loaded, assignedTrack: 9, selectedTrack: -1 });
    assert.equal(picker.loaded, null);
    assert.equal(picker.assignedTrack, null);
    assert.equal(picker.selectedTrack, null);
    assert.equal(picker.rows.some(row => row.available), false);
    assert.match(picker.message, /hasn’t been verified/);
}
const same = rhythmEngineChoices({ loaded: "303", assignedTrack: 8, selectedTrack: 8 });
assert.equal(same.assignedTrack, 8);
assert.equal(rhythmEngineChoices({ loaded: "303", assignedTrack: "4" }).assignedTrack, null);
console.log("Arrhythmia engine availability: one verified choice, independent logical track, unknown fails closed.");
