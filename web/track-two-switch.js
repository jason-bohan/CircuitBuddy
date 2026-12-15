import { decodeTrackTwoAssignment } from "./track-two-assignment.js";

// Software rehearsal only. No browser picker, card access, or legacy restore.
// project() must return a stable, fresh token per binding, not just numbers
// or an object reused when reopening A. Call reset() on a connection change.
export function rehearseTrackTwoSwitch({project, bass, wtsNote}) {
    let binding = project(), epoch = Symbol(), saved = null, kind = "wts";
    let bassEpoch = bass.generation(), bassArmed = false;
    const held = new Map(), pitches = new Map();

    function retire() {
        const sounding = [...pitches.keys()];
        const previous = kind;
        epoch = Symbol();
        kind = "wts";
        bassArmed = false;
        held.clear();
        pitches.clear();
        if (previous === "bass") {
            bass.clear();
            bassEpoch = bass.generation();
        } else for (const pitch of sounding) wtsNote(pitch,0);
    }
    function reset() {
        binding = project();
        saved = null;
        retire();
    }
    function generation() {
        if (binding !== project()) reset();
        const next = bass.generation();
        if (bassEpoch !== next) {
            bassEpoch = next;
            epoch = Symbol(); // Reject pending loads, clocks and gestures from before reset.
            if (kind === "bass") {
                bassArmed = false;
                held.clear();
                pitches.clear();
                // Keep Bass selected and WTS parked, but sound neither until
                // explicit re-arm or recovery of WTS.
            }
        }
        return epoch;
    }
    function play(pitch, velocity) {
        if (kind === "bass") return bassArmed && bass.note(pitch,velocity);
        wtsNote(pitch,velocity);
        return true;
    }
    function press(tag, pitch, velocity) {
        if (tag !== generation() || !binding || !Number.isInteger(pitch) ||
            pitch < 29 || pitch > 103 || !Number.isInteger(velocity) ||
            velocity < 1 || velocity > 127) return null;
        const count = pitches.get(pitch) ?? 0;
        if (!count && !play(pitch,velocity)) return null;
        const hold = Symbol();
        held.set(hold,pitch);
        pitches.set(pitch,count+1);
        return hold;
    }
    function release(hold) {
        generation();
        if (!held.has(hold)) return false;
        const pitch = held.get(hold);
        held.delete(hold);
        const count = pitches.get(pitch);
        if (count > 1) {
            pitches.set(pitch,count-1);
            return true;
        }
        pitches.delete(pitch);
        return play(pitch,0);
    }

    async function restoreBass(read, withWriteLock) {
        const tag = generation();
        if (!binding || bassArmed) return false;
        const {pack,project:slot} = binding;
        const bytes = await read();
        return withWriteLock(() => {
            if (tag !== generation() || bassArmed) return false;
            const decoded = decodeTrackTwoAssignment(bytes,{pack,project:slot});
            if (!bass.arm(decoded.assignment.patch)) return false;
            if (kind === "wts") retire();
            else epoch = Symbol();
            bassArmed = true;
            // Automation is parked in the candidate. Do not run legacy WTS
            // parameters through the Bass route or rewrite the old take.
            saved = decoded;
            kind = "bass";
            return true;
        });
    }
    function recoverWts() {
        generation();
        if (kind === "bass") retire();
        return saved?.legacy.slice() ?? null;
    }
    return {generation,press,release,restoreBass,recoverWts,reset};
}
