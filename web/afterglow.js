import {bindBuddyPlayMidi} from "./afterglow-midi.js";
import {pressureBloom,sustainBloom} from "./pressure-bloom.js";

const $ = id => document.getElementById(id);
const manifestURL = new URL("./afterglow-sounds/manifest.json", import.meta.url);
const letters = "awsedftgyhujk";
const names = ["C","C♯","D","D♯","E","F","F♯","G","G♯","A","A♯","B"];
const noteName = midi => names[midi % 12] + (Math.floor(midi / 12) - 1);
const buffers = new Map(), held = new Map(), sounding = new Set();
let packName = "";
let presets, preset, localPreset, buffer, decoder, context, filter, octave = 0, request = 0, fileRequest = 0;
const root = () => preset?.root ?? 60;
const base = () => Math.floor(root() / 12) * 12 + octave * 12;
const cutoff = () => 120 * 150 ** (Number($("cutoff").value) / 100);
const release = () => .012 * 100 ** (Number($("release").value) / 100);

function drawSample() {
  const canvas = $("wave"), g = canvas.getContext("2d");
  const {width, height} = canvas, middle = height / 2;
  g.clearRect(0, 0, width, height);
  if (!buffer) return;
  const samples = buffer.getChannelData(0), start = width * Number($("start").value) / 100;
  for (let x = 0; x < width; x++) {
    let lo = 0, hi = 0;
    const end = Math.floor((x+1) * samples.length / width);
    for (let i = Math.floor(x * samples.length / width); i < end; i++) {
      lo = Math.min(lo, samples[i]); hi = Math.max(hi, samples[i]);
    }
    g.fillStyle = x < start ? "#567573" : "#8be2c9";
    g.fillRect(x, middle - hi * middle, 1, Math.max(1, (hi - lo) * middle));
  }
  g.fillStyle = "#e0f9f7"; g.fillRect(start, 0, 2, height);
}

function showControls() {
  const hz = cutoff();
  $("cutoffValue").value = hz < 1000 ? Math.round(hz) + " Hz" : (hz/1000).toFixed(1) + " kHz";
  $("releaseValue").value = Math.round(release()*1000) + " ms";
  $("startValue").value = $("start").value + "%";
  for (const control of ["start", "cutoff", "release"]) {
    const dial = $(control);
    dial.parentElement.style.setProperty("--angle", (270 * dial.value / dial.max - 135) + "deg");
    dial.setAttribute("aria-valuetext", $(control+"Value").value);
  }
  if (filter) filter.frequency.setTargetAtTime(hz, context.currentTime, .01);
}

function paintKeys() {
  const pitches = new Set(Array.from(held.values(), voice => voice.pitch));
  for (const key of $("keys").children) key.setAttribute("aria-pressed", pitches.has(Number(key.dataset.pitch)));
}

function silence() {
  held.clear();
  for (const voice of sounding) {
    voice.gain.disconnect();
    voice.source.stop();
  }
  sounding.clear();
  paintKeys();
}

function lift(id) {
  const voice = held.get(id);
  if (!voice) return;
  held.delete(id);
  const now = context.currentTime, duration = release();
  voice.gain.gain.cancelAndHoldAtTime(now);
  voice.gain.gain.linearRampToValueAtTime(0, now + duration);
  voice.source.stop(now + duration);
  paintKeys();
}

function enableAudio() {
  if (!context) {
    context = new AudioContext();
    filter = context.createBiquadFilter();
    filter.type = "lowpass"; filter.Q.value = .7; filter.frequency.value = cutoff();
    filter.connect(context.destination);
  }
  return context.resume();
}

function play(id, pitch, velocity = 127) {
  if (!buffer || held.has(id)) return;
  try {
    enableAudio().catch(() => { silence(); $("status").value = "Audio could not start. Try Audition again."; });
    const gain = context.createGain(), source = context.createBufferSource();
    source.buffer = buffer;
    source.playbackRate.value = 2 ** ((pitch - root()) / 12);
    const now = context.currentTime;
    gain.gain.setValueAtTime(0, now);
    gain.gain.linearRampToValueAtTime(.45 * velocity / 127, now + .004);
    source.connect(gain).connect(filter);
    const voice = {source, gain, pitch};
    source.onended = () => {
      if (held.get(id) === voice) held.delete(id);
      sounding.delete(voice);
      gain.disconnect(); source.disconnect();
      paintKeys();
    };
    const offset=buffer.duration * Number($("start").value) / 100;
    if(preset===pressureBloom && id!=="audition" && id!=="activate")sustainBloom(source,offset);
    source.start(now, offset);
    sounding.add(voice); held.set(id, voice); paintKeys();
    $("status").value = "Ready";
  } catch (error) {
    $("status").value = "Audio unavailable · " + error.message;
  }
}

function keyboard() {
  const low = base();
  $("range").value = noteName(low) + "–" + noteName(low + 12);
  $("lower").disabled = !buffer || octave <= -2;
  $("upper").disabled = !buffer || octave >= 2;
  $("keys").replaceChildren();
  let whites = 0;
  for (let i = 0; i < letters.length; i++) {
    const key = document.createElement("button"), pitch = low + i, name = noteName(pitch);
    const sharp = name.includes("♯");
    key.className = sharp ? "black" : "white";
    if (sharp) key.style.left = whites * 12.5 + "%"; else whites++;
    key.disabled = !buffer;
    key.dataset.pitch = pitch; key.setAttribute("aria-label", name);
    key.setAttribute("aria-pressed", "false");
    const shortcut = document.createElement("small");
    shortcut.textContent = letters[i].toUpperCase(); key.append(name, shortcut);
    key.onpointerdown = event => {
      if (event.button !== 0) return;
      event.preventDefault(); key.setPointerCapture(event.pointerId);
      play("pointer"+event.pointerId, pitch);
    };
    key.onpointercancel = key.onpointerup = key.onlostpointercapture = event => lift("pointer"+event.pointerId);
    key.onclick = event => {
      if (event.detail === 0) { lift("activate"); play("activate", pitch); }
    };
    $("keys").append(key);
  }
}

function decode(bytes) {
  decoder ??= new OfflineAudioContext(1, 1, 48000);
  return decoder.decodeAudioData(bytes);
}

async function selectPreset() {
  const ticket = ++request;
  silence(); octave = 0; buffer = null;
  preset = $("preset").value === "local" ? localPreset : presets.find(item => String(item.slot) === $("preset").value);
  $("status").value = "Loading sample…"; $("sampleInfo").value = ""; $("audition").disabled = true;
  keyboard(); drawSample();
  try {
    let decoded = preset.buffer;
    if (!decoded) {
      const url = new URL(preset.file, manifestURL).href;
      if (!buffers.has(url)) {
        buffers.set(url, fetch(url).then(async response => {
          if (!response.ok) throw Error("Sample unavailable");
          return decode(await response.arrayBuffer());
        }).catch(error => { buffers.delete(url); throw error; }));
      }
      decoded = await buffers.get(url);
    }
    if (ticket !== request) return;
    buffer = decoded;
    $("sampleInfo").value = (preset.root == null ? "One-shot" : "Root " + noteName(preset.root)) +
      " · " + buffer.duration.toFixed(2) + " s";
    $("status").value = "Ready"; $("audition").disabled = false;
    keyboard(); drawSample();
  } catch (error) {
    if (ticket === request) $("status").value = "Could not load " + preset.name + " · " + error.message;
  }
}

$("localWav").onchange = async event => {
  const file = event.target.files[0];
  if (!file) return;
  event.target.value = "";
  const ticket = ++fileRequest;
  try {
    const bytes = await file.arrayBuffer(), header = new DataView(bytes);
    if (bytes.byteLength < 12 || header.getUint32(0) !== 0x52494646 || header.getUint32(8) !== 0x57415645)
      throw Error("Choose a RIFF WAV file.");
    const decoded = await decode(bytes);
    if (ticket !== fileRequest) return;
    localPreset = {name: file.name, root: 60, buffer: decoded};
    let option = $("preset").querySelector('[value="local"]');
    if (!option) { option = new Option("", "local"); $("preset").add(option); }
    option.textContent = file.name + " · Local WAV";
    $("preset").value = "local"; $("preset").disabled = false;
    await selectPreset();
  } catch (error) {
    if (ticket === fileRequest) $("status").value = "Could not open WAV · " + error.message;
  }
};

$("audition").onclick = () => { lift("audition"); play("audition", root()); };
$("lower").onclick = () => { silence(); octave--; keyboard(); };
$("upper").onclick = () => { silence(); octave++; keyboard(); };
$("preset").onchange = () => { fileRequest++; selectPreset(); };
for (const control of ["start", "cutoff", "release"]) $(control).oninput = () => {
  showControls();
  if (control === "start") drawSample();
};
window.addEventListener("keydown", event => {
  if (event.ctrlKey || event.altKey || event.metaKey || event.target.closest?.("input,select,textarea")) return;
  const index = letters.indexOf(event.code.slice(3).toLowerCase());
  if (event.code.startsWith("Key") && index >= 0) {
    event.preventDefault(); if (!event.repeat) play(event.code, base() + index);
  }
});
window.addEventListener("keyup", event => lift(event.code));
window.addEventListener("blur", silence);
window.addEventListener("pagehide", silence);
document.addEventListener("visibilitychange", () => { if (document.hidden) silence(); });
keyboard(); showControls();
bindBuddyPlayMidi({enableAudio, noteOn:(pitch, velocity) => play("midi"+pitch, root()+pitch-60, velocity),
  noteOff:pitch => lift("midi"+pitch)});
try {
  const response = await fetch(manifestURL);
  if (!response.ok) throw Error("Manifest unavailable");
  const pack = await response.json();
  presets = [...pack.presets,pressureBloom];
  packName = pack.name;
  if (pack.demo && pack.pack) {
    $("demo").href = new URL(pack.demo, manifestURL);
    $("download").href = new URL(pack.pack, manifestURL);
    $("packLinks").hidden = false;
  }
  for (const item of pack.presets) $("preset").add(new Option(item.name, item.slot));
  const extras=document.createElement("optgroup");
  extras.label="Buddy Play originals";
  extras.append(new Option(pressureBloom.name,pressureBloom.slot));
  $("preset").append(extras);
  if(new URLSearchParams(location.search).get("preset")===pressureBloom.slot)$("preset").value=pressureBloom.slot;
  $("preset").disabled = false;
  if (!localPreset) await selectPreset();
} catch (error) {
  $("status").value = "Could not open sample pack · " + error.message;
}
