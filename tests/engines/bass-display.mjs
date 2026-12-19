import assert from "node:assert/strict";
import test from "node:test";
import {readFileSync} from "node:fs";

function makeNode(tag) {
  const attrs = {};
  const children = [];
  return {
    tag,
    attrs,
    children,
    textContent: "",
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return attrs[k]; },
    append(...nodes) { children.push(...nodes); },
    replaceChildren(...nodes) { children.length = 0; children.push(...nodes); },
  };
}

function walk(node, out = []) {
  out.push(node);
  for (const child of node.children) walk(child, out);
  return out;
}

globalThis.document = {
  createElementNS(_ns, tag) { return makeNode(tag); },
};

const {drawDisplay} = await import("../../web/display.js");

test("Bass display pairs K1 Cutoff knee with K2 Resonance peak and defaults legacy resonance to 38", () => {
  const svg = makeNode("svg");
  drawDisplay(svg, {page: "engines", bassCutoff: 100, bassResonance: 127}, {items: [["WTS"]]});
  const nodes = walk(svg);
  const knee = nodes.find(n => n.attrs["data-bass-knee"] !== undefined);
  assert.ok(knee, "data-bass-knee marker exists");
  assert.ok(Math.abs(Number(knee.attrs.cx) - (26 + 178 * 100 / 127)) < 0.01);
  assert.equal(Number(knee.attrs.cy), 89 - Math.round(127 * 14 / 100));
  const texts = nodes.filter(n => n.tag === "text").map(n => n.textContent);
  assert.ok(texts.includes("K1 Cutoff"));
  assert.ok(texts.includes("K2 Resonance"));
  assert.ok(texts.includes(100));
  assert.ok(texts.includes(127));

  drawDisplay(svg, {page: "engines", bassCutoff: 62}, {items: [["WTS"]]});
  const legacyNodes = walk(svg);
  const legacyKnee = legacyNodes.find(n => n.attrs["data-bass-knee"] !== undefined);
  assert.equal(Number(legacyKnee.attrs.cy), 89 - Math.round(38 * 14 / 100));
  const legacyTexts = legacyNodes.filter(n => n.tag === "text").map(n => n.textContent);
  assert.ok(legacyTexts.includes(38), "legacy cutoff-only view defaults K2 Resonance to 38");
});

test("Bass worklet and audio wrapper wire setResonance and reject out-of-range values", async () => {
  const workletSrc = readFileSync(new URL("../../web/bass-worklet.js", import.meta.url), "utf8");
  assert.match(workletSrc, /case "resonance":\s*this\.dsp\.bass_web_set_resonance\(e\.resonance\)/);

  const messages = [];
  globalThis.AudioWorkletNode = class {
    constructor() {
      this.port = {
        onmessage: null,
        postMessage: msg => messages.push(msg),
        close() {},
      };
    }
    connect() { queueMicrotask(() => this.port.onmessage?.({data: {ready: true}})); }
    disconnect() {}
  };
  globalThis.fetch = async () => ({ok: true, arrayBuffer: async () => new ArrayBuffer(0)});
  WebAssembly.compile = async () => ({});

  const {createBassAudio} = await import("../../web/bass-audio.js");
  const bass = await createBassAudio({sampleRate: 48000, currentTime: 0, audioWorklet: {addModule: async () => {}}}, {});
  bass.setResonance(95, 0.25);
  assert.deepEqual(messages.at(-1), {op: "resonance", at: 12000, resonance: 95});
  assert.throws(() => bass.setResonance(-1, 0), RangeError);
  assert.throws(() => bass.setResonance(128, 0), RangeError);
  bass.dispose();
});
