// Arrhythmia 0.3.3 production engine status, 9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30.
// patches/src/{enginequery.h,enginepack.h}; tools/module.py (decode_engstatus).
const PREFIX = [0xf0, 0, 0x20, 0x29, 0, 0x60, 0x10, 0x0b];
const WORD_STARTS = [
    ...Array.from({ length: 28 }, (_, i) => 11 + 5 * i),
    ...Array.from({ length: 19 }, (_, i) => 157 + 5 * i),
];
// Body CRC and kind of the pinned upstream web/engines/*.dse files. CRC is
// a stock-file fingerprint, not authentication or a test of the live audio.
const STOCK_ENGINES = new Map([
    [0x1441440d, [3, "303"]], [0xc1aec46d, [1, "fm"]],
    [0xe5973c87, [6, "formant"]], [0x763198ef, [5, "rings"]],
]);

export function encodeEngineStatusRequest() {
    return Uint8Array.of(...PREFIX, 0xf7);
}

const unknown = () => ({ state: "unknown" });
function word(frame, at) {
    let out = 0;
    for (let j = 0; j < 5; ++j) out = out * 128 + frame[at + j];
    return out;
}

// This pure decoder does not bind a reply to a connection or request; the
// transport must scope it to the active Rhythm and invalidate on disconnect.
// No nonce is present. Do not use cached or card-config data as live identity.
function validV5(frame) {
    if (!(frame instanceof Uint8Array || Array.isArray(frame)) ||
        frame.length !== 253 || frame[252] !== 0xf7 ||
        !PREFIX.every((byte, i) => frame[i] === byte) ||
        frame[8] !== 0x45 || frame[9] !== 5) return false;
    for (let i = 1; i < 252; ++i) {
        if (!Number.isInteger(frame[i]) || frame[i] < 0 || frame[i] > 127) return false;
    }
    return frame[10] <= 31 && !WORD_STARTS.some(at => frame[at] > 15);
}
function stableResident(frame) {
    // Require engine-pack state, resident state and published voice state.
    if ((frame[10] & 25) !== 25 || word(frame, 11) !== 0x31504f45) return null;
    const phase = word(frame, 16) & 255;
    const resident = word(frame, 21);
    const pair = resident & 255, kind = (resident >>> 8) & 255, fault = (resident >>> 16) & 255;
    const crc = word(frame, 26);
    const [published, token, loader, queue, busy, excluded] = frame.slice(151, 157);
    const packPhase = word(frame, 217) & 255;
    const health = word(frame, 237);
    if (phase !== 0 || fault || (token & 1) || loader === 5 ||
        busy || excluded || packPhase === 1 || packPhase === 2) return null;
    return {pair,kind,crc,published,queue,health};
}
export function decodeRhythmEngineStatus(frame) {
    if (!validV5(frame)) return null;
    const resident=stableResident(frame);
    if(!resident)return unknown();
    const {pair,kind,crc,published,queue,health}=resident;
    if (pair === 0 && kind === 0 && crc === 0 && published === 0 && queue === 0) {
        return { state: "samples" };
    }
    const engine = STOCK_ENGINES.get(crc);
    if (pair !== 1 || !engine || queue !== 3 || kind !== published ||
        engine[0] !== kind || (health !== 1 && health !== 0x10001)) return unknown();
    return { state: "loaded", engine: engine[1] };
}

// Ownership is distinct from being able to play or edit an engine. A custom
// published engine can reserve Track 8 without trusting it as a known voice.
export function decodeRhythmTrack8Owner(frame,pack) {
    if(!Number.isInteger(pack)||!validV5(frame))return null;
    const r=stableResident(frame),candidate=word(frame,31);
    if(!r||r.pair!==1||!r.kind||r.kind!==r.published||r.queue!==3||
       (r.health!==1&&r.health!==0x10001)||!r.crc||r.crc!==word(frame,36)||
       (candidate&255)!==pack||((candidate>>>8)&255)!==r.kind)return null;
    const known=STOCK_ENGINES.get(r.crc);
    if(known?.[0]===r.kind)return {303:"303",fm:"FM",formant:"Formant",rings:"Rings"}[known[1]];
    const label=[word(frame,61),word(frame,66)].flatMap(w=>[0,8,16,24].map(n=>(w>>>n)&255));
    const name=String.fromCharCode(...label).replace(/\0+$/,"");
    return /^[A-Za-z0-9][A-Za-z0-9 ._-]{0,7}$/.test(name)?name:"published engine";
}

// The candidate pack is populated by pack access even when its native voices
// are samples. A stock resident on another pack or a pending candidate is not
// evidence that the currently followed pack is sample-only.
export function isRhythmTrack8SamplePack(frame,pack) {
    return Number.isInteger(pack) && pack >= 0 && pack < 128 &&
      decodeRhythmEngineStatus(frame)?.state==="samples" && (word(frame,31)&0xffff)===pack;
}
