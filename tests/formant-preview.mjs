import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const web = new URL("../web/", import.meta.url);
const html = readFileSync(new URL("formant-preview.html", web), "utf8");
const source = html.match(/<script type="module">([\s\S]*?)<\/script>/)[1];
const readAsset = (name) => readFileSync(new URL("formant-preview-assets/" + name, web));

async function boot({ presets, wrongSize, missing } = {}) {
  const frames = [], handlers = {}, labels = {};
  const select = { value: "0", selectedOptions: [], add(option) { this.selectedOptions.push(option); } };
  const elements = {
    preset: select, morph: { value: "0" }, attack: { value: "64" },
    lcd: {
      getContext: () => ({ drawImage(image, ...rect) { frames.push([image.src.split("/").at(-1), ...rect]); } }),
      setAttribute: (key, value) => { labels[key] = value; },
    },
    controls: { disabled: true, addEventListener: (type, fn) => { handlers[type] = fn; } },
    message: { textContent: "" },
  };
  await runInNewContext("(async () => {" + source + "})()", {
    document: { getElementById: (id) => elements[id] },
    fetch: async () => ({ ok: true, json: async () => presets ?? JSON.parse(readAsset("presets.json")) }),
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
  return { elements, handlers, frames, labels };
}

const ready = await boot();
assert.equal(ready.elements.controls.disabled, false);
assert.equal(ready.elements.preset.selectedOptions.length, 16);
assert.equal(ready.elements.message.textContent, "");
assert.equal(ready.frames.length, 5);
ready.elements.preset.value = "15";
ready.elements.preset.selectedOptions = [ready.elements.preset.selectedOptions[15]];
ready.elements.morph.value = "127";
ready.elements.attack.value = "0";
ready.handlers.input();
assert.deepEqual(ready.frames.slice(-5), [
  ["screen.png", 0, 0],
  ["title.png", 3600, 0, 240, 31, 0, 19, 240, 31],
  ["stage.png", 3360, 714, 224, 102, 8, 50, 224, 102],
  ["vowel.png", 1680, 315, 112, 45, 8, 156, 112, 45],
  ["attack.png", 0, 0, 120, 45, 120, 156, 120, 45],
]);
assert.match(ready.labels["aria-label"], /vowel 127, attack 0$/);

for (const input of [{ wrongSize: "stage.png" }, { presets: ["Only one"] }, { missing: "attack.png" }]) {
  const failed = await boot(input);
  assert.equal(failed.elements.controls.disabled, true, JSON.stringify(input));
  assert.equal(failed.frames.length, 0);
  assert.match(failed.elements.message.textContent, /could not be loaded/);
}

console.log("Formant preview: real atlas dimensions, first/last control values, missing and mismatched assets");
