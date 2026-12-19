import {test} from "node:test";
import assert from "node:assert/strict";

function createNode(tag) {
  return {
    tagName: tag,
    attributes: new Map(),
    children: [],
    textContent: "",
    setAttribute(name, value) { this.attributes.set(name, String(value)); },
    getAttribute(name) { return this.attributes.get(name) ?? null; },
    append(...nodes) { for (const node of nodes) this.children.push(node); },
    replaceChildren(...nodes) { this.children = nodes; },
  };
}

globalThis.document = {
  createElementNS(_namespace, tag) { return createNode(tag); },
};

const {menus} = await import("../../web/menus.js");
const {drawDisplay} = await import("../../web/display.js");

function walk(root) {
  const out = [root];
  for (const child of root.children) out.push(...walk(child));
  return out;
}

const nodesOf = (root, tag) => walk(root).filter(n => n.tagName === tag);
const attr = (node, name) => node.attributes.get(name);
const textsOf = root => nodesOf(root, "text").map(n => n.textContent);

function renderRings(extra = {}) {
  const svg = createNode("svg");
  drawDisplay(svg, {page: "engines", menuIndex: 4, ...extra}, menus.engines);
  assert.equal(attr(svg, "viewBox"), "0 0 240 240");
  for (const node of walk(svg)) {
    for (const [name, value] of node.attributes) {
      assert.ok(!/NaN/.test(value), `<${node.tagName}> ${name} must not contain NaN: ${value}`);
      assert.ok(!/undefined/.test(value), `<${node.tagName}> ${name} must not contain undefined: ${value}`);
    }
  }
  return svg;
}

function tailSpread(pathD, baselineY) {
  const coords = [...pathD.matchAll(/(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)/g)]
    .map(([, x, y]) => ({x: Number(x), y: Number(y)}));
  const late = coords.slice(Math.floor(coords.length / 2));
  return Math.max(...late.map(p => Math.abs(p.y - baselineY)));
}

test("Rings Modal renders flowing resonator ring and distinct geometry from Sympathetic", () => {
  const modal = renderRings({rings: {mode: "modal", damping: 32}});
  const sympathetic = renderRings({rings: {mode: "sympathetic", damping: 32}});

  assert.ok(textsOf(modal).includes("MODAL"));
  assert.ok(textsOf(modal).includes("K1 Mode"));
  assert.ok(textsOf(modal).includes("K2 Damping"));

  const modalStage = nodesOf(modal, "g").find(n => attr(n, "data-rings-mode") === "modal");
  assert.ok(modalStage, "modal stage group is present");
  const modalRing = nodesOf(modal, "path").find(n => attr(n, "data-rings-shape") === "modal-ring");
  assert.ok(modalRing, "modal flowing resonator ring path is present");
  const modalTail = nodesOf(modal, "path").find(n => attr(n, "data-rings-tail") === "modal");
  assert.ok(modalTail, "modal tail path is present");

  assert.equal(
    nodesOf(modal, "path").some(n => attr(n, "data-rings-second-response")),
    false,
    "Modal must not draw Sympathetic second response",
  );

  const sympRing = nodesOf(sympathetic, "path").find(n => attr(n, "data-rings-shape") === "sympathetic-weave");
  assert.ok(sympRing, "sympathetic angular weave path is present");
  assert.notEqual(attr(modalRing, "d"), attr(sympRing, "d"));
});

test("Rings Sympathetic renders angular weave and distinct second response", () => {
  const sympathetic = renderRings({ringsMode: 1, ringsDamping: 40});
  assert.ok(textsOf(sympathetic).includes("SYMPATHETIC"));

  const stage = nodesOf(sympathetic, "g").find(n => attr(n, "data-rings-mode") === "sympathetic");
  assert.ok(stage, "sympathetic stage group is present");

  const weave = nodesOf(sympathetic, "path").find(n => attr(n, "data-rings-shape") === "sympathetic-weave");
  const primaryTail = nodesOf(sympathetic, "path").find(n => attr(n, "data-rings-tail") === "sympathetic");
  const secondResp = nodesOf(sympathetic, "path").find(n => attr(n, "data-rings-second-response") === "sympathetic");

  assert.ok(weave, "angular weave path is present");
  assert.ok(primaryTail, "primary sympathetic tail is present");
  assert.ok(secondResp, "distinct second response is present");
  assert.notEqual(attr(primaryTail, "d"), attr(secondResp, "d"));
});

test("Damping is visible in the tail for both Modal and Sympathetic", () => {
  const modalOpen = renderRings({rings: {mode: "modal", damping: 10}});
  const modalDamped = renderRings({rings: {mode: "modal", damping: 118}});
  assert.ok(textsOf(modalOpen).includes("8%"));
  assert.ok(textsOf(modalDamped).includes("93%"));

  const modalOpenTail = nodesOf(modalOpen, "path").find(n => attr(n, "data-rings-tail") === "modal");
  const modalDampedTail = nodesOf(modalDamped, "path").find(n => attr(n, "data-rings-tail") === "modal");
  assert.ok(
    tailSpread(attr(modalDampedTail, "d"), 124) < tailSpread(attr(modalOpenTail, "d"), 124),
    "higher damping must visibly attenuate the Modal tail",
  );

  const sympOpen = renderRings({rings: {mode: "sympathetic", damping: 10}});
  const sympDamped = renderRings({rings: {mode: "sympathetic", damping: 118}});
  const sympOpenTail = nodesOf(sympOpen, "path").find(n => attr(n, "data-rings-tail") === "sympathetic");
  const sympDampedTail = nodesOf(sympDamped, "path").find(n => attr(n, "data-rings-tail") === "sympathetic");
  assert.ok(
    tailSpread(attr(sympDampedTail, "d"), 104) < tailSpread(attr(sympOpenTail, "d"), 104),
    "higher damping must visibly attenuate the Sympathetic primary tail",
  );
  const sympOpenSecond = nodesOf(sympOpen, "path").find(n => attr(n, "data-rings-second-response") === "sympathetic");
  const sympDampedSecond = nodesOf(sympDamped, "path").find(n => attr(n, "data-rings-second-response") === "sympathetic");
  assert.ok(
    tailSpread(attr(sympDampedSecond, "d"), 146) < tailSpread(attr(sympOpenSecond, "d"), 146),
    "higher damping must visibly attenuate the Sympathetic second response tail",
  );
});

test("Rings piano roll view remains intact when ringsRoll is present", () => {
  const roll = renderRings({
    ringsCursor: 2,
    ringsRoll: {length: 16, notes: [{step: 2, pitch: 65, gate: 3}]},
  });
  assert.ok(textsOf(roll).includes("Rings piano roll"));
  assert.ok(nodesOf(roll, "rect").some(n => attr(n, "data-pitch") === "65" && attr(n, "data-gate") === "3"));
});
