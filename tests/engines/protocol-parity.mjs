import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {CB_SYSEX_HEADER, FM1_TX, isCbSysex} from "../../web/protocol.js";

const header = readFileSync(new URL("../../firmware/cb-protocol.h", import.meta.url), "utf8");
const body = header.match(/enum cb_cmd_out \{([\s\S]*?)\};/)[1];
const firmware = Object.fromEntries([...body.matchAll(/CB_CMD_OUT_(\w+)\s*=\s*(\d+)/g)].map(([, name, value]) => [name, +value]));
assert.deepEqual({...FM1_TX}, firmware, "web/protocol.js FM1_TX must equal enum cb_cmd_out");
assert.deepEqual([...CB_SYSEX_HEADER], [0xF0, 0x7D, 0x43, 0x42]);
assert.equal(isCbSysex([240, 125, 67, 66, 66, 2, 3, 247], FM1_TX.SLOT_CHOOSE), true);
assert.equal(isCbSysex([240, 125, 67, 66, 73, 247], FM1_TX.SLOT_CHOOSE), false);
assert.equal(isCbSysex([240, 0, 32, 41, 66], FM1_TX.SLOT_CHOOSE), false);
console.log(`web/protocol.js matches all ${Object.keys(firmware).length} FM-1 -> bridge commands.`);
