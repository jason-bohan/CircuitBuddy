import test from "node:test";
import assert from "node:assert/strict";
import { mock } from "node:test";
import { FxRack, fxRackEffects } from "../../web/fx-rack.js";
import { Chorus } from "../../web/chorus.js";
import { Tape } from "../../web/tape-dsp.js";

function createFakeParam(initial = 0) {
  return {
    value: initial,
    events: [],
    setValueAtTime(value, at) { this.value = value; this.events.push(["value", value, at]); },
    setTargetAtTime(value, at, smooth) { this.value = value; this.events.push(["target", value, at, smooth]); },
    linearRampToValueAtTime(value, at) { this.value = value; this.events.push(["ramp", value, at]); },
    cancelScheduledValues(at) { this.events.push(["cancel", at]); },
  };
}

function createFakeNode(kind, extra = {}) {
  return {
    kind,
    connections: [],
    connect(target, ...rest) { this.connections.push([target, ...rest]); return target; },
    disconnect() { this.connections = []; },
    ...extra,
  };
}

function createFakeAudioContext() {
  const worklets = [];
  const modules = [];
  const ctx = {
    currentTime: 1.5,
    sampleRate: 48000,
    state: "running",
    destination: createFakeNode("destination"),
    audioWorklet: {
      async addModule(url) { modules.push(url); },
    },
    async resume() {},
    createGain() { return createFakeNode("gain", { gain: createFakeParam(1) }); },
    createBiquadFilter() { return createFakeNode("filter", { type: "lowpass", frequency: createFakeParam(350), Q: createFakeParam(1) }); },
    createChannelMerger() { return createFakeNode("merger"); },
    createOscillator() { return createFakeNode("osc", { type: "sine", frequency: createFakeParam(440), start() {} }); },
    createDelay() { return createFakeNode("delay", { delayTime: createFakeParam(0) }); },
    createBuffer(_ch, len, rate) { return { duration: len / rate, getChannelData: () => new Float32Array(len) }; },
  };
  return { ctx, worklets, modules };
}

test("FxRack rejects unwired effects and supports clean select/replace", () => {
  const rack = new FxRack();
  assert.deepEqual(fxRackEffects.map((e) => e.id), ["dry", "chorus", "tape"]);
  assert.throws(() => rack.select("rackverb"), /Unsupported FX rack effect/);
  assert.equal(rack.isDry(), true);

  const chorusSettings = rack.select("chorus");
  assert.equal(chorusSettings.isDry, false);
  assert.equal(chorusSettings.chorus.on, true);
  assert.equal(chorusSettings.chorus.mix, 100);
  assert.equal(chorusSettings.tape.mix, 0);

  rack.setParam("mode", 2);
  rack.setParam("tone", 95);
  rack.setMix(60);

  const tapeSettings = rack.select("tape");
  assert.equal(tapeSettings.chorus.on, false);
  assert.equal(tapeSettings.chorus.mix, 0);
  assert.equal(tapeSettings.tape.mix, 0.6);
  assert.equal(rack.chorus.mode, 2);
  assert.equal(rack.chorus.tone, 95);

  rack.setParam("drive", 80);
  const backToChorus = rack.select("chorus");
  assert.equal(backToChorus.chorus.on, true);
  assert.equal(backToChorus.chorus.mode, 2);
  assert.equal(backToChorus.chorus.tone, 95);
  assert.equal(backToChorus.chorus.mix, 60);
  assert.equal(backToChorus.tape.mix, 0);
  assert.equal(rack.tape.drive, 80);
});

test("FxRack bypass and clean return-to-dry preserve or clear wet paths", () => {
  const rack = new FxRack({ effect: "tape", mix: 75, tape: { drive: 55, wow: 40, flutter: 20 } });
  assert.equal(rack.isDry(), false);

  const bypassed = rack.setBypass(true);
  assert.equal(bypassed.isDry, true);
  assert.equal(bypassed.chorus.on, false);
  assert.equal(bypassed.tape.mix, 0);
  assert.equal(rack.effect, "tape");
  assert.equal(rack.mix, 75);

  const restored = rack.setBypass(false);
  assert.equal(restored.isDry, false);
  assert.equal(restored.tape.mix, 0.75);
  assert.equal(restored.tape.drive, 0.55);

  const dry = rack.returnToDry();
  assert.equal(dry.isDry, true);
  assert.equal(rack.effect, "dry");
  assert.equal(rack.bypass, false);
  assert.equal(dry.chorus.on, false);
  assert.equal(dry.chorus.mix, 0);
  assert.equal(dry.tape.mix, 0);
});

test("Chorus and Tape DSP respect dry/wet mix and return cleanly to dry", () => {
  const { ctx } = createFakeAudioContext();
  const out = createFakeNode("out");
  const chorus = new Chorus(ctx, out);

  chorus.set({ on: true, mode: 1, tone: 80, mix: 0 });
  assert.equal(chorus.wet.gain.value, 0);
  assert.equal(chorus.dry.gain.value, 1);

  chorus.set({ on: true, mode: 1, tone: 80, mix: 50 });
  assert.ok(Math.abs(chorus.wet.gain.value - 0.22) < 1e-6);
  assert.ok(Math.abs(chorus.dry.gain.value - 0.88) < 1e-6);

  chorus.set({ on: true, mode: 1, tone: 80, mix: 100 });
  assert.ok(Math.abs(chorus.wet.gain.value - 0.44) < 1e-6);
  assert.ok(Math.abs(chorus.dry.gain.value - 0.76) < 1e-6);

  chorus.set({ on: false, mode: 1, tone: 80, mix: 0 });
  assert.equal(chorus.wet.gain.value, 0);
  assert.equal(chorus.dry.gain.value, 1);

  const rack = new FxRack({ effect: "tape", mix: 50, tape: { drive: 90, wow: 50, flutter: 30 } });
  const rate = 48000;
  const input = Float32Array.from({ length: 512 }, (_, i) => 0.4 * Math.sin((2 * Math.PI * 220 * i) / rate));
  const wetOut = [new Float32Array(512), new Float32Array(512)];
  new Tape(rate).process([input, input], wetOut, rack.audioSettings().tape);
  assert.ok(wetOut[0].some((v, i) => Math.abs(v - input[i]) > 0.01));

  rack.returnToDry();
  const dryOut = [new Float32Array(512), new Float32Array(512)];
  new Tape(rate).process([input, input], dryOut, rack.audioSettings().tape);
  assert.deepEqual(dryOut, [input, input]);
});

test("AudioRig wires Chorus and Tape worklet on the FM-1 insert path", async () => {
  const { ctx, modules } = createFakeAudioContext();
  const createdWorklets = [];
  globalThis.AudioContext = class { constructor() { return ctx; } };
  globalThis.AudioWorkletNode = class {
    constructor(_ctx, name, opts) {
      const params = new Map([
        ["drive", createFakeParam(0.34)],
        ["wow", createFakeParam(0.29)],
        ["flutter", createFakeParam(0.15)],
        ["mix", createFakeParam(0.72)],
      ]);
      const node = createFakeNode("worklet", { name, opts, parameters: params, port: { postMessage() {} } });
      createdWorklets.push(node);
      return node;
    }
  };
  mock.module("../../web/jacquard.js", {
    exports: {
      defaultScan: 0,
      framePosition: () => 0,
      Jacquard: class { constructor() {} setScan() {} start() { return () => {}; } },
    },
  });

  const { AudioRig } = await import("../../web/audio.js");
  const rig = new AudioRig();
  await rig.enable(false);

  assert.ok(modules.includes("./rhythm-fx.js"));
  assert.ok(modules.includes("./tape-worklet.js"));
  const tapeNode = createdWorklets.find((n) => n.name === "buddy-tape");
  assert.ok(tapeNode, "AudioRig loads buddy-tape worklet");
  assert.equal(tapeNode.parameters.get("mix").value, 0, "starts cleanly dry");

  rig.setFxRack((r) => { r.select("chorus"); r.setMix(50); });
  assert.ok(Math.abs(rig.chorus.wet.gain.value - 0.22) < 1e-6);
  assert.equal(tapeNode.parameters.get("mix").value, 0);

  rig.setFxRack((r) => { r.select("tape"); r.setParam("drive", 85); r.setMix(80); });
  assert.equal(rig.chorus.wet.gain.value, 0);
  assert.equal(rig.chorus.dry.gain.value, 1);
  assert.equal(tapeNode.parameters.get("drive").value, 0.85);
  assert.equal(tapeNode.parameters.get("mix").value, 0.8);

  rig.setFxRack((r) => r.returnToDry());
  assert.equal(rig.chorus.wet.gain.value, 0);
  assert.equal(rig.chorus.dry.gain.value, 1);
  assert.equal(tapeNode.parameters.get("mix").value, 0);
});

test("Compact FM-1 display focuses on active control while Extended exposes full routing", async () => {
  function createSvgNode(tag) {
    return {
      tagName: tag,
      attributes: new Map(),
      children: [],
      textContent: "",
      setAttribute(name, value) { this.attributes.set(name, String(value)); },
      getAttribute(name) { return this.attributes.get(name) ?? null; },
      append(...nodes) { for (const n of nodes) this.children.push(n); },
      replaceChildren(...nodes) { this.children = nodes; },
    };
  }
  globalThis.document = { createElementNS: (_ns, tag) => createSvgNode(tag) };
  const { drawDisplay } = await import("../../web/display.js");

  const rack = new FxRack({ effect: "chorus", mix: 65, chorus: { mode: 2, tone: 88 } });
  rack.focusControl("mode");
  const svg = createSvgNode("svg");
  drawDisplay(svg, { page: "fxrack", track: 1, step: 1, velocity: 96, repeats: 1, fxRack: rack.compactView() });

  const walk = (n) => [n, ...n.children.flatMap(walk)];
  const nodes = walk(svg);
  const texts = nodes.filter((n) => n.tagName === "text").map((n) => n.textContent);
  assert.equal(svg.getAttribute("viewBox"), "0 0 240 240");
  assert.ok(texts.includes("FX RACK"));
  assert.ok(texts.includes("Juno chorus"));
  assert.ok(texts.includes("ACTIVE"));
  assert.ok(texts.includes("K1 Mode"));
  assert.ok(texts.includes("I+II"));
  assert.ok(texts.includes("K2 Mix"));
  assert.ok(texts.includes("65%"));
  for (const n of nodes) {
    for (const [k, v] of n.attributes) {
      assert.ok(!/NaN|undefined/.test(v), `<${n.tagName}> ${k} clean: ${v}`);
    }
  }

  rack.setBypass(true);
  const ext = rack.extendedView();
  assert.equal(ext.route, "FM-1 -> Juno chorus [Bypassed] -> Rhythm");
  assert.equal(ext.mix, 65);
  assert.deepEqual(ext.chorus, { mode: 2, tone: 88 });
  assert.deepEqual(ext.tape, { drive: 34, wow: 29, flutter: 15 });
});
