import { checkedPhrase, validBassPatch } from "./engine-slots.js";
import { decodePhraseWave } from "./jacquard-live.js";

// Candidate container for software rehearsals, not a shipped file format.
// Deliberately not RIFF/JQ. Never hand this to the old restore search, which
// treats an unknown archive as damaged and may fall through to an older take.
const magic = [67, 66, 84, 50, 1]; // CBT2 revision 1
const header = 19, maxSize = 1024 * 1024;
const integers = (x, a, b) => Number.isInteger(x) && x >= a && x <= b;
const record = x => !!x && typeof x === "object" && !Array.isArray(x);
function checkScope(scope) {
    if (!record(scope) || !integers(scope.pack, 0, 31) || !integers(scope.project, 0, 63)) {
        throw Error("Invalid Track 2 project scope.");
    }
}
function checkAssignment(assignment) {
    if (!record(assignment) || assignment.kind !== "bass") throw Error("Expected a Track 2 Bass assignment.");
    if (!Array.isArray(assignment.patch) || assignment.patch.length !== 10 ||
        !validBassPatch(Array.from(assignment.patch))) throw Error("Invalid Track 2 Bass patch.");
    if (!record(assignment.phrase?.notes) || !record(assignment.phrase?.automation) ||
        (assignment.phrase.chords !== undefined && !record(assignment.phrase.chords))) {
        throw Error("Invalid Track 2 Bass phrase.");
    }
    checkedPhrase(assignment.phrase, 4, 4);
}

function crc32(bytes) {
    let state = -1;
    for (const byte of bytes) {
        state ^= byte;
        for (let i = 0; i < 8; ++i) state = (state >>> 1) ^ (0xedb88320 & -(state & 1));
    }
    return (state ^ -1) >>> 0;
}

export function encodeTrackTwoAssignment({scope, legacy, assignment}) {
    checkScope(scope);
    checkAssignment(assignment);
    if (!(legacy instanceof Uint8Array) || legacy.length > maxSize - header) {
        throw Error("Invalid legacy WTS phrase archive.");
    }
    decodePhraseWave(legacy);
    const data = new TextEncoder().encode(JSON.stringify(assignment));
    const total = header + data.length + legacy.length;
    if (total > maxSize) throw Error("Track 2 assignment exceeds the rehearsal size limit.");
    const bytes = new Uint8Array(total), view = new DataView(bytes.buffer);
    bytes.set(magic); bytes[5] = scope.pack; bytes[6] = scope.project;
    view.setUint32(7, data.length, true); view.setUint32(11, legacy.length, true);
    bytes.set(data, header); bytes.set(legacy, header + data.length);
    view.setUint32(15, crc32(bytes), true);
    return bytes;
}

export function decodeTrackTwoAssignment(bytes, expectedScope) {
    checkScope(expectedScope);
    if (!(bytes instanceof Uint8Array) || bytes.length < header || bytes.length > maxSize ||
        !magic.every((byte, i) => bytes[i] === byte)) throw Error("Invalid Track 2 assignment header.");
    const scope = {pack: bytes[5], project: bytes[6]};
    checkScope(scope);
    if (scope.pack !== expectedScope.pack || scope.project !== expectedScope.project) {
        throw Error("Track 2 assignment belongs to another project.");
    }
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const len = view.getUint32(7, true), old = view.getUint32(11, true);
    if (header + len + old !== bytes.length) throw Error("Incomplete Track 2 assignment.");
    const checked = Uint8Array.from(bytes);
    checked.fill(0, 15, header);
    if (crc32(checked) !== view.getUint32(15, true)) throw Error("Invalid Track 2 assignment checksum.");
    const end = header + len;
    const assignment = JSON.parse(new TextDecoder("utf-8", {fatal:true}).decode(bytes.subarray(header,end)));
    const legacy = checked.slice(end);
    checkAssignment(assignment);
    decodePhraseWave(legacy);
    return {scope, legacy, assignment};
}
