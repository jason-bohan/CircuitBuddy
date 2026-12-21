// SPDX-License-Identifier: MPL-2.0
// Copy one Rhythm sample, at full length, into an empty slot of another pack.
// The read and the verified write are the bridge's existing file service
// calls; nothing passes through FM-1 memory, so a take up to 30 s fits.
import {fetchRhythmSample, cropRhythmWave, saveRhythmTake, wavePreview} from "./rhythm-sample.js";

export const copyStem = name => name.replace(/^\d+_/, "").replace(/\.wav$/i, "")
  .replace(/[^A-Za-z0-9 _-]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 24).trim() || "Copied sample";

export async function copyRhythmSample(access, from, slot, to, stem,
    {fetch = fetchRhythmSample, crop = cropRhythmWave, save = saveRhythmTake} = {}) {
  if (!Number.isInteger(from) || !Number.isInteger(to) || !Number.isInteger(slot)) throw Error("Choose a sample and a pack.");
  if (from === to) throw Error("Choose a different pack to copy into.");
  const wav = await fetch(access, from, slot);
  const {rate, count} = wavePreview(wav, 1);
  if (count > rate * 30) throw Error("The Rhythm takes samples up to 30 seconds.");
  // The Rhythm plays 48 kHz. Convert other rates, keeping the whole file.
  const take = rate === 48000 ? wav : await crop(wav, 0, 16383);
  return save(access, to, stem, take);
}
