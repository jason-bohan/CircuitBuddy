import assert from "node:assert/strict";
import test from "node:test";
import { CB_SYSEX_HEADER, cbSysex, encode7bit21, encodeAsciiLabel, clampInt } from "../../web/sysex.js";

test("CB_SYSEX_HEADER and cbSysex frame CircuitBuddy SysEx packets", () => {
  assert.deepEqual(CB_SYSEX_HEADER, [240, 125, 67, 66]);
  assert.ok(Object.isFrozen(CB_SYSEX_HEADER));
  assert.deepEqual(cbSysex(55, 127), [240, 125, 67, 66, 55, 127, 247]);
  assert.deepEqual(cbSysex(104, 2), [240, 125, 67, 66, 104, 2, 247]);
});

test("encode7bit21 splits 21-bit integers into 3 little-endian 7-bit bytes", () => {
  assert.deepEqual(encode7bit21(0), [0, 0, 0]);
  assert.deepEqual(encode7bit21(160), [32, 1, 0]);
  assert.deepEqual(encode7bit21(32768), [0, 0, 2]);
  assert.deepEqual(encode7bit21(0x1fffff), [127, 127, 127]);
});

test("encodeAsciiLabel sanitizes non-printable ASCII and truncates to maxLen", () => {
  assert.deepEqual(encodeAsciiLabel("Hi!\n\x7f", 10), [72, 105, 33, 63, 63]);
  assert.deepEqual(encodeAsciiLabel("abcdef", 3), [97, 98, 99]);
  assert.deepEqual(encodeAsciiLabel("ok"), [111, 107]);
});

test("clampInt rounds and clamps numbers to [lo, hi]", () => {
  assert.equal(clampInt(5.6, 0, 10), 6);
  assert.equal(clampInt(-3, 0, 10), 0);
  assert.equal(clampInt(15, 0, 10), 10);
  assert.equal(clampInt(undefined, -5, 5), 0);
  assert.equal(clampInt(NaN, 1, 5), 1);
});
