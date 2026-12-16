import {checkedPhrase} from "./engine-slots.js";
import {JacquardTake} from "./jacquard-take.js";

const inRange = (n, min, max) => Number.isSafeInteger(n) && n >= min && n <= max;
const record = value => !!value && typeof value === "object" && !Array.isArray(value);

// Offline, one fixed-loop overdub. "sealed" must come from the native capture
// finish result for the current project/session, not a packet count guessed here.
// The caller owns the clock; tick numbers are relative to the start of the pass
// (24 PPQN), never USB arrival milliseconds. No live MIDI, REC or Save hookup.
export function materializeTrackTwoTake(baseline, edges, endTick, sealed) {
    if (sealed !== true || !Array.isArray(edges) || !inRange(edges.length, 1, 4096) ||
        !inRange(baseline?.bars, 1, 8) || !inRange(endTick, 0, baseline.bars * 96) ||
        !record(baseline.notes) || !record(baseline.automation) ||
        (baseline.chords !== undefined && !record(baseline.chords))) return null;
    const take = new JacquardTake(undefined, undefined, () => "fixed");
    try {take.phrase = structuredClone(checkedPhrase(baseline, 4, 4));}
    catch {return null;}
    take.clock(250);
    take.clock(248); // tick zero
    take.arm();
    take.start();

    const keys = new Map(), pitches = new Map();
    const advance = tick => {while (take.tick < tick) take.clock(248);};
    for (const event of edges) {
        if (!event) return null;
        const {tick, key, pitch, velocity} = event;
        if (!inRange(tick, take.tick, endTick) || !inRange(key, 0, 26) ||
            !inRange(pitch, 29, 103) || !inRange(velocity, 0, 127) ||
            (velocity ? keys.has(key) : keys.get(key) !== pitch)) return null;
        advance(tick);
        const held = pitches.get(pitch) ?? 0;
        if (velocity) {
            keys.set(key, pitch);
            pitches.set(pitch, held + 1);
            if (!held) {
                take.key(pitch, velocity);
                // Jacquard normally clamps chord size. Reject a sealed batch
                // whole rather than silently discarding an unrepresentable note.
                if (!take.held.has(pitch)) return null;
            }
        } else {
            keys.delete(key);
            if (held === 1) {pitches.delete(pitch); take.key(pitch, 0);}
            else pitches.set(pitch, held - 1);
        }
    }
    advance(endTick);
    take.finish(); // close keys held when the pass ended
    return checkedPhrase(take.phrase, 4, 4);
}
