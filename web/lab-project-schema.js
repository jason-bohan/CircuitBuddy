// Simulator project defaults and save-format upgrades, shared by web/lab.js.
// Import-free so it can be unit tested under Node (tests/rhythm/lab-project-schema.mjs).

/** Tempo of a fresh simulator project; matches the #tempo input's initial value in index.html. */
export const DEFAULT_TEMPO = 112;
/** Slowest and fastest tempo a project may save or load. */
export const MIN_TEMPO = 40, MAX_TEMPO = 240;
/** Steps kept per lane in a version 3 project (the longest stock pattern). */
export const STEPS_PER_LANE = 64;
/** Drum lanes in every project. */
export const LANE_COUNT = 8;
/** Pattern length of a fresh project, in steps. */
export const DEFAULT_PATTERN_LENGTH = 16;
/** Newest project format written by Save. */
export const PROJECT_VERSION = 3;

/** True when value is an integer within lo..hi inclusive. */
export const isIntInRange = (value, lo, hi) => Number.isInteger(value) && value >= lo && value <= hi;

/** Rounds and clamps a tempo field, falling back to DEFAULT_TEMPO when it isn't a number. */
export function normalizeTempo(value) {
  const bpm = Math.round(Number(value) || DEFAULT_TEMPO);
  return Math.max(MIN_TEMPO, Math.min(MAX_TEMPO, bpm));
}

/** An empty step: off, default velocity, single hit. */
export const blankStep = () => ({on: false, velocity: 96, repeats: 1});

/** Every step of an empty version 3 project, lane-major with STEPS_PER_LANE per lane. */
export const blankSteps = () => Array.from({length: LANE_COUNT * STEPS_PER_LANE}, blankStep);

/**
 * The eight tracks of an empty project.
 * @param {number[]} macroDefaults the eight default macro values
 * @param {string[]} laneColours one #rrggbb colour per lane
 */
export const blankTracks = (macroDefaults, laneColours) =>
  laneColours.slice(0, LANE_COUNT).map((color, lane) => ({macro: [...macroDefaults], mute: false, color, sound: lane}));

/**
 * Upgrades a parsed version 1 or 2 project to version 3 in place and returns it.
 * Version 1 kept 4 lanes × 8 steps; version 2 kept 8 lanes × 16 steps.
 * A project that is already version 3, or whose steps don't pass validSteps,
 * is returned unchanged so the caller's own version 3 check refuses it.
 * @param {object} project parsed project JSON
 * @param {{validSteps:(steps:unknown,count:number)=>boolean, macroDefaults:number[], laneColours:string[]}} schema
 */
export function migrateProject(project, {validSteps, macroDefaults, laneColours}) {
  if (project.version === 1 && validSteps(project.steps, 32)) {
    const v1Steps = project.steps;
    project.steps = Array.from({length: 128}, (_, index) => {
      const lane = index >> 4, step = index % 16;
      return lane < 4 && step < 8 ? v1Steps[lane * 8 + step] : blankStep();
    });
    project.tracks = laneColours.slice(0, LANE_COUNT).map(() => ({macro: [...macroDefaults], mute: false}));
    project.version = 2;
  }
  if (project.version === 2 && validSteps(project.steps, 128)) {
    const v2Steps = project.steps;
    project.steps = Array.from({length: LANE_COUNT * STEPS_PER_LANE}, (_, index) => {
      const lane = Math.floor(index / STEPS_PER_LANE), step = index % STEPS_PER_LANE;
      return step < 16 ? v2Steps[lane * 16 + step] : blankStep();
    });
    project.tracks = project.tracks.map((track, lane) => ({...track, color: laneColours[lane], sound: lane}));
    project.patternLength = DEFAULT_PATTERN_LENGTH;
    project.version = PROJECT_VERSION;
  }
  return project;
}
