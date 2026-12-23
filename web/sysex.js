export const CB_SYSEX_HEADER = Object.freeze([240, 125, 67, 66]);

export const cbSysex = (cmd, ...bytes) => [...CB_SYSEX_HEADER, cmd, ...bytes, 247];

export const encode7bit21 = (n) => [n & 127, (n >> 7) & 127, (n >> 14) & 127];

export const encodeAsciiLabel = (str, maxLen) => {
  const s = maxLen === undefined ? String(str) : String(str).slice(0, maxLen);
  return Array.from(s, (ch) => {
    const c = ch.charCodeAt(0);
    return c >= 32 && c < 127 ? c : 63;
  });
};

export const clampInt = (v, lo, hi) => Math.max(lo, Math.min(hi, Math.round(Number(v) || 0)));
