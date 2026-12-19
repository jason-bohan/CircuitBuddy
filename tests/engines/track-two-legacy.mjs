import assert from "node:assert/strict";
import { validateSlots, engineSlots } from "../../web/engine-slots.js";
import { blankPhrase } from "../../web/jacquard-take.js";

const h = [240, 125, 67, 66];
const midi = [];
const drafts = new Map();
const snapshot = [];
const kit = { binding: () => ({ pack: 7, project: 5 }), showKit() {}, drumNote() {} };
const storage = { getItem: key => drafts.get(key), setItem: (key, val) => drafts.set(key, val) };
const connect = () => engineSlots({
    storage, kit, fm: { send: m => midi.push([...m]) },
    report() {}, onRack: rack => snapshot.push(rack),
});
const legacyPatch = [93, 1, 41];
const organPatch = [2, 88];
const lanes = [null, { type: 2, patch: legacyPatch, arp: 3 },
    null, null, null, null, null, { type: 7, patch: organPatch, phrase: blankPhrase() }];
assert.doesNotThrow(() => validateSlots(lanes));

let bridge = connect();
bridge.restore(lanes);
assert(midi.some(m => m.join() === [...h, 81, 1, ...legacyPatch, 247].join()));
assert.deepEqual(bridge.snapshot()[1], lanes[1]);
assert.deepEqual(bridge.snapshot()[7], lanes[7]);

bridge.receiveCR([175, 119, 9]);
midi.length = 0;
bridge.primarySplit(48, 91);
bridge.primarySplit(48, 0);
assert.deepEqual(midi.slice(-2), [[158, 48, 91], [142, 48, 0]]);
bridge.receiveFM([...h, 109, 127, 1, 247]);
midi.length = 0;
bridge.primarySplit(48, 91);
bridge.primarySplit(48, 0);
assert.deepEqual(midi.slice(-2), [[...h, 109, 1, 2, 48, 91, 247], [...h, 109, 1, 2, 48, 0, 247]]);
assert.deepEqual(snapshot.at(-1).slice(3, 6), [2, 1, 2]);
assert.deepEqual(snapshot.at(-1).slice(21, 24), [7, 1, 1]);
bridge.stop();

midi.length = 0;
bridge = connect();
bridge.project();
assert(midi.some(m => m.join() === [...h, 81, 1, ...legacyPatch, 247].join()));
assert.deepEqual(bridge.snapshot()[1], lanes[1]);
assert.deepEqual(bridge.snapshot()[7], lanes[7]);
console.log("Legacy Buddy Track 2 WTS patch, both split routes, ARP and independent Track 8 survive reconnect.");
