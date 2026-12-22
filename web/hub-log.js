// The test hub's crossing log, in the browser (docs/LINKED_ROUTE_TESTS.md, "Walk-through on the test hub").
// hubLabel names a message exactly as tests/linked/chain.py's hub_label does, and logLine writes the line
// tests/linked/hub_walkthrough.py writes, so a log taken from the real units (web/hub-listen.html) sets
// beside the simulated one (hub_walkthrough.py --compare). tests/linked/test_hub_walkthrough.py checks
// the two namings agree.

export const HUB_CC = {48: "Mixer pan 1", 56: "kit layout", 75: "Save", 80: "knob 1", 92: "Mixer+Note ARP",
  93: "number button", 94: "slot colour", 95: "Mixer tap", 96: "Tune", 108: "engine button", 109: "slot transport",
  110: "kit bars", 111: "Start", 112: "kit state", 113: "held pad 8", 114: "held pads 1-7", 115: "drum replace",
  116: "kit pad", 118: "record notice", 119: "focus", 120: "section cue"};

const KINDS = {0x80: "note off", 0x90: "note on", 0xA0: "poly pressure", 0xB0: "CC", 0xC0: "program",
  0xD0: "pressure", 0xE0: "pitch bend"};

export function hubLabel(m) {
  const s = m[0];
  if (s === 0xF0) {
    if ([0, 32, 41, 1, 99].every((b, i) => m[i + 1] === b)) return "Novation file/settings SysEx";
    if (m.length > 4 && m[1] === 125 && m[2] === 67 && m[3] === 66) return `CircuitBuddy SysEx ${m[4]}`;
    return "SysEx";
  }
  if (s >= 0xF8) return {0xF8: "clock", 0xFA: "start", 0xFB: "continue", 0xFC: "stop"}[s] || "realtime";
  if (s === 0xAF && m.length > 1) {
    const keys = Object.keys(HUB_CC).map(Number).filter(k => k <= m[1]);
    const base = keys.length ? Math.max(...keys) : null;
    let name = HUB_CC[m[1]] || "";
    if (!name && [48, 56, 80].includes(base) && m[1] - base < 11) name = `${HUB_CC[base]} +${m[1] - base}`;
    return `Buddy Grid AF ${m[1]} ${name}`.trimEnd();
  }
  if (s === 0xAD) return "roll snapshot";
  return (KINDS[s & 0xF0] || "") + ` ch ${(s & 15) + 1}`;
}

const hex = m => [...m.slice(0, 24)].map(b => b.toString(16).padStart(2, "0")).join(" ") + (m.length > 24 ? " ..." : "");

/** One message, one line: "   1234 ms R->F af 5f 01  Buddy Grid AF 95 Mixer tap". */
export function logLine(ms, way, m) {
  return `${String(Math.round(ms)).padStart(7)} ms ${way} ${hex(m)}  ${hubLabel(m)}`;
}

/** A step header, as hub_walkthrough.py writes one. */
export function stepHeader(n, step) {
  return `## step ${n} ${step.id}: ${step.do}`;
}

/** A log that keeps clocks as a count per step, as the simulated log does. */
export class HubLog {
  constructor(now = () => performance.now()) {
    this.now = now;
    this.start = now();
    this.lines = [];
    this.clocks = 0;
  }
  flushClocks() {
    if (this.clocks) this.lines.push(`#  ${this.clocks} clocks (not listed)`);
    this.clocks = 0;
  }
  add(way, data) {
    const m = [...data];
    if (m[0] === 0xF8) { this.clocks++; return null; }
    const line = logLine(this.now() - this.start, way, m);
    this.lines.push(line);
    return line;
  }
  note(text) { this.flushClocks(); this.lines.push(text); }
  text() { this.flushClocks(); return this.lines.join("\n") + "\n"; }
}
