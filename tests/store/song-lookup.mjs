import assert from "node:assert/strict";
import {test} from "node:test";
import {songChoices, resolveSongSelection} from "../../web/song-lookup.js";

// Rebuilt index rows, after the storage adapter's observation and verification.
const libraryId = "card-A";
const first = "11111111-1111-4111-8111-111111111111";
const second = "22222222-2222-4222-8222-222222222222";
function song(id, packSlot, name = "Café", revision = 1) {
  const binding = {libraryId, packId: "pack-" + packSlot, packSlot, projectSlot: 3};
  const manifest = {songId: id, name, revision, binding,
    files: [{id: "take", checksum: {algorithm: "crc32", value: "abcdef01"}}]};
  const latest = {id, name, revision, binding, manifest, state: "verified"};
  return {id, latest, state: "verified", revisions: [latest]};
}
const index = (...songs) => ({libraryId, songs, legacy: [], rejected: []});

test("duplicate titles retain exact choices, including a manual legacy option", () => {
  const card = index(song(first, 7), song(second, 2));
  card.legacy.push({name: "Café", binding: card.songs[0].latest.binding, state: "unverified"});
  const choices = songChoices(card, "  CAFE\u0301 ");
  assert.deepEqual(choices.map(row => row.id), [second, first, null]);
  assert.equal(resolveSongSelection(card, choices[0].selection).manifest.songId, second);
  assert.equal(resolveSongSelection(card, choices[1].selection).manifest.songId, first);
  assert.deepEqual(resolveSongSelection(card, choices[2].selection), {state: "unverified"});
  assert.deepEqual(songChoices(card, "unrelated"), []);
});

test("a stale selection never follows a renamed song, reused slot or swapped card", () => {
  const card = index(song(first, 2));
  const [{selection}] = songChoices(card);
  const renamed = index(song(first, 2, "New title", 2));
  assert.deepEqual(songChoices(renamed, "Café"), []);
  assert.deepEqual(resolveSongSelection(renamed, selection), {state: "changed"});
  assert.deepEqual(resolveSongSelection(index(song(second, 2)), selection), {state: "missing"});
  assert.deepEqual(resolveSongSelection(index(song(first, 5)), selection), {state: "changed"});
  assert.deepEqual(resolveSongSelection({...card, libraryId: "card-B"}, selection), {state: "wrong-library"});
});

test("recovery uses the last verified title and never promotes a conflicting revision", () => {
  const row = song(first, 2);
  const newer = song(first, 2, "Interrupted rename", 2).latest;
  row.revisions.unshift({...newer, state: "incomplete"});
  const [{name, selection}] = songChoices(index(row));
  assert.equal(name, "Café");
  assert.equal(selection.revision, 1);
  for (const state of ["incomplete", "ambiguous-binding", "ambiguous-revision"]) {
    const blocked = index({...row, state, latest: null});
    assert.equal(songChoices(blocked)[0].selection, null);
    assert.deepEqual(resolveSongSelection(blocked, selection), {state});
  }
});

test("reordered fields are harmless, changed dependencies and mutated snapshots are not", () => {
  const card = index(song(first, 3));
  const [choice] = songChoices(card);
  const reordered = Object.fromEntries(Object.entries(choice.selection).reverse());
  const result = resolveSongSelection(card, reordered);
  assert.equal(result.state, "verified");
  result.manifest.files[0].checksum.value = "00000000";
  choice.binding.projectSlot = 64;
  const current = card.songs[0].latest.manifest;
  assert.equal(current.binding.projectSlot, 3);
  assert.equal(current.files[0].checksum.value, "abcdef01");
  current.files[0].checksum.value = "01234567";
  assert.deepEqual(resolveSongSelection(card, choice.selection), {state: "changed"});
});
