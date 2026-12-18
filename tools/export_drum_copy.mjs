// SPDX-License-Identifier: MPL-2.0
import {spawnSync} from "node:child_process";
import {createHash} from "node:crypto";
import {link, lstat, mkdir, mkdtemp, readFile, readdir, realpath, rm, writeFile} from "node:fs/promises";
import {basename, dirname, isAbsolute, join, relative, resolve, sep} from "node:path";
import {fileURLToPath} from "node:url";
import {parseArgs} from "node:util";
import {newKit} from "../web/drum-kit.js";
import {decodePhraseWave, phraseWave} from "../web/jacquard-live.js";
import {blankPhrase} from "../web/jacquard-take.js";

const cwd = fileURLToPath(new URL("..", import.meta.url));
const help = `Export an offline two-file overlay for the authored, straight two-bar drum subset.

node tools/export_drum_copy.mjs --pack-copy 'snapshot/Rhythm/03_Rings' --pack 4 \\
  --source-project 7 --archive 100_JQ7-saved.wav --track 1 --track 3 \\
  --fresh-browser --output 'drum-copy.zip'

Use an unchanging local copy of the numbered pack, not the device or its card.
Supply --draft-keys keys.json instead if your browser holds Buddy drafts.
The ZIP needs the original pack's PCM; it is not an installable pack.
This first exporter accepts saved rack-only Buddy archives.
Only Pattern 1 neutral one-shots are migrated. Buddy Track 1 must be empty.
The original project, archive, and all other native tracks are left alone.
Audio parity and safe installation on a connected unit are not verified.`;
const strings = ["pack-copy", "pack", "source-project", "archive", "draft-keys", "output"];
const options = Object.fromEntries(strings.map(name => [name, {type: "string"}]));
options.track = {type: "string", multiple: true};
options["fresh-browser"] = {type: "boolean"};
options.help = {type: "boolean"};
const requireThat = (ok, message) => { if (!ok) throw Error(message); };
const number = (s, max) => {
  requireThat(/^[1-9][0-9]?$/.test(s ?? "") && +s <= max, `Expected a number from 1 to ${max}.`);
  return +s;
};
const sha = bytes => createHash("sha256").update(bytes).digest("hex");
const prefix = slot => String(slot).padStart(2, "0");
const indexOfName = name => parseInt(name, 10);
const format = (name, ext) => new RegExp(`^[0-9]{2,3}_.+\\.${ext}$`, "i").test(name);
const beneath = (parent, child) => {
  const path = relative(parent, child);
  return !path || (!isAbsolute(path) && path !== ".." && !path.startsWith(".." + sep));
};
function python(args, allowed = [0]) {
  const result = spawnSync(process.env.CB_PYTHON || "python3", ["-B", ...args], {cwd, encoding: "utf8"});
  if (result.error) throw result.error;
  requireThat(allowed.includes(result.status), String(result.stderr || "Offline check failed.").trim());
  return result.stdout;
}
async function regular(path, limit) {
  const info = await lstat(path);
  requireThat(info.isFile() && info.size > 0 && info.size <= limit, `Unsafe or invalid input: ${basename(path)}.`);
  return readFile(path);
}

const projectSize = 0x29484;
const nativeEmpty = [0, 6, 0, 0, 7, 255, 0, 0];
const stepOffset = (track, pattern, step) => 0x2e4 + (track - 1) * 0x5140 + pattern * 0xa28 + step * 8;
function migrate(image, tracks, saved) {
  requireThat(image.length === projectSize && image.toString("ascii", 0, 4) === "RUSE" &&
    image.readUInt32LE(4) === projectSize && image.readUInt32LE(8) === 1 && image.readUInt32LE(12) === 1,
    "Expected the authored RUSE v1 session format.");
  requireThat(!image.subarray(0x37, 0x2e4).some(Boolean), "Custom scenes or pattern chains are not supported.");
  for (let track = 1; track <= 8; track++) {
    const p = stepOffset(track, 0, 0) + 256;
    requireThat(image.subarray(p, p + 4).equals(Buffer.from([31, 0, 3, 0])),
      "All tracks must start with a straight 32-step Pattern 1.");
  }
  requireThat(saved.rackOnly === true, "Only a saved rack-only Buddy archive is supported.");
  requireThat(saved.engineSlots?.[0] == null, "Buddy Track 1 is already in use.");
  requireThat(!saved.engineSlots?.some(slot => slot?.kit), "An existing Buddy kit needs a shared memory budget.");
  const phrase = {...blankPhrase(), bars: 2};
  const kit = {...newKit(), output: "fm1"};
  const copy = Buffer.from(image);
  copy.fill(0, 16, 48);
  copy.write("Buddy Drum Copy", 16, "ascii");
  let hits = 0;
  // Unassigned fields here are the zero/default bytes of the authored fixture.
  const params = Buffer.alloc(41);
  params[5] = 16;
  params.set([64, 0, 127, 64, 0, 0, 127, 0], 10);
  params[19] = 127;
  params.set([100, 64], 26);
  for (const track of tracks) {
    const i = track - 1, start = 0x28d16 + 41 * i;
    requireThat(!image[0x28ce4 + i] && image.subarray(start, start + 41).equals(params),
      `Track ${track} has a mute or non-default playback/mixer settings.`);
    kit.sounds[i] = image[0x28cec + i];
    let count = 0;
    for (let pattern = 0; pattern < 8; pattern++) {
      for (let index = 0; index < 32; index++) {
        const offset = stepOffset(track, pattern, index);
        const bytes = image.subarray(offset, offset + 8);
        if (bytes.equals(Buffer.from(nativeEmpty))) continue;
        requireThat(!pattern, `Track ${track}: migrate hits from Pattern 1 only.`);
        const velocity = bytes[3];
        requireThat(bytes.equals(Buffer.from([72, 6, 1, velocity, 7, 255, 0, 0])) &&
          velocity > 0 && velocity <= 127, `Track ${track}, step ${index + 1}: unsupported event.`);
        const hit = {pitch: 48 + i, velocity, gate: 6};
        if (phrase.notes[index]) (phrase.chords[index] ??= []).push(hit);
        else phrase.notes[index] = hit;
        copy.set(nativeEmpty, offset);
        count++;
      }
    }
    requireThat(count, `No drums on selected Track ${track}.`);
    hits += count;
  }
  const slots = Array.from({length: 8}, (_, i) => saved.engineSlots?.[i] ?? null);
  slots[0] = {type: 1, kit, phrase};
  const archive = phraseWave({...saved, engineSlots: slots});
  decodePhraseWave(archive);
  return {copy, archive, hits};
}

async function main() {
  const {values: args} = parseArgs({options});
  if (args.help) { console.log(help); return; }
  const packId = number(args.pack, 31), source = number(args["source-project"], 64);
  const tracks = (args.track ?? []).map(t => number(t, 7)).sort((a,b) => a-b);
  requireThat(tracks.length > 0 && new Set(tracks).size === tracks.length, "Choose unique physical drum tracks 1–7.");
  requireThat(args["pack-copy"] && args.output && args.archive, "Specify --pack-copy, --output and --archive. See --help.");
  requireThat(Boolean(args["fresh-browser"]) !== Boolean(args["draft-keys"]),
    "Specify exactly one of --fresh-browser or --draft-keys.");
  const root = resolve(args["pack-copy"]);
  requireThat((await lstat(root)).isDirectory() && basename(root).startsWith(prefix(packId - 1) + "_"),
    "The original numbered pack folder does not match the confirmed pack ID.");
  const parent = await realpath(dirname(resolve(args.output)));
  const dest = join(parent, basename(args.output));
  requireThat(/\.zip$/i.test(dest) && !beneath(await realpath(root), dest),
    "Choose a new ZIP outside the source pack.");
  const draftArgs = args["draft-keys"] ? ["--draft-keys", resolve(args["draft-keys"])] : ["--fresh-browser"];
  const planArgs = ["tools/plan_drum_copy_destination.py", root, "--pack", String(packId),
    "--source-project", String(source), ...draftArgs];
  const plan = () => python(planArgs, [0, 1]);
  const inventory = plan();
  const {candidate, blockers} = JSON.parse(inventory);
  requireThat(candidate, blockers.join(" "));
  const draftFile = args["draft-keys"] ? resolve(args["draft-keys"]) : null;
  const draftBytes = draftFile ? await regular(draftFile, 2 * 1024 * 1024) : null;
  if (draftBytes) {
    const keys = JSON.parse(draftBytes);
    requireThat(!["Slots", "Jacquard"].some(namespace => keys.includes(`CircuitBuddy.${namespace}.${packId}.${source - 1}`)),
      "The source project has a browser draft. Save and refresh the offline snapshot first.");
  }
  const native = join(root, "Sessions"), pcm = join(root, "PCM");
  const projectName = (await readdir(native)).find(n => format(n, "ncs") && indexOfName(n) === source - 1);
  requireThat(projectName, "The source project is not present.");
  const sourcePrefix = new RegExp(`^[0-9]{2,3}_JQ${source}-`, "i");
  const sourceArchives = async () => (await readdir(pcm)).filter(n => format(n, "wav") && sourcePrefix.test(n));
  const archiveNames = await sourceArchives();
  requireThat(archiveNames.length === 1 && archiveNames[0] === args.archive,
    "Supply the one unambiguous saved source archive for that project.");
  const projectPath = join(native, projectName), archivePath = join(pcm, args.archive);
  const image = await regular(projectPath, projectSize);
  const savedBytes = await regular(archivePath, 4 * 1024 * 1024);
  const saved = decodePhraseWave(savedBytes);
  const result = migrate(image, tracks, saved);
  const inspectArgs = ["tools/inspect_legacy_kit.py", projectPath, pcm, "--tracks", ...tracks.map(String)];
  const inspection = python(inspectArgs, [0, 2]);
  const inspect = JSON.parse(inspection);
  requireThat(!inspect.migration.has_known_differences, "Native parameters, timing or locks are outside the authored subset.");
  requireThat(inspect.fits_pcm, "Selected WAVs are missing, unsupported, or exceed the installed FM-1 kit pool.");
  const pcmRefs = [];
  for (const sample of inspect.samples) {
    requireThat(!/^\d+_JQ\d+-/i.test(sample.file), "A Buddy archive is not a kit sample.");
    const bytes = await regular(join(pcm, sample.file), 2 * 1024 * 1024);
    pcmRefs.push({name: sample.file, slot: sample.slot, sha256: sha(bytes)});
  }

  const projectOut = `Sessions/${prefix(candidate.project_slot)}_Buddy Drum Copy.ncs`;
  const archiveOut = `PCM/${prefix(candidate.sample_slot)}_${candidate.archive_prefix}drum-copy.wav`;
  const report = {
    scope: "Offline overlay for the same copied pack only. No hardware playback or live write verified.",
    pack: packId, pack_folder: basename(root), tracks, hits: result.hits,
    source: {project: source, files: {
      [`Sessions/${projectName}`]: sha(image), [`PCM/${args.archive}`]: sha(savedBytes),
    }},
    destination: {project: candidate.project, sample_slot: candidate.sample_slot},
    pcm: pcmRefs, device_frames: inspect.required_frames,
    output: {[projectOut]: sha(result.copy), [archiveOut]: sha(result.archive)},
  };
  // Publish one fully checked ZIP with an exclusive link. A partial pair never
  // appears at the requested path and an existing destination is not replaced.
  const temp = await mkdtemp(join(parent, ".cb-drum-export-"));
  try {
    await mkdir(join(temp, "Sessions"));
    await mkdir(join(temp, "PCM"));
    await writeFile(join(temp, projectOut), result.copy);
    await writeFile(join(temp, archiveOut), result.archive);
    await writeFile(join(temp, "manifest.json"), JSON.stringify(report, null, 2) + "\n");
    const zip = join(temp, "overlay.zip");
    python(["-c", `import sys, zipfile
from pathlib import Path
root = Path(sys.argv[1])
with zipfile.ZipFile(sys.argv[2], 'x', zipfile.ZIP_DEFLATED) as z:
    for name in sys.argv[3:]:
        z.write(root / name, name)
with zipfile.ZipFile(sys.argv[2]) as z:
    if z.testzip() is not None:
        raise ValueError("Corrupt overlay")`, temp, zip, projectOut, archiveOut, "manifest.json"]);
    requireThat(plan() === inventory && python(inspectArgs, [0, 2]) === inspection &&
      (await sourceArchives()).join("\0") === args.archive &&
      (!draftFile || (await regular(draftFile, 2 * 1024 * 1024)).equals(draftBytes)) &&
      (await regular(projectPath, projectSize)).equals(image) &&
      (await regular(archivePath, 4 * 1024 * 1024)).equals(savedBytes),
      "The source changed during export; no overlay was published.");
    for (const ref of pcmRefs) requireThat(
      sha(await regular(join(pcm, ref.name), 2 * 1024 * 1024)) === ref.sha256, "A source WAV changed during export.");
    try { await link(zip, dest); }
    catch (error) {
      if (error.code === "EEXIST") throw Error("Output ZIP already exists.");
      throw error;
    }
  } finally {
    await rm(temp, {recursive: true, force: true});
  }
  console.log(JSON.stringify(report, null, 2));
}
main().catch(error => { console.error(error.message); process.exitCode = 1; });
