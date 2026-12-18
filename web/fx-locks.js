import { FxRack } from "./fx-rack.js";

export const FX_LOCK_TRACKS = 8;
export const FX_LOCK_STEPS = 64;

const isPlainObject = (v) => Boolean(v) && typeof v === "object" && !Array.isArray(v);
const isIntInRange = (v, lo, hi) => Number.isInteger(v) && v >= lo && v <= hi;

function assertStepCoord(track, step) {
  if (!isIntInRange(track, 0, FX_LOCK_TRACKS - 1)) {
    throw new Error(`Invalid FX lock track: ${track}`);
  }
  if (!isIntInRange(step, 0, FX_LOCK_STEPS - 1)) {
    throw new Error(`Invalid FX lock step: ${step}`);
  }
}

const keyOf = (track, step) => `${track}:${step}`;

/**
 * Per-(track, step) parameter locks for supported FxRack insert effects.
 * Base FxRack settings stay separate from per-step locks.
 */
export class FxLockStore {
  constructor() {
    this.entries = new Map();
  }

  get size() {
    return this.entries.size;
  }

  setLock(track, step, effect, param, value) {
    assertStepCoord(track, step);
    if (!FxRack.isLockableParam(effect, param)) {
      throw new Error(`Unsupported FX lock parameter: ${effect}.${param}`);
    }
    const clamped = FxRack.clampParam(effect, param, value);
    const key = keyOf(track, step);
    let byEffect = this.entries.get(key);
    if (!byEffect) {
      byEffect = {};
      this.entries.set(key, byEffect);
    }
    if (!byEffect[effect]) byEffect[effect] = {};
    byEffect[effect][param] = clamped;
    return clamped;
  }

  getLocks(track, step, effect = null) {
    assertStepCoord(track, step);
    const byEffect = this.entries.get(keyOf(track, step));
    if (!byEffect) return {};
    if (effect !== null) {
      return byEffect[effect] ? { ...byEffect[effect] } : {};
    }
    const copy = {};
    for (const [fxId, params] of Object.entries(byEffect)) {
      copy[fxId] = { ...params };
    }
    return copy;
  }

  hasLock(track, step, effect = null, param = null) {
    assertStepCoord(track, step);
    const byEffect = this.entries.get(keyOf(track, step));
    if (!byEffect) return false;
    if (effect === null) return Object.keys(byEffect).length > 0;
    const params = byEffect[effect];
    if (!params) return false;
    return param === null ? Object.keys(params).length > 0 : Object.hasOwn(params, param);
  }

  hasAny(effect = null) {
    if (effect === null) return this.entries.size > 0;
    for (const byEffect of this.entries.values()) {
      if (byEffect[effect] && Object.keys(byEffect[effect]).length > 0) return true;
    }
    return false;
  }

  clearLock(track, step, effect = null, param = null) {
    assertStepCoord(track, step);
    const key = keyOf(track, step);
    const byEffect = this.entries.get(key);
    if (!byEffect) return false;
    if (effect === null) {
      return this.entries.delete(key);
    }
    const params = byEffect[effect];
    if (!params) return false;
    let removed = false;
    if (param === null) {
      delete byEffect[effect];
      removed = true;
    } else if (Object.hasOwn(params, param)) {
      delete params[param];
      removed = true;
      if (Object.keys(params).length === 0) delete byEffect[effect];
    }
    if (Object.keys(byEffect).length === 0) {
      this.entries.delete(key);
    }
    return removed;
  }

  resolveStepSettings(rack, track, step) {
    const locks = this.getLocks(track, step, rack.effect);
    return rack.audioSettings(Object.keys(locks).length ? locks : null);
  }

  resolveStepParams(rack, track, step) {
    const locks = this.getLocks(track, step, rack.effect);
    const locked = Object.keys(locks).length > 0;
    return {
      effect: rack.effect,
      locked,
      locks,
      ...rack.effectiveParams(locked ? locks : null),
    };
  }

  snapshot() {
    const rows = [];
    for (const [key, byEffect] of this.entries) {
      const [trackStr, stepStr] = key.split(":");
      const track = Number(trackStr);
      const step = Number(stepStr);
      for (const [effect, params] of Object.entries(byEffect)) {
        if (Object.keys(params).length > 0) {
          rows.push({ track, step, effect, params: { ...params } });
        }
      }
    }
    rows.sort((a, b) => a.track - b.track || a.step - b.step || a.effect.localeCompare(b.effect));
    return rows;
  }

  static load(raw) {
    const store = new FxLockStore();
    if (raw === undefined || raw === null) return store;
    if (!Array.isArray(raw)) throw new Error("Invalid FX locks");
    for (const item of raw) {
      if (!isPlainObject(item) || !isPlainObject(item.params)) {
        throw new Error("Invalid FX lock entry");
      }
      assertStepCoord(item.track, item.step);
      const keys = Object.keys(item.params);
      if (keys.length === 0) throw new Error("Empty FX lock entry");
      for (const param of keys) {
        const value = item.params[param];
        if (!Number.isInteger(value)) {
          throw new Error(`Invalid FX lock value for ${item.effect}.${param}`);
        }
        const clamped = FxRack.clampParam(item.effect, param, value);
        if (clamped !== value) {
          throw new Error(`Out-of-range FX lock value for ${item.effect}.${param}: ${value}`);
        }
        store.setLock(item.track, item.step, item.effect, param, value);
      }
    }
    return store;
  }
}

/**
 * Coordinates holding a single step to lock a supported FX rack parameter
 * without mutating the base FxRack route.
 */
export class FxLockSession {
  constructor(store = new FxLockStore()) {
    this.store = store;
    this.held = null;
  }

  holdStep(track, step) {
    assertStepCoord(track, step);
    this.held = { track, step };
    return this.held;
  }

  releaseStep() {
    const prev = this.held;
    this.held = null;
    return prev;
  }

  editParam(rack, param, value) {
    if (this.held) {
      const lockedValue = this.store.setLock(this.held.track, this.held.step, rack.effect, param, value);
      return {
        locked: true,
        track: this.held.track,
        step: this.held.step,
        effect: rack.effect,
        param,
        value: lockedValue,
      };
    }
    rack.setParam(param, value);
    return {
      locked: false,
      effect: rack.effect,
      param,
      value: param === "mix" ? rack.mix : rack[rack.effect]?.[param],
    };
  }

  clearHeldLock(rack, param = null) {
    if (!this.held) return false;
    return this.store.clearLock(this.held.track, this.held.step, rack.effect, param);
  }
}

export function serializeFxSong(rack, store) {
  return {
    fxRack: rack.snapshot(),
    ...(store?.size ? { fxLocks: store.snapshot() } : {}),
  };
}

export function restoreFxSong(data) {
  const fxRack = data?.fxRack === undefined ? new FxRack() : FxRack.fromSnapshot(data.fxRack);
  const fxLocks = FxLockStore.load(data?.fxLocks);
  return { fxRack, fxLocks };
}
