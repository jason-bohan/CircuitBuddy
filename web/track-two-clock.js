import { checkedPhrase } from "./engine-slots.js";
import { JacquardTake } from "./jacquard-take.js";

// Offline bridge rehearsal. The caller supplies the generation captured after
// arming Track 2 Bass. Clock edges aren't queued on the shared MIDI output.
// Don't connect this to live transport without handling rack resets separately.
export function rehearseTrackTwoClock(route, generation, phrase) {
    const notesOnly = structuredClone(checkedPhrase(phrase,4,4));
    notesOnly.automation = {}; // Keep all controls stored, but replay none here.
    const gates = new Map();
    const take = new JacquardTake(undefined, ([status,pitch,velocity]) => {
        if (status === 142) {
            const owner = gates.get(pitch);
            if (owner) route.release(owner);
            gates.delete(pitch);
        } else if (status === 158) {
            const owner = route.press(generation,pitch,velocity);
            if (owner) gates.set(pitch,owner);
        }
        // In particular, per-hit WTS Scan is not a Bass control.
    });
    take.phrase = notesOnly;
    take.owned = true;
    let retired = false;
    return code => {
        if (retired) return;
        if (route.generation() !== generation) {
            retired = true;
            take.clock(252);
        } else {
            take.clock(code);
        }
    };
}
