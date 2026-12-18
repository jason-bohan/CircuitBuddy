// Supported FM-1 insert effects rack. Only effects with a real browser audio
// route belong here: Dry (direct), Juno chorus (web/chorus.js), and Tape FX
// (web/tape-dsp.js / web/tape-worklet.js).

export const fxRackEffects = Object.freeze([
  Object.freeze({ id: "dry", label: "Dry", kind: "Direct", controls: Object.freeze(["mix"]) }),
  Object.freeze({ id: "chorus", label: "Juno chorus", kind: "Stereo chorus", controls: Object.freeze(["mode", "tone", "mix"]) }),
  Object.freeze({ id: "tape", label: "Tape FX", kind: "Stereo tape", controls: Object.freeze(["drive", "wow", "flutter", "mix"]) }),
]);

const byId = new Map(fxRackEffects.map((e) => [e.id, e]));
const paramRanges = Object.freeze({
  dry: Object.freeze({}),
  chorus: Object.freeze({ mode: [0, 2], tone: [0, 127], mix: [0, 100] }),
  tape: Object.freeze({ drive: [0, 100], wow: [0, 100], flutter: [0, 100], mix: [0, 100] }),
});
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, Math.round(Number(v) || 0)));
const isPlainObject = (v) => Boolean(v) && typeof v === "object" && !Array.isArray(v);
const isIntInRange = (v, lo, hi) => Number.isInteger(v) && v >= lo && v <= hi;

export class FxRack {
  constructor(initial = {}) {
    this.effect = "dry";
    this.bypass = false;
    this.mix = 100;
    this.activeControl = "mix";
    this.chorus = { mode: 0, tone: 70 };
    this.tape = { drive: 34, wow: 29, flutter: 15 };
    if (initial.chorus) {
      if (initial.chorus.mode !== undefined) this.chorus.mode = clamp(initial.chorus.mode, 0, 2);
      if (initial.chorus.tone !== undefined) this.chorus.tone = clamp(initial.chorus.tone, 0, 127);
    }
    if (initial.tape) {
      for (const key of ["drive", "wow", "flutter"]) {
        if (initial.tape[key] !== undefined) this.tape[key] = clamp(initial.tape[key], 0, 100);
      }
    }
    if (initial.mix !== undefined) this.mix = clamp(initial.mix, 0, 100);
    if (initial.effect !== undefined) this.select(initial.effect);
    if (initial.bypass !== undefined) this.setBypass(initial.bypass);
  }

  select(id) {
    const spec = byId.get(id);
    if (!spec) throw new Error(`Unsupported FX rack effect: ${id}`);
    this.effect = id;
    if (!spec.controls.includes(this.activeControl)) {
      this.activeControl = spec.controls[0];
    }
    return this.audioSettings();
  }

  setBypass(bypass) {
    this.bypass = Boolean(bypass);
    return this.audioSettings();
  }

  setMix(mix) {
    this.mix = clamp(mix, 0, 100);
    return this.audioSettings();
  }

  setParam(name, value) {
    if (name === "mix") {
      this.setMix(value);
      this.activeControl = "mix";
      return this.audioSettings();
    }
    if (this.effect === "chorus") {
      if (name === "mode") this.chorus.mode = clamp(value, 0, 2);
      else if (name === "tone") this.chorus.tone = clamp(value, 0, 127);
      else throw new Error(`Unknown chorus parameter: ${name}`);
      this.activeControl = name;
      return this.audioSettings();
    }
    if (this.effect === "tape") {
      if (name === "drive" || name === "wow" || name === "flutter") {
        this.tape[name] = clamp(value, 0, 100);
        this.activeControl = name;
        return this.audioSettings();
      }
      throw new Error(`Unknown tape parameter: ${name}`);
    }
    throw new Error(`Dry route has no ${name} parameter`);
  }

  focusControl(name) {
    const spec = byId.get(this.effect);
    if (!spec.controls.includes(name)) return this.activeControl;
    this.activeControl = name;
    return this.activeControl;
  }

  cycleControl(delta = 1) {
    const controls = byId.get(this.effect).controls;
    const idx = Math.max(0, controls.indexOf(this.activeControl));
    const next = (idx + delta + controls.length * 4) % controls.length;
    this.activeControl = controls[next];
    return this.activeControl;
  }

  returnToDry() {
    this.effect = "dry";
    this.bypass = false;
    this.activeControl = "mix";
    return this.audioSettings();
  }

  static isLockableParam(effect, param) {
    const ranges = paramRanges[effect];
    return Boolean(ranges && Object.hasOwn(ranges, param));
  }

  static clampParam(effect, param, value) {
    const ranges = paramRanges[effect];
    if (!ranges) throw new Error(`Effect ${effect} does not support parameter locks`);
    const bounds = ranges[param];
    if (!bounds) throw new Error(`Unknown ${effect} parameter: ${param}`);
    const num = Number(value);
    if (!Number.isFinite(num)) throw new Error(`Invalid value for ${effect}.${param}`);
    return clamp(num, bounds[0], bounds[1]);
  }

  static fromSnapshot(raw) {
    if (!isPlainObject(raw)) throw new Error("Invalid FX rack snapshot");
    const spec = byId.get(raw.effect);
    if (!spec) throw new Error(`Unsupported FX rack effect: ${raw.effect}`);
    if (raw.bypass !== undefined && typeof raw.bypass !== "boolean") {
      throw new Error("Invalid FX rack bypass flag");
    }
    if (raw.mix !== undefined && !isIntInRange(raw.mix, 0, 100)) {
      throw new Error("Invalid FX rack mix");
    }
    if (raw.chorus !== undefined) {
      if (!isPlainObject(raw.chorus) ||
          (raw.chorus.mode !== undefined && !isIntInRange(raw.chorus.mode, 0, 2)) ||
          (raw.chorus.tone !== undefined && !isIntInRange(raw.chorus.tone, 0, 127))) {
        throw new Error("Invalid FX rack chorus settings");
      }
    }
    if (raw.tape !== undefined) {
      if (!isPlainObject(raw.tape) ||
          ["drive", "wow", "flutter"].some((k) => raw.tape[k] !== undefined && !isIntInRange(raw.tape[k], 0, 100))) {
        throw new Error("Invalid FX rack tape settings");
      }
    }
    const rack = new FxRack({
      effect: raw.effect,
      bypass: raw.bypass ?? false,
      mix: raw.mix ?? 100,
      chorus: raw.chorus,
      tape: raw.tape,
    });
    if (raw.activeControl !== undefined) {
      if (!spec.controls.includes(raw.activeControl)) {
        throw new Error(`Invalid FX rack active control: ${raw.activeControl}`);
      }
      rack.activeControl = raw.activeControl;
    }
    return rack;
  }

  snapshot() {
    return {
      effect: this.effect,
      bypass: this.bypass,
      mix: this.mix,
      activeControl: this.activeControl,
      chorus: { ...this.chorus },
      tape: { ...this.tape },
    };
  }

  isDry() {
    return this.effect === "dry" || this.bypass || this.mix === 0;
  }

  effectiveParams(overrides = null) {
    const hasOverrides = isPlainObject(overrides);
    const mix = hasOverrides && overrides.mix !== undefined && this.effect !== "dry"
      ? clamp(overrides.mix, 0, 100)
      : this.mix;
    const chorus = {
      mode: hasOverrides && this.effect === "chorus" && overrides.mode !== undefined
        ? clamp(overrides.mode, 0, 2)
        : this.chorus.mode,
      tone: hasOverrides && this.effect === "chorus" && overrides.tone !== undefined
        ? clamp(overrides.tone, 0, 127)
        : this.chorus.tone,
    };
    const tape = {
      drive: hasOverrides && this.effect === "tape" && overrides.drive !== undefined
        ? clamp(overrides.drive, 0, 100)
        : this.tape.drive,
      wow: hasOverrides && this.effect === "tape" && overrides.wow !== undefined
        ? clamp(overrides.wow, 0, 100)
        : this.tape.wow,
      flutter: hasOverrides && this.effect === "tape" && overrides.flutter !== undefined
        ? clamp(overrides.flutter, 0, 100)
        : this.tape.flutter,
    };
    return { mix, chorus, tape };
  }

  audioSettings(overrides = null) {
    const { mix, chorus, tape } = this.effectiveParams(overrides);
    const dry = this.effect === "dry" || this.bypass || mix === 0;
    const chorusActive = this.effect === "chorus" && !this.bypass && mix > 0;
    const tapeActive = this.effect === "tape" && !this.bypass && mix > 0;
    return {
      isDry: dry,
      chorus: {
        on: chorusActive,
        mode: chorus.mode,
        tone: chorus.tone,
        mix: chorusActive ? mix : 0,
      },
      tape: {
        drive: tape.drive / 100,
        wow: tape.wow / 100,
        flutter: tape.flutter / 100,
        mix: tapeActive ? mix / 100 : 0,
      },
    };
  }

  compactView() {
    const spec = byId.get(this.effect);
    const status = this.effect === "dry" ? "DRY" : this.bypass ? "BYPASS" : this.mix === 0 ? "DRY 0%" : "ACTIVE";
    let controlLabel = "Dry/Wet";
    let controlValue = `${this.mix}%`;
    let controlNorm = Math.round(this.mix * 127 / 100);
    if (this.effect === "chorus") {
      if (this.activeControl === "mode") {
        controlLabel = "Mode";
        controlValue = ["I", "II", "I+II"][this.chorus.mode];
        controlNorm = this.chorus.mode * 42;
      } else if (this.activeControl === "tone") {
        controlLabel = "Tone";
        controlValue = String(this.chorus.tone);
        controlNorm = this.chorus.tone;
      }
    } else if (this.effect === "tape" && this.activeControl !== "mix") {
      controlLabel = this.activeControl[0].toUpperCase() + this.activeControl.slice(1);
      controlValue = `${this.tape[this.activeControl]}%`;
      controlNorm = Math.round(this.tape[this.activeControl] * 127 / 100);
    }
    return {
      effect: this.effect,
      label: spec.label,
      kind: spec.kind,
      bypass: this.bypass,
      isDry: this.isDry(),
      mix: this.mix,
      status,
      activeControl: this.activeControl,
      controlLabel,
      controlValue,
      controlNorm,
      chorus: { ...this.chorus },
      tape: { ...this.tape },
    };
  }

  extendedView() {
    const spec = byId.get(this.effect);
    const node = this.effect === "dry"
      ? "Dry"
      : this.bypass
        ? `${spec.label} [Bypassed]`
        : `${spec.label} (${this.mix}% wet)`;
    return {
      route: `FM-1 -> ${node} -> Rhythm`,
      effect: this.effect,
      label: spec.label,
      bypass: this.bypass,
      isDry: this.isDry(),
      mix: this.mix,
      activeControl: this.activeControl,
      chorus: { ...this.chorus },
      tape: { ...this.tape },
      supportedEffects: fxRackEffects.map((e) => ({ id: e.id, label: e.label })),
    };
  }
}
