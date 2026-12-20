import assert from "node:assert/strict";
import { encodeEngineStatusRequest, decodeRhythmEngineStatus, decodeRhythmTrack8Owner, isRhythmTrack8SamplePack } from "../../web/rhythm-engine-status.js";

assert.deepEqual([...encodeEngineStatusRequest()], [240, 0, 32, 41, 0, 96, 16, 11, 247]);
const shipped = [[3, 0x1441440d, "303"], [1, 0xc1aec46d, "fm"],
    [6, 0xe5973c87, "formant"], [5, 0x763198ef, "rings"]];
function fixture(kind = 3, crc = 0x1441440d) {
    const f = new Uint8Array(253);
    f.set([240, 0, 32, 41, 0, 96, 16, 11, 69, 5, 25]);
    const u32 = (at, value) => {
        for (let i = 4; i >= 0; i--) {
            f[at + i] = value % 128;
            value = Math.floor(value / 128);
        }
    };
    u32(11, 0x31504f45); // Resident status magic.
    u32(21, 1 + kind * 256);
    u32(26, crc);
    u32(36, 0xc1aec46d); // Deliberately different candidate, not necessarily what's running.
    u32(76, 0x00424f4e); // Unused marker is not an engine ID.
    u32(237, 1);          // ABI3 health armed.
    f[151] = kind;
    f[154] = 3;          // Queue open.
    f[252] = 247;
    return f;
}
for (const [kind, crc, engine] of shipped) {
    assert.deepEqual(decodeRhythmEngineStatus(fixture(kind, crc)), { state: "loaded", engine });
}
const conflictingKind = fixture(6, 0x1441440d);
assert.deepEqual(decodeRhythmEngineStatus(conflictingKind), { state: "unknown" });
assert.deepEqual(decodeRhythmEngineStatus(fixture(3, 1)), { state: "unknown" });
for (const [offset, value] of [[151, 0], [152, 1], [153, 5], [154, 5], [155, 1], [156, 1],
    [20, 1], [22, 4], [10, 17], [240, 2]]) {
    const frame = fixture();
    frame[offset] = value;
    assert.deepEqual(decodeRhythmEngineStatus(frame), { state: "unknown" }, "unavailable at " + offset);
}
for (const [offset, value] of [[252, 0], [9, 4], [8, 0], [106, 16], [81, 128]]) {
    const frame = fixture();
    frame[offset] = value;
    assert.equal(decodeRhythmEngineStatus(frame), null, "malformed frame at " + offset);
}
assert.equal(decodeRhythmEngineStatus(fixture().slice(0, 248)), null);
assert.equal(decodeRhythmEngineStatus(null), null);
const stock = fixture(0, 0);
stock[25] = 0; stock[154] = 0; // Pair, published kind, and queue are all stock.
assert.deepEqual(decodeRhythmEngineStatus(stock), { state: "samples" });
console.log("Read-only Rhythm engine status: all four pinned resident fingerprints, samples, malformed, busy and faults.");

const setWord=(f,at,value)=>{
    for(let i=4;i>=0;i--){f[at+i]=value%128;value=Math.floor(value/128);}
};
function currentOwner(kind,crc){
    const frame=fixture(kind,crc);
    setWord(frame,31,7+kind*256);
    setWord(frame,36,crc);
    return frame;
}
for(const [kind,crc,name] of [[3,0x1441440d,"303"],[1,0xc1aec46d,"FM"],[6,0xe5973c87,"Formant"],[5,0x763198ef,"Rings"]]){
    const frame=currentOwner(kind,crc);
    assert.equal(decodeRhythmTrack8Owner(frame,7),name);
    assert.equal(decodeRhythmTrack8Owner(frame,8),null,"stale pack cannot reserve the track");
    assert.equal(decodeRhythmTrack8Owner(frame.with(152,1),7),null,"not published yet");
}
const custom=currentOwner(9,0x76543210);
setWord(custom,61,0x646f6863); // "chod" in the card's little-endian name field
assert.equal(decodeRhythmTrack8Owner(custom,7),"chod");
assert.deepEqual(decodeRhythmEngineStatus(custom),{state:"unknown"},"reservation does not enable custom DSP");
assert.equal(decodeRhythmTrack8Owner(fixture(5,0x763198ef),7),null,"mismatched candidate must not reserve");
assert.equal(decodeRhythmTrack8Owner(stock,7),null);

setWord(stock,31,7);
assert.equal(isRhythmTrack8SamplePack(stock,7),true);
assert.equal(isRhythmTrack8SamplePack(stock,6),false,"same sample state from another pack does not unlock Track 8");
const candidate=stock.slice();setWord(candidate,31,7+5*256);
assert.equal(isRhythmTrack8SamplePack(candidate,7),false,"stock resident with a candidate is not a sample-only pack");
