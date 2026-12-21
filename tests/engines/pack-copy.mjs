// SPDX-License-Identifier: MPL-2.0
// Full-length copy of a Rhythm sample into another pack (web/pack-copy.js).
import test from "node:test";
import assert from "node:assert/strict";
import {copyRhythmSample, copyStem} from "../../web/pack-copy.js";

function wav(frames, rate = 48000) {
  const out = new Uint8Array(44 + frames * 2), v = new DataView(out.buffer);
  const tag = (at, s) => out.set([...s].map(c => c.charCodeAt(0)), at);
  tag(0, "RIFF"); v.setUint32(4, out.length - 8, true); tag(8, "WAVEfmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true);
  v.setUint16(34, 16, true); tag(36, "data"); v.setUint32(40, frames * 2, true);
  for (let i = 0; i < frames; i++) v.setInt16(44 + 2 * i, (i % 200) * 100, true);
  return out;
}

test("a phrase longer than the FM-1 take memory copies byte for byte", async () => {
  const phrase = wav(48000 * 8), saved = [];
  const row = await copyRhythmSample("access", 0, 12, 3, "Verse phrase", {
    fetch: async (access, pack, slot) => { assert.deepEqual([access, pack, slot], ["access", 0, 12]); return phrase; },
    crop: () => assert.fail("48 kHz needs no conversion"),
    save: async (access, pack, stem, data) => { saved.push([pack, stem, data]); return {id: 40, name: "40_Verse phrase.wav"}; },
  });
  assert.equal(row.name, "40_Verse phrase.wav");
  assert.equal(saved.length, 1);
  assert.equal(saved[0][0], 3);
  assert.equal(saved[0][1], "Verse phrase");
  assert.equal(saved[0][2], phrase);
});

test("other rates convert to 48 kHz over the whole file", async () => {
  const source = wav(44100, 44100), converted = wav(48000);
  let markers;
  await copyRhythmSample("a", 1, 2, 4, "Loop", {
    fetch: async () => source,
    crop: async (data, start, end) => { markers = [data, start, end]; return converted; },
    save: async (access, pack, stem, data) => { assert.equal(data, converted); return {}; },
  });
  assert.deepEqual(markers, [source, 0, 16383]);
});

test("refuses the same pack and samples over 30 seconds, before writing", async () => {
  const save = () => assert.fail("must not write");
  await assert.rejects(copyRhythmSample("a", 2, 1, 2, "X", {fetch: async () => wav(10), save}), /different pack/);
  await assert.rejects(copyRhythmSample("a", 1, 1, 2, "X", {fetch: async () => wav(48000 * 30 + 1), save}), /30 seconds/);
});

test("the default name drops the slot number and characters the Rhythm refuses", () => {
  assert.equal(copyStem("07_Verse (take 2).wav"), "Verse take 2");
  assert.equal(copyStem("12_.wav"), "Copied sample");
  assert.equal(copyStem("03_" + "A".repeat(40) + ".WAV"), "A".repeat(24));
});
