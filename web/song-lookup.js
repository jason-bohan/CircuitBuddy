// SM2 queries use only rebuildSongIndex output. No storage reads or device commands.
const searchKey = text => text.normalize("NFC").toLowerCase();

// JSON objects may be decoded with different key order after a card rescan.
function sameData(a, b) {
  if (a === b) return true;
  if (!a || !b || typeof a !== "object" || typeof b !== "object") return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length &&
    keys.every(key => Object.hasOwn(b, key) && sameData(a[key], b[key]));
}

/**
 * Return every matching title, including manual legacy choices. Display names
 * never identify a song. Keep the selection snapshot separate from UI labels.
 */
export function songChoices(index, filter = "") {
  const query = searchKey(filter.trim());
  const choices = [];
  for (const song of index.songs) {
    // Use the recovered title when a newer, incomplete rename did not commit.
    const entry = song.latest ?? song.revisions.find(revision => revision.name);
    if (!entry || !searchKey(entry.name).includes(query)) continue;
    const verified = song.state === "verified" && song.latest?.state === "verified";
    choices.push({
      name: entry.name, binding: structuredClone(entry.binding),
      id: song.id, revision: entry.revision, state: song.state,
      selection: verified ? structuredClone(entry.manifest) : null
    });
  }
  for (const row of index.legacy) {
    if (searchKey(row.name).includes(query)) {
      choices.push({name: row.name, binding: structuredClone(row.binding),
        id: null, revision: null, state: "unverified", selection: null});
    }
  }
  return choices.sort((a, b) => a.name.localeCompare(b.name) ||
    a.binding.packSlot - b.binding.packSlot || a.binding.projectSlot - b.binding.projectSlot);
}

/**
 * Recheck an explicit selection against a freshly rebuilt index. A replacement
 * card, rollback, rename or changed dependency requires a new choice. The caller
 * still needs SM6 to confirm what the paired Rhythm actually applied.
 */
export function resolveSongSelection(index, selection) {
  if (!selection) return {state: "unverified"};
  if (selection.binding?.libraryId !== index.libraryId) return {state: "wrong-library"};
  const song = index.songs.find(row => row.id === selection.songId);
  if (!song) return {state: "missing"};
  if (song.state !== "verified") return {state: song.state};
  if (song.latest?.state !== "verified" || !sameData(selection, song.latest.manifest)) {
    return {state: "changed"};
  }
  return {state: "verified", manifest: structuredClone(song.latest.manifest)};
}
