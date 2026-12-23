import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {nativeGrid} from "../../web/native-grid.js";

function makeElement(tag = "div", id = "") {
  const listeners = new Map();
  const attrs = new Map();
  const node = {
    tagName: tag.toUpperCase(),
    id,
    children: [],
    dataset: {},
    style: {},
    disabled: false,
    hidden: false,
    title: "",
    textContent: "",
    value: "0",
    min: "0",
    max: "127",
    append(...items) {
      for (const item of items) {
        if (typeof item === "string") continue;
        item.parentElement = node;
        node.children.push(item);
      }
    },
    before() {},
    focus() {},
    click() {
      node.onclick?.({detail: 1, shiftKey: false});
      node.dispatchEvent({type: "click", detail: 1, shiftKey: false});
    },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.has(k) ? attrs.get(k) : null; },
    removeAttribute(k) {
      if (k === "id") node.id = "";
      attrs.delete(k);
    },
    setPointerCapture() {},
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    dispatchEvent(event) {
      const e = {
        button: 0,
        pointerId: 1,
        shiftKey: false,
        detail: 1,
        preventDefault() {},
        ...event,
      };
      if (e.type === "click" && node.onclick) node.onclick(e);
      for (const fn of listeners.get(e.type) ?? []) fn(e);
    },
    querySelector(selector) {
      return node.querySelectorAll(selector)[0] ?? null;
    },
    querySelectorAll(selector) {
      const out = [];
      const walk = cur => {
        for (const child of cur.children) {
          if (matches(child, selector)) out.push(child);
          walk(child);
        }
      };
      walk(node);
      return out;
    },
    cloneNode(deep) {
      const copy = makeElement(node.tagName.toLowerCase(), node.id);
      copy.textContent = node.textContent;
      copy.title = node.title;
      copy.disabled = node.disabled;
      copy.hidden = node.hidden;
      copy.dataset = {...node.dataset};
      for (const [k, v] of attrs) copy.setAttribute(k, v);
      if (deep) {
        for (const child of node.children) copy.append(child.cloneNode(true));
      }
      return copy;
    },
  };
  return node;
}

function matches(node, selector) {
  if (selector === "[id]") return Boolean(node.id);
  if (selector === "button") return node.tagName === "BUTTON";
  if (selector === "input, button") return node.tagName === "INPUT" || node.tagName === "BUTTON";
  if (selector === "span") return node.tagName === "SPAN";
  if (selector === "input") return node.tagName === "INPUT";
  if (selector === "i") return node.tagName === "I";
  if (selector === ".dial:not(.global-knob)") return node.dataset.dial === "track";
  if (selector.startsWith("#")) return node.id === selector.slice(1);
  return false;
}

function buildMockCase() {
  const root = makeElement("div");
  root.className = "rhythm-case";
  const macros = makeElement("div", "macros");
  for (const [id, label] of [["master", "Master Volume"], ["filter", "Master Filter"]]) {
    const dial = makeElement("label");
    dial.dataset.dial = "global";
    const i = makeElement("i");
    const input = makeElement("input", id);
    const span = makeElement("span");
    span.textContent = label;
    dial.append(i, input, span);
    macros.append(dial);
  }
  const legends = ["1 Tune", "2 Decay", "3 Length", "4 Slope", "5 Distortion", "6 High Pass", "7 Low Pass", "8 Level"];
  for (let idx = 0; idx < 8; idx++) {
    const dial = makeElement("label");
    dial.dataset.dial = "track";
    const i = makeElement("i");
    const input = makeElement("input");
    const span = makeElement("span");
    span.textContent = legends[idx];
    dial.append(i, input, span);
    macros.append(dial);
  }
  root.append(macros);

  const bank = makeElement("div", "bank");
  for (let i = 0; i < 8; i++) {
    const b = makeElement("button");
    b.textContent = String(i + 1);
    bank.append(b);
  }
  root.append(bank);

  const grid = makeElement("div", "grid");
  for (let i = 0; i < 32; i++) grid.append(makeElement("button"));
  root.append(grid);

  const buttonIds = [
    "sampleRecKey", "first", "second", "pageSelect", "tempoKey", "clearKey",
    "duplicateKey", "panelSave", "projects", "shiftKey", "sampleKey", "patternsKey",
    "seqView", "velocityKey", "gateKey", "patternSettingsKey", "mixerKey", "fxView",
    "recordOrgan", "play",
  ];
  for (const id of buttonIds) {
    const b = makeElement("button", id);
    if (id === "pageSelect") b.title = "Switch the visible group of eight steps";
    if (["sampleRecKey", "gateKey", "patternSettingsKey"].includes(id)) b.disabled = true;
    root.append(b);
  }
  return root;
}

// 1. Buddy Grid (nativeGrid) parity: 4x8 pads, knob legends, unimplemented markings,
//    Shift+Mixer -> Grid FX, and Mixer+Note -> Bass ARP without plain taps.
{
  const original = buildMockCase();
  const statusEl = makeElement("output", "status");
  const siblings = [];
  original.before = node => siblings.push(node);

  globalThis.document = {
    hidden: false,
    querySelector: sel => (sel === ".rhythm-case" ? original : null),
    getElementById: id => (id === "status" ? statusEl : null),
    createElement: tag => makeElement(tag),
    addEventListener() {},
  };
  globalThis.window = {addEventListener() {}};

  const sent = [];
  const notifications = [];
  let gridFxCalls = 0;
  let mixerCalls = 0;
  let arpCalls = 0;
  let noteViews = 0;

  globalThis.fetch = async (_url, opts) => {
    const cmd = JSON.parse(opts.body);
    sent.push(cmd);
    const midi = [];
    if (cmd.kind === "panel" && cmd.group === 2) {
      if (cmd.index === 14 && cmd.value === 1) {
        globalThis.__mixerHeld = true;
        globalThis.__mixerChord = false;
      } else if (cmd.index === 14 && cmd.value === 0) {
        if (globalThis.__mixerHeld && !globalThis.__mixerChord) midi.push(0x015faf);
        globalThis.__mixerHeld = false;
      } else if (cmd.index === 9 && cmd.value === 1) {
        if (globalThis.__mixerHeld) {
          globalThis.__mixerChord = true;
          midi.push(0x5caf | (1 << 16));
        } else {
          noteViews++;
        }
      }
    }
    return {
      ok: true,
      async json() {
        return {
          session: "sess-1",
          frame: 1,
          image: "grid",
          pulse: 0,
          running: false,
          numbers: Array(8).fill(64),
          pads: Array.from({length: 32}, () => [0, 0, 0]),
          midi,
          notes: [],
          edits: [],
          exited: false,
        };
      },
    };
  };

  const ctrl = nativeGrid({
    pack: "Demo",
    project: "Song",
    openPacks() {},
    openEffects() {},
    openGridFx() { gridFxCalls++; },
    notify(m) { notifications.push(m); },
    applyStart() {},
    openTrackTwoPicker() {},
    closeTrackTwoPicker() {},
    resetTrackTwo() {},
    toggleBassRecord() {},
    transport() {},
    unlock() {},
    receive({midi}) {
      for (const word of midi) {
        const status = word & 255, control = (word >>> 8) & 127, value = (word >>> 16) & 127;
        if (status === 0xaf && control === 95 && value === 1) mixerCalls++;
        if (status === 0xaf && control === 92 && value >= 1) arpCalls++;
      }
      return "";
    },
    saveProject: async () => 1,
    reloadProject() {},
  });

  await ctrl.open(1);
  const panel = siblings[0];
  assert.equal(panel.id, "nativeGrid");

  // 4x8 pads and knob legends preserved
  const clonedGrid = panel.querySelectorAll("button").filter(b => (b.getAttribute("aria-label") || "").startsWith("Row "));
  assert.equal(clonedGrid.length, 32, "Buddy Grid keeps 4 x 8 = 32 pads");
  const dialSpans = panel.querySelectorAll("span").map(s => s.textContent);
  assert.equal(dialSpans[2], "1 Tune");
  assert.equal(dialSpans[3], "2 Start");
  assert.equal(dialSpans[9], "8 Level");

  // Unimplemented controls in Buddy Grid are disabled and explicitly marked
  const findByLabel = prefix => panel.querySelectorAll("button").find(b => b.textContent.includes(prefix));
  const pageBtn = findByLabel("1");
  const tempoBtn = panel.querySelectorAll("button").find(b => b.title === "Not implemented in Buddy Grid" && !b.textContent.includes("2"));
  assert.ok(tempoBtn, "Unimplemented Buddy Grid buttons are marked");
  const unimplementedButtons = panel.querySelectorAll("button").filter(b => b.dataset.unimplemented === "true");
  assert.ok(unimplementedButtons.length >= 6, "Disabled Buddy Grid controls carry data-unimplemented");
  assert.equal(pageBtn.disabled, false);

  const mixerBtn = panel.querySelectorAll("button").find(b => b.getAttribute("aria-label") === null && b.title === "" && !b.disabled && b.dataset.unimplemented !== "true" && panel.querySelectorAll("button").indexOf(b) > 40);
  // Locate specific cloned buttons by order after bank(8)+grid(32)
  const allButtons = panel.querySelectorAll("button");
  const byOrder = {
    sampleRecKey: allButtons[40],
    pageSelect: allButtons[43],
    tempoKey: allButtons[44],
    shiftKey: allButtons[49],
    sampleKey: allButtons[50],
    seqView: allButtons[52],
    gateKey: allButtons[54],
    mixerKey: allButtons[56],
  };
  assert.equal(byOrder.pageSelect.disabled, true);
  assert.equal(byOrder.pageSelect.dataset.unimplemented, "true");
  assert.equal(byOrder.pageSelect.title, "Not implemented in Buddy Grid");
  assert.equal(byOrder.gateKey.dataset.unimplemented, "true");
  assert.equal(byOrder.mixerKey.disabled, false, "Mixer is enabled in Buddy Grid");

  // Shift + Mixer opens Grid FX without sending Mixer to guest
  sent.length = 0;
  byOrder.shiftKey.dispatchEvent({type: "pointerdown", pointerId: 1});
  byOrder.mixerKey.dispatchEvent({type: "pointerdown", pointerId: 2});
  byOrder.mixerKey.dispatchEvent({type: "pointerup", pointerId: 2});
  byOrder.shiftKey.dispatchEvent({type: "pointerup", pointerId: 1});
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(gridFxCalls, 1, "Shift + Mixer opens Grid FX in Buddy Grid");
  assert.equal(sent.some(c => c.kind === "panel" && c.index === 14), false, "Shift + Mixer does not leak Mixer to guest");
  ctrl.gridFx(true);
  assert.equal(original.hidden, false, "gridFx(true) shows host Grid FX pads");
  assert.equal(panel.hidden, true);
  ctrl.gridFx(false);
  assert.equal(original.hidden, true, "gridFx(false) returns to Buddy Grid");
  assert.equal(panel.hidden, false);

  // Shift + unimplemented secondary action notifies instead of silently firing unshifted button
  sent.length = 0;
  byOrder.shiftKey.dispatchEvent({type: "pointerdown", pointerId: 3});
  byOrder.seqView.dispatchEvent({type: "pointerdown", pointerId: 4});
  byOrder.seqView.dispatchEvent({type: "pointerup", pointerId: 4});
  byOrder.shiftKey.dispatchEvent({type: "pointerup", pointerId: 3});
  assert.equal(notifications.at(-1), "Expand is not implemented in Buddy Grid.");
  assert.equal(sent.some(c => c.kind === "panel" && c.index === 9), false);

  // Buddy Grid Mixer + Note opens Bass ARP without firing either plain tap (Mixer or Note)
  sent.length = 0;
  mixerCalls = 0;
  arpCalls = 0;
  noteViews = 0;
  byOrder.mixerKey.dispatchEvent({type: "pointerdown", pointerId: 5});
  byOrder.seqView.dispatchEvent({type: "pointerdown", pointerId: 6});
  byOrder.seqView.dispatchEvent({type: "pointerup", pointerId: 6});
  byOrder.mixerKey.dispatchEvent({type: "pointerup", pointerId: 5});
  await new Promise(r => setTimeout(r, 10));
  assert.deepEqual(
    sent.filter(c => c.kind === "panel").map(c => [c.index, c.value]),
    [[14, 1], [9, 1], [9, 0], [14, 0]],
  );
  assert.equal(arpCalls, 1, "Mixer + Note opens Bass ARP");
  assert.equal(mixerCalls, 0, "Mixer + Note does not fire plain Mixer");
  assert.equal(noteViews, 0, "Mixer + Note does not fire plain Note");

  // Plain Mixer tap still fires Mixer
  byOrder.mixerKey.dispatchEvent({type: "pointerdown", pointerId: 7});
  byOrder.mixerKey.dispatchEvent({type: "pointerup", pointerId: 7});
  await new Promise(r => setTimeout(r, 10));
  assert.equal(mixerCalls, 1, "Plain Mixer tap opens Mixer");
  assert.equal(arpCalls, 1);

  ctrl.fail(new Error("done"));
  ctrl.close();
}

// 2. Stock simulator parity checks in web/index.html and web/lab.js
{
  const html = readFileSync(new URL("../../web/index.html", import.meta.url), "utf8");
  for (const id of ["sampleRecKey", "gateKey", "patternSettingsKey"]) {
    assert.match(html, new RegExp(`id="${id}"[^>]*disabled[^>]*data-unimplemented="true"`), `${id} marked unimplemented in index.html`);
  }
  const lab = readFileSync(new URL("../../web/lab.js", import.meta.url), "utf8");
  assert.match(lab, /trackPress=\{i,at:performance\.now\(\),prior:\{tr,selected,editPage,view,page\}\}/, "Stock track press records prior state including the visible page");
  assert.match(lab, /performance\.now\(\)-at>=trackHoldMS/, "Stock track hold restores prior state on release");
  assert.match(lab, /if\(returningSample\)\{leaveRhythmEffectView\(\);page=prior\.page;\}/, "Stock Sample hold restores the saved page");
  assert.match(lab, /mixerUsesShift=shiftHeld\(\)\|\|e\.shiftKey;if\(mixerUsesShift\)openGridFX\(\);/, "Stock Shift + Mixer opens Grid FX");
  assert.match(lab, /if\(status===0xaf && control===95 && value===1\)openMixer\(\);/, "Buddy Grid plain Mixer message opens Mixer");
  assert.match(lab, /if\(status===0xaf && control===92\)\{[\s\S]*?if\(value===moduleSlot && bassFocused\(\)\)openPage\("arp"\);/, "Buddy Grid Mixer + Note opens ARP only on the matching Bass lane");
  assert.match(lab, /if\(bassFocused\(\)\)bassArpMode=arpMode;else engineArps\[rig\.engine\]=arpMode;/, "Bass has its own ARP mode routed through panelArp");
  assert.match(lab, /if\(pendingNotes\.get\(id\)===token && bassFocused\(\)\)panelArp\.press\(id,note,velocity\);/, "Bass keys route through panelArp");
  assert.match(lab, /modulePanel\?\.gridFx\?\.\(view==="FX"\);/, "render() syncs Grid FX view with Buddy Grid");
  assert.match(lab, /openStockEditor\("SampleMode"\);return;/, "Stock Shift + Sample opens playback modes");
  assert.match(lab, /openStockEditor\(shiftHeld\(\)\|\|e\.shiftKey\|\|view==="Gate"\?"MicroStep":"Gate"\)/,
    "Stock Gate and Shift + Gate open separate step editors");
  assert.match(lab, /stockMetronome\.tick\(rig\.ctx,rig\.output,at,stockClickLevel\/100\)/, "Stock metronome is routed to the master level");
  assert.match(lab, /if\(duplicateBlocked&&stockStepPageAvailable\(\)\)mutateStockPattern\(tr\);/,
    "Shift + Duplicate mutates only in a stock step view");
  assert.match(lab, /if\(shiftHeld\(\)\|\|e\.shiftKey\)\{openExpandedNote\(\);return;\}openSequencer\(\);/,
    "Shift + Note opens the stock audition keyboard without replacing plain Note");
  assert.match(lab, /if\(shiftHeld\(\)\|\|e\.shiftKey\)\{if\(rig\.stockSampleTuning\(\)\)openStockSetup\(\);else msg\("Setup is only available in the stock simulator\."\);return;\}/,
    "Stock Shift + Save opens Setup, without allowing it in Buddy mode");
  assert.match(lab, /if\(view==="Setup"\)\{closeStockSetup\(\);return;\}/,
    "Play exits stock Setup rather than starting transport");
  assert.match(lab, /if\(rig\.stockSampleTuning\(\)\)openSideChain\(\);\s*else msg\("Side Chain is not implemented in the simulator\."\);/,
    "Stock Shift + FX opens Side Chain while Buddy retains its unavailable message");
}

console.log("Circuit Rhythm simulator parity checks passed");
