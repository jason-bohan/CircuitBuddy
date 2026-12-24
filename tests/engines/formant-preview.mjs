import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const web = new URL("../../web/", import.meta.url);
const html = readFileSync(new URL("formant-preview.html", web), "utf8");
assert.match(html, /<script type="module" src="formant-preview.js"><\/script>/);
const source = readFileSync(new URL("formant-preview.js", web), "utf8");
const readAsset = (name) => readFileSync(new URL("formant-preview-assets/" + name, web));

async function boot({ presets, art, wrongSize, missing, reduceMotion=false } = {}) {
  const frames = [], details = [], handlers = {}, labels = {};
  let now=0, tick;
  const select = { value: "0", selectedOptions: [], add(option) { this.selectedOptions.push(option); } };
  const elements = {
    preset: select, morph: { value: "0" }, attack: { value: "64" }, motion: {checked:true},
    lcd: {
      getContext: () => ({ drawImage(image, ...rect) { frames.push([image.src.split("/").at(-1), ...rect]); },
        fillRect(...rect) { details.push([this.fillStyle, ...rect]); } }),
      setAttribute: (key, value) => { labels[key] = value; },
    },
    controls: { disabled: true, addEventListener: (type, fn) => { handlers[type] = fn; } },
    message: { textContent: "" },
  };
  await runInNewContext("(async () => {" + source + "})()", {
    document: { getElementById: (id) => elements[id] },
    matchMedia: () => ({ matches:reduceMotion, addEventListener(){} }),
    performance:{now:()=>now}, setInterval(fn){tick=fn;return 1;}, clearInterval(){tick=null;},
    fetch: async (url) => ({ ok: true, json: async () => url.endsWith("presets.json") ?
      presets ?? JSON.parse(readAsset("presets.json")) : art ?? JSON.parse(readAsset("styles.json")) }),
    Option: class { constructor(text, value) { this.text = text; this.value = value; } },
    Image: class {
      async decode() {
        const name = this.src.split("/").at(-1);
        if (name === missing) throw Error("Missing asset");
        const png = readAsset(name);
        this.naturalWidth = png.readUInt32BE(16) - Number(name === wrongSize);
        this.naturalHeight = png.readUInt32BE(20);
      }
    },
  });
  return { elements, handlers, frames, details, labels, advance(ms){now+=ms;tick?.();} };
}

const ready = await boot();
assert.equal(ready.elements.controls.disabled, false);
assert.equal(ready.elements.preset.selectedOptions.length, 16);
assert.equal(ready.elements.message.textContent, "");
assert.equal(ready.frames.length, 5);
ready.elements.preset.value = "14";
ready.elements.preset.selectedOptions = [ready.elements.preset.selectedOptions[14]];
ready.elements.morph.value = "127";
ready.elements.attack.value = "0";
ready.handlers.input();
assert.deepEqual(ready.frames.slice(-5), [
  ["screen.png", 0, 0],
  ["title.png", 3360, 0, 240, 31, 0, 19, 240, 31],
  ["stage.png", 3360, 787, 224, 29, 8, 123, 224, 29],
  ["vowel.png", 1680, 315, 112, 45, 8, 156, 112, 45],
  ["attack.png", 0, 0, 120, 45, 120, 156, 120, 45],
]);
assert.match(ready.labels["aria-label"], /vowel 127, attack 0$/);

const art = JSON.parse(readAsset("styles.json"));
const native = readFileSync(new URL("../../firmware/formant-panel.h", import.meta.url), "utf8");
const table = native.split("formant_art[16][3] = {")[1].split("};")[0];
assert.deepEqual(art.styles, [...table.matchAll(/\{(\d+),(\d+),(\d+)\}/g)].map(row=>row.slice(1).map(Number)));
const icons = native.split("formant_sprites[16][10][12] = {")[1].split("};")[0];
assert.deepEqual(art.sprites.flat(), [...icons.matchAll(/"([.#o+M]{11})"/g)].map(row=>row[1]));

const castTable = native.split("formant_cast[16][3] = {")[1].split("};")[0];
assert.deepEqual(art.cast, [...castTable.matchAll(/\{(\d+),(\d+),(\d+)\}/g)].map(row=>row.slice(1).map(Number)));
const distinct=await boot({reduceMotion:true}), cues=new Set();
for(let i=0;i<16;i++){
  distinct.elements.preset.value=String(i);
  distinct.details.length=0;
  distinct.handlers.input();
  assert(distinct.details.length>30);
  cues.add(JSON.stringify(distinct.details));
}
assert.equal(cues.size,16);

const kids = await boot();
kids.elements.preset.value = "12";
kids.details.length=0;
kids.handlers.input();
const kidsPaint=kids.details;
for(const x of [26,73,120,167,214]){
  assert(kidsPaint.filter(([,px,py,w,h])=>Math.abs(px-x)<15 && py>=56 && py<114 && w===3 && h===3).length>20,
    "expected a head at "+x);
}
assert.deepEqual(kids.frames.slice(2,5),kids.frames.slice(-3));

const ghost=await boot();
ghost.elements.preset.value="13";ghost.handlers.input();
const ghostBox=()=>ghost.details.filter(([,x,y,w,h])=>w===6 && h===6 && x>45 && y<123).map(x=>x[1]);
const initial=Math.min(...ghostBox());
const framesBefore=ghost.frames.length;
ghost.details.length=0;ghost.advance(825);
assert.notEqual(Math.min(...ghostBox()),initial,"Ghost should float without input");
assert.equal(ghost.frames.length,framesBefore,"Only repaint the scene, not the title, ruler or controls");
ghost.elements.motion.checked=false;ghost.handlers.input();
const paused=ghost.details.length;ghost.advance(825);assert.equal(ghost.details.length,paused);
const reduced=await boot({reduceMotion:true});
reduced.elements.preset.value="13";reduced.handlers.input();
const still=reduced.details.length;reduced.advance(825);assert.equal(reduced.details.length,still);

for (const input of [{ wrongSize: "stage.png" }, { presets: ["Only one"] }, { art: {styles: []} }, { missing: "attack.png" }]) {
  const failed = await boot(input);
  assert.equal(failed.elements.controls.disabled, true, JSON.stringify(input));
  assert.equal(failed.frames.length, 0);
  assert.match(failed.elements.message.textContent, /could not be loaded/);
}

console.log("Formant preview: real atlas dimensions, first/last control values, missing and mismatched assets");
