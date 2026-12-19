// The browser decoder (web/logical-state.js) must decode every recorded stream exactly as the
// iPhone app's C decoder does. Golden JSON: design/second-screen/*.json, written by the C decoder
// (python tools/second_screen_preview.py writes the streams; see docs/SECOND_SCREEN.md).
import assert from "node:assert/strict";
import {readFileSync, readdirSync} from "node:fs";
import {createState, receive} from "../../web/logical-state.js";

const dir = new URL("../../design/second-screen/", import.meta.url);
const streams = readdirSync(dir).filter(f => f.endsWith(".syx"));
assert.ok(streams.length >= 5, "recorded streams present");
for (const name of streams) {
  const bytes = readFileSync(new URL(name, dir));
  const golden = JSON.parse(readFileSync(new URL(name.replace(".syx", ".json"), dir), "utf8"));
  for (const split of [bytes.length, 1, 7]) {       // whole, byte by byte, odd chunks
    const s = createState();
    let applied = 0;
    for (let i = 0; i < bytes.length; i += split) applied += receive(s, bytes.subarray(i, i + split));
    const got = {applied, logical: +s.logical, page: s.page, track: s.track, engine: s.engine, title: s.title.replace(/["\\]/g, ""),
      k1: s.k1, k2: s.k2, cpu_pct: s.cpu_pct, xruns: s.xruns, playing: +s.playing, record_mode: s.record_mode, bar: s.bar,
      step: s.step, tick: s.tick, bpm_x10: s.bpm_x10, trim: s.trim, loop: s.loop, active_pair: s.active_pair, fine: +s.fine,
      duration_ms: s.duration_ms, cursor: s.cursor, view: s.view, peaks: s.peaks, phrase_track: s.phrase_track, phrase_bars: s.phrase_bars,
      notes: s.notes, rack: s.rack, kit_held: s.kit_held, kit_hit: s.kit_hit, kit_selected: s.kit_selected};
    for (const key of Object.keys(golden)) assert.deepEqual(got[key], golden[key], `${name} (chunks of ${split}): ${key}`);
  }
}
// Pixel rows (cmd 1) and foreign SysEx are ignored.
const s = createState();
assert.equal(receive(s, [0xF0, 0x7D, 0x46, 0x53, 0x01, 5, 0, 0, 0, 3, 1, 2, 3, 0xF7, 0xF0, 0x00, 0x20, 0x29, 0xF7]), 0);
console.log(`Browser second-screen decoder matches the C decoder on ${streams.length} recorded streams.`);
const message=(cmd,...args)=>receive(s,[240,125,70,83,cmd,...args,247]);
assert.equal(message(0x24,10,1,30,1),1);
assert.deepEqual(s.view,[138,158]);
message(0x21,0,10,90);
assert.deepEqual(s.peaks,[[10,90]]);
assert.equal(message(0x24,30,1,10,1),0);
assert.deepEqual(s.peaks,[[10,90]]);
message(0x24,0,0,127,127);
assert.deepEqual(s.peaks,[]);
message(0x20,0,0,127,127,0,0,127,127,0,10,0);
assert.equal(message(0x20,127,127,0,0,0,0,127,127,0,0,0),0);
assert.deepEqual(s.trim,[0,16383]);
assert.equal(message(0x14,1,5,4,95,0,0,0),1);
assert.equal(message(0x14,0,6,3,96,0,0,0),0);
assert.equal(s.bar,5); assert.equal(s.tick,95);
assert.equal(message(0x22,10,0xf8,2),1); assert.equal(s.cursor,266);
message(0x11,8,1,1,2,0);assert.deepEqual(s.trim,[0,0]);assert.equal(s.duration_ms,0);
message(0x14,1,1,0,0,0,0,0,2,0,0);assert.equal(s.bar_origin,128);
message(0x20,0,0,127,127,0,0,127,127,0,127,127,48,106,1,0);assert.equal(s.duration_ms,30000);
message(0x13,7,0,0,0,8,127,127,127,0,0,0,0,48,106,1,0);assert.equal(s.k2[2],30000);
message(0x30,2,8,0,0,0,6,0,60,90,1);message(0x30,2,9,8);assert.equal(s.notes.length,1);
message(0x11,11,1,1,10,0);
for(let pad=0;pad<8;pad++){
  const bins=Array.from({length:16},()=>[pad,127-pad]);
  message(0x34,pad,...Buffer.from("Pad "+pad));message(0x33,pad,...bins.flat());
  assert.deepEqual(s.kit_wave[pad],bins);assert.equal(s.kit_name[pad],"Pad "+pad);
}
assert.equal(message(0x33,8,...Array(32).fill(64)),0);
assert.equal(message(0x33,7,...[96,4],...Array(30).fill(64)),0);
assert.equal(message(0x34,7,...Array(49).fill(65)),0);
message(0x11,11,1,1,11,0);assert.deepEqual(s.kit_wave,Array(8).fill(null));assert.deepEqual(s.kit_name,Array(8).fill(""));
// ENGINE (0x16): WTS and Bass settings for the dedicated views.
const e=createState();
assert.equal(receive(e,[240,125,70,83,0x16,48,2,70,62,38,1,1,247]),1);
assert.deepEqual(e.synth,{scan:48,chorus:2,tone:70,cutoff:62,resonance:38,poly:1,arp:1,chord:null,fm:null});  // a 7-byte ENGINE: no chord
assert.equal(receive(e,[240,125,70,83,0x16,48,4,70,62,38,1,1,247]),0);
assert.equal(e.synth.chorus,2);
// ENGINE with the Chord bytes appended.
assert.equal(e.synth.chord,null);
assert.equal(receive(e,[240,125,70,83,0x16,48,2,70,62,38,1,1,3,2,1,60,247]),1);
assert.deepEqual(e.synth.chord,{quality:3,voicing:2,strum:1,root:60});
assert.equal(e.synth.fm,null);                                                   // 11 bytes: no FM
// ENGINE with the FM bytes appended (ratio index, depth, feedback, decay).
assert.equal(receive(e,[240,125,70,83,0x16,48,2,70,62,38,1,1,3,2,1,60,2,90,32,48,247]),1);
assert.deepEqual(e.synth.fm,{ratio:2,depth:90,feedback:32,decay:48});
assert.deepEqual(e.synth.chord,{quality:3,voicing:2,strum:1,root:60});
assert.equal(receive(e,[240,125,70,83,0x16,48,2,70,62,38,1,1,3,2,1,60,8,90,32,48,247]),1);
assert.equal(e.synth.fm,null);                                                   // ratio index 8 does not exist
// ENGINE bytes 17-23 on the Bass page: env mod, decay, accent, drive, wave, slide, preset (16: Custom).
const bass=[48,2,70,62,38,0,1,3,2,1,60,2,90,32,48,0,0,80,52,96,24,0,64,0];
const engine=bytes=>receive(e,[240,125,70,83,0x16,...bytes,247]);
assert.equal(engine(bass),1); assert.equal(e.synth.bass,undefined);              // not the Bass engine
assert.equal(receive(e,[240,125,70,83,0x11,13,4,4,9,0,247]),1);
assert.equal(engine(bass.slice(0,17)),1); assert.equal(e.synth.bass,null);       // an older 17-byte ENGINE
assert.equal(e.synth.cutoff,62);
assert.equal(engine(bass.slice(0,23)),1); assert.equal(e.synth.bass,null);       // one byte short
assert.equal(engine(bass),1);
assert.deepEqual(e.synth.bass,{envmod:80,decay:52,accent:96,drive:24,wave:0,slide:64,preset:0});
assert.deepEqual(e.synth.fm,{ratio:2,depth:90,feedback:32,decay:48});
assert.equal(engine([...bass.slice(0,23),16]),1); assert.equal(e.synth.bass.preset,16);  // Custom
assert.equal(engine([...bass.slice(0,23),17]),1); assert.equal(e.synth.bass,null);       // no preset 17
assert.equal(receive(e,[240,125,70,83,0x11,15,4,6,10,0,247]),1); assert.equal(e.synth,null);
