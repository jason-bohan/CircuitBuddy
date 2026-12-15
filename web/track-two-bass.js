// Optional native Track 2 session, firmware/track-two-bass.h. No default probe,
// assignment, persistence or fallback to legacy WTS. USB status has no nonce.
const header = [240, 125, 67, 66, 111];
const packet = (...bytes) => [...header, ...bytes, 247];
const supported = packet(0, 1, 1, 4);
const value = (x, lo, hi) => Number.isInteger(x) && x >= lo && x <= hi;

export function trackTwoBassRoute({ send, online, canClear = online, project, clock = () => performance.now() }) {
    let phase = "idle", deadline = 0, armed = null, epoch = Symbol();
    function retire() {
        epoch = Symbol(); // Even an unarmed reset invalidates a pending restore.
        if (!armed) return;
        armed = null;
        if (canClear()) {
            try { send(packet(3, 1, 4)); } catch { phase = "closed"; }
        }
    }
    function close() {
        if (phase === "closed") return;
        phase = "closed";
        retire();
    }
    function refresh() {
        if (!online()) close();
        else if (armed && armed !== project()) retire();
    }
    function sendRoute(message) {
        try { send(message); return true; }
        catch { close(); return false; }
    }
    return {
        probe() {
            refresh();
            if (phase !== "idle") return false;
            phase = "pending";
            deadline = clock() + 750;
            return sendRoute(packet(0));
        },
        receive(data) {
            refresh();
            if (phase !== "pending" || clock() > deadline ||
                data?.length !== supported.length || !supported.every((byte, i) => data[i] === byte)) return false;
            phase = "ready";
            return true;
        },
        arm(patch) {
            refresh();
            const next = project();
            if (phase !== "ready" || !next || !Array.isArray(patch) || patch.length !== 10 ||
                !Array.from(patch).every((byte, i) => value(byte, 0, i === 2 ? 1 : i === 3 ? 3 : 127))) return false;
            // Track the possible arm before sending, so a thrown send can still attempt clear.
            armed = next;
            return sendRoute(packet(1, 1, 4, ...patch));
        },
        note(pitch, velocity) {
            refresh();
            return phase === "ready" && !!armed && value(pitch, 29, 103) && value(velocity, 0, 127) &&
                sendRoute(packet(2, 1, 4, pitch, velocity));
        },
        generation() { refresh(); return epoch; },
        clear: retire,
        refresh,
        close,
    };
}
