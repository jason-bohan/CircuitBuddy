// Plain-node tests for local FM-1 ARP vs hosted Rhythm ARP and unavailable
// engine/insert/knob labeling across web/display.js and web/fm1.js.
import assert from "node:assert/strict";
import test from "node:test";
import {readFileSync} from "node:fs";

function makeNode(tag) {
  const attrs = new Map();
  const classes = new Set();
  const listeners = new Map();
  const node = {
    tagName: tag,
    attributes: attrs,
    children: [],
    textContent: "",
    style: {},
    classList: {
      toggle(name, force) {
        if (force === undefined) classes.has(name) ? classes.delete(name) : classes.add(name);
        else if (force) classes.add(name);
        else classes.delete(name);
      },
      add(name) { classes.add(name); },
      remove(name) { classes.delete(name); },
      contains(name) { return classes.has(name); },
    },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.get(k) ?? null; },
    removeAttribute(k) { attrs.delete(k); },
    hasAttribute(k) { return attrs.has(k); },
    append(...nodes) { this.children.push(...nodes); },
    appendChild(node) { this.children.push(node); return node; },
    replaceChildren(...nodes) { this.children = nodes; },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    closest() { return null; },
  };
  return node;
}

function walk(root, out = []) {
  out.push(root);
  for (const child of root.children) walk(child, out);
  return out;
}
const textsOf = (root) => walk(root).filter((n) => n.tagName === "text").map((n) => n.textContent);

const elementsById = new Map([
  ["midiSetup", makeNode("a")],
  ["panel", makeNode("div")],
  ["typingHelp", makeNode("p")],
  ["help", makeNode("p")],
]);
elementsById.get("midiSetup").closest = () => makeNode("p");

const windowListeners = new Map();
globalThis.document = {
  body: makeNode("body"),
  head: { prepend() {} },
  hidden: false,
  createElementNS(_ns, tag) { return makeNode(tag); },
  createElement(tag) { return makeNode(tag); },
  getElementById(id) { return elementsById.get(id) ?? null; },
  addEventListener() {},
};
globalThis.location = {origin: "http://127.0.0.1:8000"};
globalThis.parent = {postMessage() {}, closed: false};
globalThis.window = {
  addEventListener(type, fn) {
    if (!windowListeners.has(type)) windowListeners.set(type, []);
    windowListeners.get(type).push(fn);
  },
};

const {menus} = await import("../../web/menus.js");
const {drawDisplay} = await import("../../web/display.js");
await import("../../web/fm1.js");

const dispatchState = (state) => {
  for (const fn of windowListeners.get("message") ?? []) {
    fn({
      origin: globalThis.location.origin,
      source: globalThis.parent,
      data: {app: "CircuitBuddy", type: "state", ...state},
    });
  }
};

const panelRoot = elementsById.get("panel");
const findKnob = (baseLabel) => walk(panelRoot).find((n) =>
  n.tagName === "g" && n.getAttribute("tabindex") === "0" &&
  n.getAttribute("aria-label")?.startsWith(baseLabel));

test("local FM-1 ARP display excludes hosted-only options and marks K2-K4 N/A", () => {
  const svg = makeNode("svg");
  drawDisplay(svg, {page: "arp", arpName: "Up"});
  const texts = textsOf(svg);
  assert.ok(texts.includes("FM-1 · LOCAL ARP"));
  assert.ok(texts.includes("1/16 FIXED"));
  assert.ok(texts.includes("72%"));
  assert.ok(texts.includes("K1 Mode"));
  assert.ok(texts.includes("K2–K4 N/A"));
  for (const hostedOnly of ["Random", "RANDOM", "As played", "1/16T", "Octaves", "Latch"]) {
    assert.ok(!texts.includes(hostedOnly), `local ARP must not show hosted-only ${hostedOnly}`);
  }
});

test("unavailable preview engines and inserts are labeled Unavailable on the LCD", () => {
  for (const [page, menu, index, expectedSub] of [
    ["engines", menus.engines, 1, "FM · Unavailable"],
    ["engines", menus.engines, 2, "Subtractive · Unavailable"],
    ["inserts", menus.inserts, 0, "Reverb preview · Unavailable"],
  ]) {
    const svg = makeNode("svg");
    drawDisplay(svg, {page, menuIndex: index, scan: 0, chorus: {mode: 0, tone: 64, on: false}}, menu);
    const texts = textsOf(svg);
    assert.ok(texts.includes(expectedSub), `expected ${expectedSub} in ${texts.join(", ")}`);
    assert.ok(texts.includes("UNAVAILABLE · PREVIEW ONLY"));
  }
});

test("FM-1 panel labels and disables unavailable knobs per page/engine", () => {
  // Capture knob <g> elements by their initial aria-labels before state updates mutate them.
  const k1 = findKnob("velocity");
  const k2 = findKnob("repeats");
  const k3 = findKnob("insert");
  const k4 = findKnob("noteVelocity");
  const presets = findKnob("Presets");
  assert.ok(k1 && k2 && k3 && k4 && presets);

  // Local ARP: K1 active ("velocity"), K2/K3/K4/Presets disabled and labeled unavailable.
  dispatchState({page: "arp", arpName: "Off", midi: false, playing: false});
  assert.equal(k1.getAttribute("aria-label"), "velocity");
  assert.equal(k1.getAttribute("aria-disabled"), null);
  assert.equal(k2.getAttribute("aria-label"), "Knob 2 (unavailable)");
  assert.equal(k2.getAttribute("aria-disabled"), "true");
  assert.equal(k3.getAttribute("aria-label"), "Knob 3 (unavailable)");
  assert.equal(k3.getAttribute("aria-disabled"), "true");
  assert.equal(k4.getAttribute("aria-label"), "Knob 4 (unavailable)");
  assert.equal(k4.getAttribute("aria-disabled"), "true");
  assert.equal(presets.getAttribute("aria-label"), "Presets (unavailable)");
  assert.equal(presets.getAttribute("aria-disabled"), "true");

  // WTS Home: K1 unavailable, K2 Scan active.
  dispatchState({page: "engines", menuIndex: 0, scan: 48, midi: false, playing: false});
  assert.equal(k1.getAttribute("aria-label"), "Knob 1 (unavailable)");
  assert.equal(k1.getAttribute("aria-disabled"), "true");
  assert.equal(k2.getAttribute("aria-label"), "K2 Scan");
  assert.equal(k2.getAttribute("aria-disabled"), null);

  // Unavailable engines (Rayon=1, Knit=2): K1-K4 unavailable.
  for (const idx of [1, 2]) {
    dispatchState({page: "engines", menuIndex: idx, scan: 0, midi: false, playing: false});
    assert.equal(k1.getAttribute("aria-disabled"), "true");
    assert.equal(k2.getAttribute("aria-disabled"), "true");
    assert.equal(k3.getAttribute("aria-disabled"), "true");
  }

  // Juno chorus insert: K1-K3 active; Rackverb insert: K1-K3 unavailable.
  dispatchState({page: "inserts", menuIndex: 1, chorus: {mode: 0, tone: 64, on: true}, midi: false, playing: false});
  assert.equal(k1.getAttribute("aria-label"), "K1 Mode");
  assert.equal(k1.getAttribute("aria-disabled"), null);
  assert.equal(k2.getAttribute("aria-label"), "K2 Tone");
  assert.equal(k3.getAttribute("aria-label"), "K3 Insert");
  assert.equal(k3.getAttribute("aria-disabled"), null);

  dispatchState({page: "inserts", menuIndex: 0, chorus: {mode: 0, tone: 64, on: true}, midi: false, playing: false});
  assert.equal(k1.getAttribute("aria-label"), "Knob 1 (unavailable)");
  assert.equal(k1.getAttribute("aria-disabled"), "true");
  assert.equal(k2.getAttribute("aria-label"), "Knob 2 (unavailable)");
  assert.equal(k2.getAttribute("aria-disabled"), "true");
  assert.equal(k3.getAttribute("aria-label"), "Knob 3 (unavailable)");
  assert.equal(k3.getAttribute("aria-disabled"), "true");
});

test("web/lab.js labels local ARP and unavailable engines instead of silently substituting WTS", () => {
  const labSrc = readFileSync(new URL("../../web/lab.js", import.meta.url), "utf8");
  assert.match(labSrc, /FM-1 · Local Arpeggiator/);
  assert.match(labSrc, /Hosted Rhythm ARP options \(Random, lengths\) are unavailable on local FM-1/);
  assert.match(labSrc, /isUnavailableItem\(editPage,name\)\?name\+" \(Unavailable\)":name/);
  assert.match(labSrc, /if\(\["Rayon","Knit"\]\.includes\(name\)\)\{choices\.engines=index;msg\(name\+" is unavailable \(design preview only\)"\);render\(\);return;\}/);
});
