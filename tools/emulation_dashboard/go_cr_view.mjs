// Runs the bridge's own Go CR uploader (jacquardPort(...).view in
// web/jacquard-record.js) against a Rhythm reached over JSON lines (#542).
// argv[2]: the view, as JSON {slot, base, page, notes}.
// stdin:  {"midi": [bytes]} for every message the Rhythm sends.
// stdout: {"send": [bytes]} for every message the uploader sends, then
//         {"done": true} or {"error": "..."}.
import {createInterface} from "node:readline";
import {jacquardPort} from "../../web/jacquard-record.js";

const listeners = new Set();
const input = {
  addEventListener: (type, fn) => { if (type === "midimessage") listeners.add(fn); },
  removeEventListener: (type, fn) => { if (type === "midimessage") listeners.delete(fn); },
};
const output = {send: bytes => process.stdout.write(JSON.stringify({send: Array.from(bytes)}) + "\n")};

createInterface({input: process.stdin}).on("line", line => {
  if (!line.trim()) return;
  const {midi} = JSON.parse(line);
  if (midi) for (const fn of [...listeners]) fn({data: Uint8Array.from(midi)});
});

const view = JSON.parse(process.argv[2]);
jacquardPort(input, output).view(view).then(
  () => { process.stdout.write(JSON.stringify({done: true}) + "\n"); process.exit(0); },
  error => { process.stdout.write(JSON.stringify({error: error.message}) + "\n"); process.exit(0); });
