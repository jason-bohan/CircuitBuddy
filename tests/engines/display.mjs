// Plain-node test for web/display.js. No packages: a tiny fake document stands in
// for the browser so drawDisplay can be called with real menus and page states.
import assert from "node:assert/strict";

// Minimal SVG node: enough of the DOM for drawDisplay (setAttribute, append,
// replaceChildren, textContent) plus an attributes map and children list we can read.
function createNode(tag){
  return {
    tagName:tag,
    attributes:new Map(),
    children:[],
    textContent:"",
    setAttribute(name,value){this.attributes.set(name,String(value));},
    getAttribute(name){return this.attributes.get(name)??null;},
    append(...nodes){for(const node of nodes)this.children.push(node);},
    replaceChildren(...nodes){this.children=nodes;},
  };
}

const svgNamespace="http://www.w3.org/2000/svg";
const namespaces=[];
globalThis.document={
  createElementNS(namespace,tag){namespaces.push(namespace);return createNode(tag);},
};

const {menus}=await import("../../web/menus.js");
const {drawDisplay}=await import("../../web/display.js");

function walk(root){
  const out=[root];
  for(const child of root.children)out.push(...walk(child));
  return out;
}
const nodesOf=(root,tag)=>walk(root).filter(node=>node.tagName===tag);
const textsOf=root=>nodesOf(root,"text").map(node=>node.textContent);
const attr=(node,name)=>node.attributes.get(name);

function render(state,menu){
  const svg=createNode("svg");
  drawDisplay(svg,state,menu);
  return svg;
}

// Checks every page shares: the 240-square canvas, an 18-high header band, and no
// NaN or undefined leaking into an attribute (paths are built from arithmetic).
function checkCommon(label,svg){
  assert.equal(attr(svg,"viewBox"),"0 0 240 240",`${label}: the display is a 240-square`);
  const bands=nodesOf(svg,"rect").filter(node=>
    attr(node,"y")==="0"&&attr(node,"width")==="240"&&attr(node,"height")==="18");
  assert.equal(bands.length,1,`${label}: one header band rect is 18 high`);
  for(const node of walk(svg)){
    for(const [name,value] of node.attributes){
      assert.ok(!/NaN/.test(value),`${label}: <${node.tagName}> ${name} is not NaN: ${value}`);
      assert.ok(!/undefined/.test(value),`${label}: <${node.tagName}> ${name} is defined: ${value}`);
    }
  }
}

function checkHeader(label,svg,section,right){
  const texts=textsOf(svg);
  assert.ok(texts.includes(section),`${label}: header names the section ${section}`);
  assert.ok(texts.some(text=>text===right),`${label}: header names the page ${right}`);
}

// --- Sample page -----------------------------------------------------------
const peaks=[];
for(let i=0;i<100;i++){
  const lo=Math.max(-1,Math.min(1,Math.sin(i/7)*0.6));
  peaks.push([lo,Math.max(-1,Math.min(1,lo+0.3))]);
}
const sampleState={page:"sample",name:"Kick",track:1,start:0.05,end:0.8,peaks};
const sample=render(sampleState);
checkCommon("sample",sample);
checkHeader("sample",sample,"SAMPLE","·  TRACK 1");
const sampleTexts=textsOf(sample);
assert.ok(sampleTexts.includes("Kick"),"sample: the title shows the sample name");
assert.ok(sampleTexts.includes("K1 In"),"sample: K1 In is labelled");
assert.ok(sampleTexts.includes("K2 Out"),"sample: K2 Out is labelled");
// Trim brackets are the two blue paths with a 92-high vertical run, one per marker.
const brackets=nodesOf(sample,"path").filter(node=>
  attr(node,"stroke")==="#82d0ff"&&/v92$/.test(attr(node,"d")??""));
assert.equal(brackets.length,2,"sample: two blue trim brackets are drawn");
assert.ok(brackets.some(node=>attr(node,"d").includes("h-7 v92")),"sample: the In bracket opens left");
assert.ok(brackets.some(node=>attr(node,"d").includes("h7 v92")),"sample: the Out bracket opens right");

// --- Step page -------------------------------------------------------------
const stepState={page:"step",step:3,track:2,velocity:96,repeats:2};
const step=render(stepState);
checkCommon("step",step);
checkHeader("step",step,"STEP","·  TRACK 2");
const stepTexts=textsOf(step);
assert.ok(stepTexts.includes("Step 03"),"step: the title names the step");
assert.ok(stepTexts.includes("K1 Velocity"),"step: K1 Velocity is labelled");
assert.ok(stepTexts.includes("K2 Repeats"),"step: K2 Repeats is labelled");
assert.ok(stepTexts.includes("96"),"step: the velocity value is shown");
assert.ok(stepTexts.includes("2"),"step: the repeats value is shown");

// --- Engines menu, WTS at Scan 48 -----------------------------------------
const wtsState={page:"engines",menuIndex:0,scan:48,track:1};
const wts=render(wtsState,menus.engines);
checkCommon("WTS",wts);
checkHeader("WTS",wts,"ENGINE","·  FM-1");
const wtsTexts=textsOf(wts);
assert.ok(wtsTexts.includes("WTS"),"WTS: the title shows the engine");
assert.ok(wtsTexts.includes("1 / 5"),"WTS: the menu position is shown");
assert.ok(wtsTexts.includes("K2 Scan"),"WTS: K2 Scan is labelled");
const scanValue=nodesOf(wts,"text").find(node=>node.textContent==="48");
assert.ok(scanValue,"WTS: the Scan value reads 48");
assert.equal(attr(scanValue,"font-size"),"21","WTS: the Scan value is drawn at the readout size");

const rings=render({page:"engines",menuIndex:4,ringsCursor:2,
  ringsRoll:{length:16,notes:[{step:2,pitch:65,gate:3}]}},menus.engines);
checkCommon("Rings",rings);
assert.ok(textsOf(rings).includes("Rings piano roll"));
assert.ok(textsOf(rings).includes("5 / 5"));
assert.ok(nodesOf(rings,"rect").some(n=>attr(n,"data-pitch")==="65" && attr(n,"data-gate")==="3"));

// --- Inserts menu, Juno chorus -------------------------------------------
const chorusState={page:"inserts",menuIndex:1,chorus:{mode:2,tone:70,on:true}};
const chorus=render(chorusState,menus.inserts);
checkCommon("chorus",chorus);
checkHeader("chorus",chorus,"INSERT","·  FM-1");
const chorusTexts=textsOf(chorus);
assert.ok(chorusTexts.includes("Juno chorus"),"chorus: the title shows the insert");
assert.ok(chorusTexts.includes("2 / 4"),"chorus: the menu position is shown");
assert.ok(chorusTexts.includes("I+II"),"chorus: the active mode is drawn");
assert.ok(chorusTexts.includes("K1 Mode"),"chorus: K1 Mode is labelled");
assert.ok(chorusTexts.includes("70"),"chorus: the tone value is shown");

// Unison is appended without moving Juno chorus or Tape FX.
const unison=render({page:"inserts",menuIndex:3},menus.inserts);
const unisonTexts=textsOf(unison);
assert.ok(unisonTexts.includes("Unison"),"unison: the title shows the insert");
assert.ok(unisonTexts.includes("4 / 4"),"unison: the menu position is shown");

// --- Effects menu (Rhythm Grid FX) ---------------------------------------
const effectsState={page:"effects",menuIndex:0,midi:true};
const effects=render(effectsState,menus.effects);
checkCommon("effects",effects);
checkHeader("effects",effects,"RHYTHM","·  GRID FX");
const effectsTexts=textsOf(effects);
assert.ok(effectsTexts.includes("Bypass"),"effects: the title shows the effect");
assert.ok(effectsTexts.includes("1 / 8"),"effects: the menu position is shown");
assert.ok(effectsTexts.includes("Dry"),"effects: the item's caption is shown");
assert.ok(effectsTexts.includes("RHYTHM MASTER"),"effects: the MIDI state is shown");

for(const namespace of namespaces)assert.equal(namespace,svgNamespace,"every node uses the SVG namespace");

console.log("Display: viewBox, header band, titles, trim brackets, Scan readout and clean attributes pass on all five pages.");
