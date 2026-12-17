import {OrganLoop} from "./organ-loop.js";

const steps = 16;

function copyNotes(notes, length=steps) {
  // Use the same note validation and copying as a Rings card reload.
  try {
    return OrganLoop.load({length, notes, rotor: {}}).notes;
  } catch (cause) {
    throw new Error("The lane contains invalid notes.", {cause});
  }
}

function checkStep(step, length=steps) {
  if (!Number.isInteger(step) || step < 0 || step >= length)
    throw new RangeError(`Choose a step from 1 to ${length}.`);
}

export function moveChord(notes, from, to, length=steps, pitch=null) {
  checkStep(from, length);
  checkStep(to, length);
  const updated = copyNotes(notes, length);
  const moving = updated.filter(note => note.step === from && (pitch === null || note.pitch === pitch));
  if (!moving.length) throw new Error(`Step ${from + 1} has no notes matching the selection.`);
  if (from === to) return notes;

  const occupied = new Set(updated.filter(note => note.step === to).map(note => note.pitch));
  if (moving.some(note => occupied.has(note.pitch)))
    throw new Error(`Step ${to + 1} already has a note at the same pitch.`);
  for (const note of moving) note.step = to;
  return updated;
}

export function setGate(notes, step, pitch, gate, length=steps) {
  checkStep(step, length);
  if (!Number.isInteger(pitch) || pitch < 0 || pitch > 127)
    throw new RangeError("Choose a MIDI pitch from 0 to 127.");
  if (!Number.isInteger(gate) || gate < 1 || gate > length)
    throw new RangeError(`Choose a gate from 1 to ${length} sixteenths.`);
  const updated = copyNotes(notes, length);
  const selected = updated.find(note => note.step === step && note.pitch === pitch);
  if (!selected) throw new Error(`Step ${step + 1} has no note at that pitch.`);
  if (selected.gate === gate) return notes;
  selected.gate = gate;
  return updated;
}
