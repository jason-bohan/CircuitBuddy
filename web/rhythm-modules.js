// SPDX-License-Identifier: MPL-2.0
// A read-only view of an already-open Arrhythmia 7474 module picker.
// Keep the wire format and placement rule in step with firmware/rhythm-modules.h.
// The picker status has no generation/nonce, so confirm the listing twice with
// status checks between/after them. Never enter the picker or open a card session.
const VERSION = [240, 0, 32, 41, 0, 112];
const PICKER = [240, 0, 32, 41, 0, 96, 6];
const rhythmName = p => /\bcircuit[\s_-]*rhythm\b/i.test(p?.name || "");
const normalized = name => name.trim().toLowerCase().replace(/\s+/g, " ")
  .replace(/\s+(?:midi\s+)?(?:in|out|input|output)$/, "");

export function chooseRhythmPair(access) {
  const ports = kind => [...access[kind].values()].filter(p => p.state === "connected" && rhythmName(p));
  const inputs = ports("inputs"), outputs = ports("outputs");
  if (inputs.length > 1 || outputs.length > 1) return {state: "ambiguous"};
  if (inputs.length !== 1 || outputs.length !== 1) return {state: "disconnected"};
  const [input] = inputs, [output] = outputs;
  if (normalized(input.name) !== normalized(output.name) ||
      (input.manufacturer && output.manufacturer && input.manufacturer !== output.manufacturer))
    return {state: "ambiguous"};
  return {state: "connected", input, output};
}

const hasPrefix = (data, prefix) => data?.at(-1) === 247 &&
  prefix.every((b, i) => data[i] === b) &&
  Array.from(data).slice(1, -1).every(b => Number.isInteger(b) && b >= 0 && b <= 127);
function number(name) {
  if (!/^\d{2}/.test(name)) return 0;
  const n = Number(name.slice(0, 2));
  return n >= 1 && n <= 32 ? n : 0;
}
function decodeName(data) {
  const bytes = Array.from(data.slice(9, 21)), end = bytes.indexOf(0);
  const length = end < 0 ? bytes.length : end;
  if (bytes.slice(0, length).some(b => b < 33 || b > 126) ||
      bytes.slice(length).some(b => b !== 0)) return null;
  const name = String.fromCharCode(...bytes.slice(0, length));
  // Match the FAT short-name check in tools/package_arrhythmia_modules.py.
  return /^[A-Za-z0-9!#$%&'()@^_`{}~-]{1,8}\.MOD$/.test(name) ? name : null;
}
function ordered(prev, name) {
  return !prev || Number(!!number(prev)) > Number(!!number(name)) ||
    (!!number(prev) === !!number(name) && prev < name);
}
function layout(names) {
  const pads = Array(32).fill(null), overflow = [];
  for (const name of names) {
    const pad = number(name);
    if (pad && !pads[pad - 1]) pads[pad - 1] = name;
    else overflow.push(name);
  }
  for (const name of overflow) pads[pads.indexOf(null)] = name;
  return pads;
}
function decodeStatus(data) {
  if (data[8] !== 4) return {state: "open-picker"};
  if (data[7] === 1 || data[7] === 3) return {state: "reading"};
  if (data[7] !== 2) return {state: "open-picker"};
  if (data[12] === 2) return {state: "no-card"};
  if (data[12] === 3) return {state: "no-folder"};
  if (![0, 1].includes(data[12]) || data[10] > 32) return {state: "read-error"};
  if (!data[10]) return {state: "empty"};
  return {state: "ready", count: data[10]};
}
const fail = state => Object.assign(new Error(state), {state});

// This uses only the three explicitly observational commands. Every read is
// tied to one pair, and port replacement or cancellation invalidates the
// entire snapshot. It does not assume that names from one pass still apply.
export async function readModuleMap(access, {signal, timeout = 900} = {}) {
  const pair = chooseRhythmPair(access);
  if (pair.state !== "connected") return {state: pair.state};
  const {input, output} = pair;
  const check = () => {
    if (signal?.aborted) throw fail("disconnected");
    const current = chooseRhythmPair(access);
    if (current.state !== "connected") throw fail(current.state);
    if (current.input !== input || current.output !== output) throw fail("disconnected");
  };
  function openPorts() {
    check();
    return new Promise((resolve, reject) => {
      const finish = error => {
        clearTimeout(timer);
        signal?.removeEventListener("abort", abort);
        error ? reject(error) : resolve();
      };
      function abort() { finish(fail("disconnected")); }
      const timer = setTimeout(() => finish(fail("read-error")), timeout);
      signal?.addEventListener("abort", abort, {once: true});
      Promise.resolve().then(() => {
        check();
        return Promise.all([input.open(), output.open()]);
      }).then(() => finish(), finish);
    });
  }
  function request(bytes, match) {
    check();
    return new Promise((resolve, reject) => {
      const done = (error, data) => {
        clearTimeout(timer);
        input.removeEventListener("midimessage", receive);
        signal?.removeEventListener("abort", abort);
        error ? reject(error) : resolve(data);
      };
      function abort() { done(fail("disconnected")); }
      function receive({data}) {
        try {
          check();
          if (match(data)) done(null, data);
        } catch (e) { done(e); }
      }
      const timer = setTimeout(() => done(fail("read-error")), timeout);
      input.addEventListener("midimessage", receive);
      signal?.addEventListener("abort", abort, {once: true});
      try { check(); output.send(bytes); }
      catch (e) { done(e); }
    });
  }
  async function status() {
    const data = await request([...PICKER, 127, 247], d => d?.length === 15 && hasPrefix(d, PICKER));
    return decodeStatus(data);
  }
  async function list(count) {
    const names = [];
    for (let i = 0; i < count; i++) {
      const data = await request([...PICKER, 3, i, 247],
        d => d?.length === 22 && hasPrefix(d, PICKER) && d[7] === 3 && d[8] === i);
      const name = decodeName(data);
      if (!name || !ordered(names.at(-1), name)) throw fail("read-error");
      names.push(name);
    }
    return names;
  }
  try {
    check();
    await openPorts();
    check();
    const version = await request([...VERSION, 247],
      d => d?.length === 19 && hasPrefix(d, VERSION) && d[16] === 64 && d[17] === 2);
    if (version[13] * 16384 + version[14] * 128 + version[15] !== 7474)
      return {state: "unsupported"};
    const first = await status();
    if (first.state !== "ready") return first;
    const names = await list(first.count);
    const middle = await status();
    if (middle.state !== "ready") return middle;
    if (middle.count !== first.count) return {state: "changed"};
    const confirmed = await list(first.count);
    if (names.some((name, i) => name !== confirmed[i])) return {state: "changed"};
    const end = await status();
    check();
    if (end.state !== "ready") return end;
    if (end.count !== first.count) return {state: "changed"};
    return {state: "ready", pads: layout(names)};
  } catch (error) {
    try { check(); } catch (e) { return {state: e.state}; }
    return {state: error.state || "read-error"};
  }
}
