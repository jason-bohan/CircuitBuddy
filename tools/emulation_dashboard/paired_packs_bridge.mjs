// Terminal MIDI ports for the same Packs controller used by the browser.
// stdin carries host requests and genuine guest MIDI. stdout carries replies
// and requests to be forwarded to the disposable guest.
import {createInterface} from "node:readline";
import {rhythmPacksBridge} from "../../web/rhythm-packs-bridge.js";
import {rhythmDirectory} from "../../web/rhythm-sample.js";

const write = (port, bytes) => process.stdout.write(JSON.stringify({port, bytes}) + "\n");
const input = Object.assign(new EventTarget(), {state: "connected", open: async () => {}});
const output = {state: "connected", open: async () => {}, send: bytes => write("rhythm", bytes)};
// One private guest and one card reader per process. Expose the Web Locks
// callback used by rhythmDirectory in Node versions without Web Locks.
if (!globalThis.navigator) Object.defineProperty(globalThis, "navigator", {value: {}});
if (!navigator.locks) Object.defineProperty(navigator, "locks", {value: {request: (_, read) => read()}});
// The user may have started playback even when its USB notification was lost.
// Only a fresh guest Stop admits a read after another transport gesture.
let needsStop = false;
const bridge = rhythmPacksBridge({
  send: bytes => write("fm1", bytes),
  async readCatalogue(pair, permit) {
    try {
      return await rhythmDirectory(null, undefined, {pair, permit});
    } catch (error) {
      if (error.code === "RHYTHM_DIRECTORY_BEGIN_REFUSED") {
        process.stdout.write(JSON.stringify({port: "directory-error", code: error.reasonCode}) + "\n");
      }
      throw error;
    }
  },
  canScan: () => !needsStop,
});
bridge.attach(input, output);
const lines = createInterface({input: process.stdin});
for await (const line of lines) {
  const message = JSON.parse(line);
  if (message.port === "transport-request") {
    needsStop = true;
  } else if (message.port === "fm1") {
    if (!bridge.packet(message.bytes)) throw Error("Expected an FM-1 Packs request");
  } else if (message.port === "rhythm") {
    const data = Uint8Array.from(message.bytes);
    if (data.length === 1 && data[0] === 252) needsStop = false;
    bridge.observe(input, data);
    input.dispatchEvent(Object.assign(new Event("midimessage"), {data}));
  }
}
