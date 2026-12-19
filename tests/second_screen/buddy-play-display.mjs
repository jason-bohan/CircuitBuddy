import assert from "node:assert/strict";
import test from "node:test";

// Minimal SVG DOM for drawBuddyPlay (parse attributes/tags from innerHTML and
// support querySelector / querySelectorAll / dataset / style / toggleAttribute).
function parseAttrs(raw) {
  const attributes = new Map();
  const dataset = {};
  for (const [, name, value] of raw.matchAll(/([a-zA-Z0-9:-]+)="([^"]*)"/g)) {
    attributes.set(name, value);
    if (name.startsWith("data-")) {
      const camel = name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      dataset[camel] = value;
    }
  }
  return { attributes, dataset };
}

function createNode(tag, rawAttrs = "") {
  const { attributes, dataset } = parseAttrs(rawAttrs);
  return {
    tagName: tag.toLowerCase(),
    attributes,
    dataset,
    style: {},
    children: [],
    textContent: "",
    parentNode: null,
    get firstElementChild() { return this.children[0] ?? null; },
    setAttribute(name, value) {
      const s = String(value);
      this.attributes.set(name, s);
      if (name.startsWith("data-")) {
        const camel = name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
        this.dataset[camel] = s;
      }
    },
    getAttribute(name) { return this.attributes.get(name) ?? null; },
    hasAttribute(name) { return this.attributes.has(name); },
    toggleAttribute(name, force) {
      const on = force === undefined ? !this.attributes.has(name) : Boolean(force);
      if (on) this.attributes.set(name, "");
      else this.attributes.delete(name);
      return on;
    },
    removeAttribute(name) {
      this.attributes.delete(name);
      if (name.startsWith("data-")) {
        const camel = name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
        delete this.dataset[camel];
      }
    },
    remove() {
      if (!this.parentNode) return;
      this.parentNode.children = this.parentNode.children.filter(c => c !== this);
      this.parentNode = null;
    },
    append(...nodes) {
      for (const node of nodes) {
        node.parentNode = this;
        this.children.push(node);
      }
    },
    replaceChildren(...nodes) {
      this.children = [];
      this.append(...nodes);
    },
    set innerHTML(html) {
      this.children = [];
      const stack = [this];
      const tokenRe = /<(\/?)([a-zA-Z0-9-]+)([^>]*?)(\/?)>/g;
      let lastIndex = 0;
      for (const match of html.matchAll(tokenRe)) {
        const text = html.slice(lastIndex, match.index);
        if (text && stack.at(-1) !== this) stack.at(-1).textContent += text;
        lastIndex = match.index + match[0].length;
        const [, closing, tagName, attrs, selfClosing] = match;
        if (closing) {
          if (stack.length > 1) stack.pop();
        } else {
          const el = createNode(tagName, attrs);
          stack.at(-1).append(el);
          if (!selfClosing) stack.push(el);
        }
      }
    },
    querySelectorAll(selector) {
      const out = [];
      const attrMatch = selector.match(/^\[([a-zA-Z0-9-]+)(?:="([^"]*)")?\]$/);
      const visit = node => {
        for (const child of node.children) {
          if (attrMatch) {
            const [, attr, val] = attrMatch;
            if (child.attributes.has(attr) && (val === undefined || child.attributes.get(attr) === val)) {
              out.push(child);
            }
          }
          visit(child);
        }
      };
      visit(this);
      return out;
    },
    querySelector(selector) { return this.querySelectorAll(selector)[0] ?? null; },
  };
}

globalThis.document = {
  createElementNS(_ns, tag) { return createNode(tag); },
};
globalThis.matchMedia = () => ({ matches: true, addEventListener() {} });

const { drawBuddyPlay, playbackFrame } = await import("../../web/buddy-play-display.js");
const { bloomPlayer } = await import("../../web/pressure-bloom.js");

function fakeAudioContext() {
  let time = 0;
  const param = (v = 0) => ({
    value: v,
    setValueAtTime(x) { this.value = x; },
    linearRampToValueAtTime(x) { this.value = x; },
    setTargetAtTime(x) { this.value = x; },
    cancelAndHoldAtTime() {},
  });
  const node = extra => ({ ...extra, connect() { return this; }, disconnect() {} });
  const ctx = {
    get currentTime() { return time; },
    set currentTime(t) { time = t; },
    sampleRate: 48000,
    destination: node({}),
    createGain: () => node({ gain: param(1) }),
    createBiquadFilter: () => node({ type: "lowpass", frequency: param(20000), Q: param(0.707), gain: param(0) }),
    createStereoPanner: () => node({ pan: param(0) }),
    createOscillator: () => node({ frequency: param(1), start() {}, stop() {} }),
    createWaveShaper: () => node({ curve: null }),
    createDelay: () => node({ delayTime: param(0) }),
    createConvolver: () => node({ buffer: null }),
    createBuffer: (ch, n) => ({ numberOfChannels: ch, length: n, getChannelData: () => new Float32Array(n) }),
    createChannelMerger: () => node({}),
    createDynamicsCompressor: () => node({ threshold: param(-24), ratio: param(4) }),
    createBufferSource: () => node({
      context: ctx,
      buffer: null,
      playbackRate: param(1),
      detune: param(0),
      loopStart: 0,
      loopEnd: 0,
      loop: false,
      start() {},
      stop() {},
    }),
  };
  return ctx;
}

function twoTakePreset() {
  return [0, 1].map(rr => ({
    zone: 0, rr, root: 44, noteStart: 41, noteEnd: 44, velocity: 127,
    samplerate: 48000, frames: 288000, loop: 1, loopStart: 96000, loopEnd: 240000,
    file: `/fixture/blunt-rr${rr + 1}.wav`,
  }));
}

test("Performance view shows RR 1 then RR 2 on repeated MIDI 41", () => {
  const svg = createNode("svg");
  const ctx = fakeAudioContext();
  const takes = twoTakePreset();
  const bank = {
    data: takes.map(() => ({ buffer: { duration: 6 }, peaks: Array.from({ length: 10 }, () => [-0.5, 0.5]) })),
    pending: new Map(),
  };
  const player = bloomPlayer(takes, bank);

  assert.equal(player.soundingTake, null);
  drawBuddyPlay(svg, { notes: [], step: -1, status: "READY", rr: player.soundingTake?.rr ?? null, program: "Blunt" });
  assert.equal(svg.querySelector("[data-rr]").textContent, "");

  // First MIDI 41 attack -> RR 1
  assert.equal(player.attack(ctx, ctx.destination, null, "k1", 41, 100, 0), true);
  assert.equal(player.soundingTake.rr, 0);
  drawBuddyPlay(svg, { notes: [41], step: -1, status: "LIVE", rr: player.soundingTake.rr, program: "Blunt" });
  assert.equal(svg.querySelector("[data-rr]").textContent, "RR 1");
  player.release("k1", 0.5);

  // Second MIDI 41 attack -> RR 2
  ctx.currentTime = 0.6;
  assert.equal(player.attack(ctx, ctx.destination, null, "k2", 41, 100, 0.6), true);
  assert.equal(player.soundingTake.rr, 1);
  drawBuddyPlay(svg, { notes: [41], step: -1, status: "LIVE", rr: player.soundingTake.rr, program: "Blunt" });
  assert.equal(svg.querySelector("[data-rr]").textContent, "RR 2");
});

test("Edit view cursor tracks pitched playback, wraps at edited loop, and clears on release", () => {
  const svg = createNode("svg");
  const peaks = Array.from({ length: 20 }, () => [-0.4, 0.4]);
  const baseEditor = {
    index: 0, rr: 0, midi: 41, noteStart: 41, noteEnd: 44, root: 44,
    samplerate: 48000, frames: 288000, loop: 1, loopStart: 96000, loopEnd: 240000,
    locked: false, peaks,
  };
  const rate = 2 ** ((41 - 44) / 12);

  // Before loopEnd: tracks at pitched rate
  const t1 = 1.0;
  const f1 = playbackFrame({ ...baseEditor, playback: { startedAt: 0, now: t1, rate } }, t1);
  assert.ok(Math.abs(f1 - t1 * 48000 * rate) < 1e-6);
  drawBuddyPlay(svg, {
    notes: [41], step: -1, status: "LIVE", program: "Blunt",
    editor: { ...baseEditor, playback: { startedAt: 0, now: t1, rate } },
  });
  const cursor = svg.querySelector("[data-cursor]");
  assert.equal(cursor.getAttribute("visibility"), "visible");
  assert.equal(cursor.getAttribute("x1"), (12 + 216 * f1 / 288000).toFixed(2));
  assert.equal(cursor.getAttribute("x2"), cursor.getAttribute("x1"));

  // Past loopEnd: wraps inside [loopStart, loopEnd)
  const tWrap = 6.0; // 6 * 48000 * 0.840896 = 242178.15 > 240000
  const fWrap = playbackFrame({ ...baseEditor, playback: { startedAt: 0, now: tWrap, rate } }, tWrap);
  assert.ok(fWrap >= 96000 && fWrap < 240000);

  // Edited loop bounds: tightening loopEnd to 144000 wraps at 144000
  const edited = { ...baseEditor, loopStart: 96000, loopEnd: 144000, playback: { startedAt: 0, now: tWrap, rate } };
  const fEdited = playbackFrame(edited, tWrap);
  assert.ok(fEdited >= 96000 && fEdited < 144000);
  drawBuddyPlay(svg, { notes: [41], step: -1, status: "LIVE", program: "Blunt", editor: edited });
  assert.equal(cursor.getAttribute("x1"), (12 + 216 * fEdited / 288000).toFixed(2));

  // Release: playback is null -> cursor clears
  drawBuddyPlay(svg, {
    notes: [], step: -1, status: "READY", program: "Blunt",
    editor: { ...baseEditor, playback: null },
  });
  assert.equal(cursor.getAttribute("visibility"), "hidden");

  // One-shot (loop off): visible before frames, hidden after frames
  const oneShot = { ...baseEditor, loop: 0 };
  assert.ok(playbackFrame({ ...oneShot, playback: { rate: 1 } }, 1.0) > 0);
  assert.equal(playbackFrame({ ...oneShot, playback: { rate: 1 } }, 7.0), null);
});

test("Locked view of a silent take shows no playing cursor", () => {
  const svg = createNode("svg");
  const ctx = fakeAudioContext();
  const takes = twoTakePreset();
  const bank = {
    data: takes.map(() => ({ buffer: { duration: 6 }, peaks: Array.from({ length: 10 }, () => [-0.5, 0.5]) })),
    pending: new Map(),
  };
  const player = bloomPlayer(takes, bank);

  // Lock editor on take 1 (RR 2) while take 0 (RR 1) is sounding
  player.select(1);
  player.setLocked(true);
  ctx.currentTime = 0.25;
  assert.equal(player.attack(ctx, ctx.destination, null, "k1", 41, 100, 0.25), true);
  assert.equal(player.soundingTake.rr, 0);
  assert.equal(player.editor.index, 1);
  assert.equal(player.editor.playback, null);

  drawBuddyPlay(svg, { notes: [41], step: -1, status: "LIVE", program: "Blunt", editor: player.editor });
  assert.equal(svg.querySelector("[data-cursor]").getAttribute("visibility"), "hidden");
  assert.ok(svg.querySelector("[data-zone]").textContent.includes("RR 2"));

  // Switching to the sounding take 0 reveals the playing cursor
  player.select(0);
  ctx.currentTime = 1.25;
  assert.ok(player.editor.playback);
  drawBuddyPlay(svg, { notes: [41], step: -1, status: "LIVE", program: "Blunt", editor: player.editor });
  assert.equal(svg.querySelector("[data-cursor]").getAttribute("visibility"), "visible");
});
