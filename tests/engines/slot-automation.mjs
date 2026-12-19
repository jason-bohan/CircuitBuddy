import assert from "node:assert/strict";
import {test} from "node:test";
import {engineSlots, validateSlots} from "../../web/engine-slots.js";

const h = [240, 125, 67, 66], slot = 3;
function connect() {
  const sent = [];
  const rack = engineSlots({
    fm: {send: m => sent.push([...m])}, kit: {binding: () => ({pack: 1, project: 2})},
    storage: {getItem() {}, setItem() {}}, report() {}, lengthMode: () => "fixed"
  });
  rack.project();
  rack.receiveCR([175,119,slot+8]);
  return {rack, sent};
}
const pulse = (rack, n) => { for (let i = 0; i < n; i++) rack.receiveCR([248]); };
const rec = rack => rack.receiveCR([175,109,1]);

for (const [name, kind, report, playback, controls, first, final] of [
  // Bass reports all ten fields (docs/BASS_ENGINE.md); its six 303 fields record no automation.
  ["Bass", 4, 73, 72, [16,17,null,null,null,null,null,null,null,null], [101,25,1,2,90,40,110,10,0,64], [80,55,0,3,70,60,100,20,64,80]],
  ["Chord", 5, 95, 96, [null,null,null,18], [3,2,1,50], [2,1,2,110]],
  ["FM", 6, 84, 92, [null,19,20,23], [3,30,50,75], [2,75,30,22]],
  ["Organ", 7, 97, 98, [null,22], [3,50], [2,100]]
]) {
  test(name + " records continuous moves on its own grid and recalls its base patch", () => {
    const {rack, sent} = connect();
    rack.receiveFM([...h,66,slot,kind,247]);
    const base = rack.snapshot()[slot].patch;
    rack.receiveCR([250]); pulse(rack,1); rec(rack); pulse(rack,6);
    rack.receiveFM([...h,report,slot,...first,247]);
    pulse(rack,96); // Return to the same sixteenth while still recording.
    rack.receiveFM([...h,report,slot,...final,247]);
    rec(rack); rack.receiveCR([252]);
    const saved = rack.snapshot(), {phrase, patch} = saved[slot];
    const changes = values => Object.fromEntries(controls.flatMap((cc,i) => cc === null ? [] : [[cc,values[i]]]));
    assert.equal(phrase.bars,1);
    assert.deepEqual(phrase.notes,{});
    assert.deepEqual(phrase.automation,{0:changes(base),6:changes(final)});
    assert.deepEqual(patch,final);
    assert(!sent.some(m => m[0] >= 128 && m[0] < 160), "knob-only pass must never trigger notes");
    validateSlots(saved);
    rack.stop();

    const fresh = connect();
    fresh.rack.restore(JSON.parse(JSON.stringify(saved)));
    assert.deepEqual(fresh.rack.snapshot()[slot],saved[slot]);
    fresh.sent.length = 0;
    fresh.rack.receiveCR([250]); pulse(fresh.rack,1);
    const output = () => fresh.sent.filter(m => m[0] === 240 && m[4] === playback && m[5] === slot).at(-1)?.slice(6,-1);
    const downbeat = final.map((v,i) => controls[i] === null ? v : base[i]);
    assert.deepEqual(output(),downbeat);
    assert.deepEqual(fresh.rack.snapshot()[slot].patch,final, "playback must not change the saved patch");
    // The FM-1's next full patch report echoes the automation values it heard.
    fresh.rack.receiveFM([...h,report,slot,...downbeat,247]);
    assert.deepEqual(fresh.rack.snapshot()[slot].patch,final, "an echo must not become a base edit");
    pulse(fresh.rack,6); assert.deepEqual(output(),final);
    fresh.rack.receiveCR([252]);
    fresh.rack.stop();
  });
}

test("engine-specific controls survive reassignment without being sent to another engine", () => {
  const {rack, sent} = connect();
  rack.receiveFM([...h,66,slot,4,247]);
  rack.receiveCR([250]); pulse(rack,1); rec(rack);
  rack.receiveFM([...h,73,slot,100,88,0,0,247]);
  rec(rack); rack.receiveCR([252]);
  const source = rack.snapshot()[slot].phrase;
  rack.receiveCR([175,108,slot*4+1]); // Open the engine chooser on the occupied track.
  rack.receiveFM([...h,66,slot,6,247]);
  const swapped = rack.snapshot();
  validateSlots(swapped);
  assert.deepEqual(swapped[slot].phrase.automation,{});
  assert.deepEqual(swapped[slot].phrase.automationByEngine,{4:source.automation});
  sent.length = 0;
  rack.receiveCR([250]); pulse(rack,96); rack.receiveCR([252]);
  assert(!sent.some(m => m[4] === 92 || (m[0] >= 128 && m[0] < 160)));
  rack.stop();
  const fresh = connect();
  fresh.rack.restore(swapped);
  fresh.rack.receiveCR([175,119,slot+8]);
  fresh.rack.receiveCR([175,108,slot*4+1]);
  fresh.rack.receiveFM([...h,66,slot,4,247]);
  assert.deepEqual(fresh.rack.snapshot()[slot].phrase,source);
  fresh.rack.stop();
  const bad = structuredClone(swapped);
  bad[slot].phrase.automation={0:{16:50}};
  assert.throws(() => validateSlots(bad), /automation/);
});
