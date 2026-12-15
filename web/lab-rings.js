import {OrganLoop} from "./organ-loop.js";
import {drawOrganNotes} from "./organ-roll.js";
import {moveChord, setGate} from "./rings-edits.js";
import {decodeRingsSamples, loadRings} from "./rings-voice.js";

const steps = 16;

export class LabRings {
  constructor(root, onDirty) {
    this.svg = root.querySelector("svg");
    this.output = root.querySelector("output");
    this.buttons = [...root.querySelectorAll("[data-rings-edit]")];
    this.onDirty = onDirty;
    this.take = new OrganLoop(steps);
    this.captured = new Map();
    this.cursor = -1;
    this.lastTick = 0;
    this.level = 75;
    this.base = 60;
    this.loadedLane = false;
    this.recording = false;
    this.audio = null;
    this.selected = null;
    const select = event => {
      const rect = event.target.closest("[data-pitch]");
      if (!rect || this.recording) return;
      if (event.type === "keydown") {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
      }
      this.selected = this.take.notes.find(n => n.step === +rect.dataset.start && n.pitch === +rect.dataset.pitch);
      this.controls();
    };
    this.svg.addEventListener("click", select);
    this.svg.addEventListener("keydown", select);
    for (const button of this.buttons) button.onclick = () => this.edit(button.dataset.ringsEdit);
    this.paint();
  }

  get hasLane() { return this.loadedLane || this.take.notes.length > 0 || this.take.held.size > 0; }
  get canUndo() { return this.take.canUndo; }

  undo() {
    if (!this.take.undoLastPass()) return false;
    this.selected = null;
    this.captured.clear();
    this.paint();
    this.onDirty();
    return true;
  }

  setLane(lane) {
    let take = new OrganLoop(steps);
    if (lane != null) {
      if (lane.length !== steps || ![48, 60, 72].includes(lane.base) ||
          !Number.isInteger(lane.level) || lane.level < 0 || lane.level > 100)
        throw new Error("Invalid Rings lane settings");
      take = OrganLoop.load({length: steps, notes: lane.notes, rotor: {}});
    }
    this.stop();
    this.recording = false;
    this.take = take;
    this.loadedLane = lane != null;
    this.level = lane?.level ?? 75;
    this.base = lane?.base ?? 60;
    this.selected = null;
    if (this.audio) this.audio.gain.gain.value = this.level / 75;
    this.paint();
  }

  snapshot(tick = this.lastTick) {
    if (!this.hasLane) return null;
    const copy = new OrganLoop(steps);
    copy.notes = this.take.snapshot().notes;
    copy.held = new Map(this.take.held);
    copy.finish(tick);
    return {length: steps, notes: copy.notes, level: this.level, base: this.base};
  }

  async preload() {
    if (!this.sampleBank) {
      // Decode at the WAVs' native rate without opening a playback device.
      const decoder = new OfflineAudioContext(1, 1, 48047);
      this.sampleBank = decodeRingsSamples(decoder).catch(error => {
        this.sampleBank = undefined;
        throw error;
      });
    }
    return this.sampleBank;
  }

  async enable(ctx, destination) {
    if (this.audio?.ctx === ctx && this.audio.destination === destination) return this.audio.ready;
    this.audio?.voice?.panic();
    this.audio?.gain.disconnect();
    const gain = ctx.createGain();
    gain.gain.value = this.level / 75;
    gain.connect(destination);
    const audio = {ctx, destination, gain, voice: null};
    this.audio = audio;
    audio.ready = loadRings(ctx, gain, this.sampleBank).then(voice => {
      if (this.audio === audio) audio.voice = voice;
      else voice.panic();
    }).catch(error => {
      gain.disconnect();
      if (this.audio === audio) this.audio = null;
      throw error;
    });
    return audio.ready;
  }

  schedule(tick, at, ctx) {
    this.lastTick = tick;
    const audio = this.audio;
    if (audio?.ctx !== ctx || !audio.voice) return;
    for (const event of this.take.events(tick)) {
      if (event.type === "off") audio.voice.endGate(event.id, at);
      if (event.type === "on" && this.captured.get((tick % steps) * 128 + event.note) !== tick)
        audio.voice.noteOn(event.id, event.note, event.velocity, at);
    }
  }

  stop() {
    this.audio?.voice?.panic();
    this.take.ends.clear();
    this.captured.clear();
    this.lastTick = 0;
    this.draw(-1);
  }

  noteOn(id, pitch, velocity) { this.audio?.voice?.noteOn(id, pitch, velocity); }
  noteOff(id) { this.audio?.voice?.noteOff(id); }

  beginPass() {
    if (this.recording) return;
    this.take.beginPass(steps);
    this.recording = true;
    this.selected = null;
    this.controls();
  }

  attack(id, pitch, velocity, tick) {
    if (!this.recording) return;
    this.take.attack(id, pitch, velocity, tick);
    this.captured.set((tick % steps) * 128 + pitch, tick);
    this.paint(tick);
  }

  release(id, tick) {
    if (!this.recording || !this.take.held.has(id)) return;
    this.take.release(id, tick);
    this.paint(tick);
    this.onDirty();
  }

  finish(tick) {
    if (!this.recording) return;
    const held = this.take.held.size;
    this.take.finish(tick);
    this.recording = false;
    this.paint();
    if (held) this.onDirty();
  }

  paint(tick = this.lastTick) {
    const roll = this.take.held.size ? this.snapshot(tick) : this.take;
    this.paintCursor = drawOrganNotes(this.svg, roll);
    this.controls();
    this.paintCursor(this.cursor);
  }

  draw(cursor) {
    const changed = cursor !== this.cursor;
    this.cursor = cursor;
    if (changed && this.take.held.size) this.paint();
    else this.paintCursor(cursor);
  }

  controls() {
    const note = this.selected;
    let label;
    for (const rect of this.svg.querySelectorAll("[data-pitch]")) {
      const chord = note?.step === +rect.dataset.start;
      const selected = chord && note.pitch === +rect.dataset.pitch;
      const title = rect.querySelector("title").textContent;
      rect.setAttribute("role", "button");
      rect.setAttribute("tabindex", this.recording ? "-1" : "0");
      rect.setAttribute("aria-label", title);
      rect.setAttribute("aria-pressed", String(selected));
      rect.classList.toggle("chord-peer", chord);
      if (selected) label = title;
    }
    this.output.textContent = this.recording ? "Finish recording to edit notes." : label ?? "Select a note to edit its chord or gate.";
    const disabled = {
      earlier: note?.step === 0, later: note?.step === steps - 1,
      shorter: note?.gate === 1, longer: note?.gate === steps
    };
    for (const button of this.buttons) button.disabled = !note || this.recording || disabled[button.dataset.ringsEdit];
  }

  edit(action) {
    const note = this.selected;
    if (!note || this.recording) return;
    let step = note.step;
    try {
      // A manual edit retires recording undo. Carry scheduled releases across the edit.
      const edited = new OrganLoop(steps);
      edited.ends = this.take.ends;
      if (action === "earlier" || action === "later") {
        step += action === "earlier" ? -1 : 1;
        edited.notes = moveChord(this.take.notes, note.step, step);
      } else {
        const delta = action === "shorter" ? -1 : 1;
        edited.notes = setGate(this.take.notes, step, note.pitch, note.gate + delta);
        const id = 0x80000000 + step * 128 + note.pitch;
        if (edited.ends.has(id)) edited.ends.set(id, edited.ends.get(id) + delta);
      }
      this.take = edited;
      this.selected = this.take.notes.find(n => n.step === step && n.pitch === note.pitch);
      this.paint();
      this.onDirty();
    } catch (error) {
      this.output.textContent = error.message;
    }
  }
}
