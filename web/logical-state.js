// SPDX-License-Identifier: MPL-2.0
// The second screen's decoder in JavaScript: the same rules as ios/CircuitBuddyDisplay/LogicalState.c
// (docs/SECOND_SCREEN.md). tests/logical-state.mjs checks both decode the same streams identically.
export const LOGICAL_REQUEST = Uint8Array.of(0xF0, 0x7D, 0x46, 0x53, 0x02, 0xF7);
export const MSG = {HELLO: 0x10, PAGE: 0x11, TITLE: 0x12, KNOBS: 0x13, TRANSPORT: 0x14, STATUS: 0x15, ENGINE: 0x16,
  MARKERS: 0x20, PEAKS: 0x21, CURSOR: 0x22, DESTINATION: 0x23, VIEW: 0x24, PHRASE: 0x30, RACK: 0x31, KIT: 0x32, PADPEAKS: 0x33, PADNAME: 0x34, BUDDY: 0x35};
export const CURSOR_NONE = 0x3FFF;
// Buddy Play's 81 presets fall into Play's six categories, one Rhythm pack each
// (tools/stage_buddy_play.py), in firmware/buddy-play-names.h order: [category, first preset].
// BUDDY carries the preset, so the category needs no FM-1 bytes; the pack number differs per card.
export const BUDDY_CATEGORIES = [["Lead", 0], ["Bass", 10], ["Pad", 25], ["Keys", 46], ["SFX", 59], ["Kits", 71]];
export function buddyCategory(preset) {
  if (!(preset >= 0 && preset <= 80)) return "";
  return BUDDY_CATEGORIES.findLast(([, first]) => preset >= first)[0];
}
const PHRASE_NOTES = 512;

export function createState() {
  return {logical: false, version: 0, features: 0, page: 0, track: 0, engine: 0, revision: 0, title: "",
    k1: [0, 0, 0], k2: [0, 0, 0], synth: null, buddy: null, has_status: false, cpu_pct: 0, xruns: 0, wave_read: null, playing: false, record_mode: 0, bar_origin: 0, bar: 0, step: 0, tick: 0, bpm_x10: 0,
    trim: [0, 0], loop: [0, 0], active_pair: 0, fine: false, duration_ms: 0, peaks: [], cursor: CURSOR_NONE,
    view: [0,16383], dest: {pad: 0, name: 0, state: 0}, phrase_track: 0, phrase_bars: 0, notes: [],
    rack: Array.from({length: 8}, () => [0, 0, 0]), kit_held: 0, kit_hit: 0, kit_selected: 0, kit_colour: [0, 1, 2, 3, 4, 5, 6, 7],
    kit_name: Array(8).fill(""), kit_wave: Array(8).fill(null),
    updates: 0, _buf: [], _in: false};
}

const u14 = (p, i) => p[i] | p[i + 1] << 7;

const u28 = (p,i) => u14(p,i) + 16384*u14(p,i+2);

function apply(s, cmd, p) {
  const n = p.length;
  switch (cmd) {
    case MSG.HELLO: if (n < 2) return false; s.logical = true; s.version = p[0]; s.features = p[1]; return true;
    case MSG.PAGE: {
      if (n < 5) return false;
      const rev = u14(p, 3);
      if (rev !== s.revision || s.page !== p[0] || s.track !== p[1]) { s.peaks = []; s.notes = []; s.title = ""; s.cursor = CURSOR_NONE; s.view = [0,16383];
        s.kit_name.fill(""); s.kit_wave.fill(null);
        s.trim=[0,0]; s.loop=[0,0]; s.active_pair=s.duration_ms=s.phrase_track=s.phrase_bars=s.kit_held=0; s.fine=false;
        s.k1=[0,0,0]; s.k2=[0,0,0]; s.dest={pad:0,name:0,state:0};
        s.synth = null; s.buddy = null;
      }
      s.page = p[0]; s.track = p[1]; s.engine = p[2]; s.revision = rev; return true;
    }
    case MSG.TITLE: {
      if (n < 1) return false;
      const at = p[0] * 40;
      if (at + n - 1 > 80) return false;
      s.title = s.title.slice(0, at).padEnd(at, " ") + String.fromCharCode(...p.slice(1)); return true;
    }
    case MSG.KNOBS: if (n < 8) return false; s.k1 = [p[0], p[1], u14(p, 2)]; s.k2 = [p[4], p[5], u14(p, 6)];
      if (n === 16) { s.k1[2]=u28(p,8); s.k2[2]=u28(p,12); } return true;
    case MSG.TRANSPORT:
      if (n < 7 || p[2] >= 16 || p[3] >= 96) return false;
      s.playing = !!(p[0] & 1); s.record_mode = p[0] >> 1; s.bar_origin = n === 10 ? (u14(p,7)+p[9]*16384)*64 : 0; s.bar = p[1]; s.step = p[2]; s.tick = p[3]; s.bpm_x10 = u14(p, 4);
      return true;
    case MSG.ENGINE:
      if (n < 7 || p[1] > 3 || p[5] > 1 || p[6] > 3) return false;
      s.synth = {scan: p[0], chorus: p[1], tone: p[2], cutoff: p[3], resonance: p[4], poly: p[5], arp: p[6]};
      s.synth.chord = n >= 11 && p[7] < 10 && p[8] < 4 && p[9] < 4 && (p[10] === 0 || (p[10] >= 29 && p[10] <= 103))
        ? {quality: p[7], voicing: p[8], strum: p[9], root: p[10]} : null;
      s.synth.fm = n >= 15 && p[11] < 8 && p[12] < 128 && p[13] < 128 && p[14] < 128
        ? {ratio: p[11], depth: p[12], feedback: p[13], decay: p[14]} : null;
      if (s.engine === 7) s.synth.organ = n >= 17 && p[15] < 4 && p[16] < 128
        ? {stops: p[15], speed: p[16]} : null;
      // Bytes 17-23, Bass page only: env mod, decay, accent, drive, wave, slide, preset (16: Custom).
      if (s.engine === 4) s.synth.bass = n >= 24 && p.slice(17, 23).every(v => v < 128) && p[23] <= 16
        ? {envmod: p[17], decay: p[18], accent: p[19], drive: p[20], wave: p[21], slide: p[22], preset: p[23]} : null;
      return true;
    case MSG.STATUS:
      if (n < 5) return false;
      s.has_status = true; s.cpu_pct = p[0]; s.xruns = u14(p, 1);
      // Optional timing extension is independent of the page and absent on older firmware.
      s.wave_read = n === 12 && p[5] >= 1 && p[5] <= 3
        ? {phase:p[5], ms:p[5] === 2 ? u28(p,6) : 0, misses:p[5] === 2 ? u14(p,10) : 0} : null;
      return true;
    case MSG.MARKERS:
      if (n < 11 || u14(p,0) >= u14(p,2) || u14(p,4) >= u14(p,6)) return false;
      s.trim = [u14(p, 0), u14(p, 2)]; s.loop = [u14(p, 4), u14(p, 6)];
      s.active_pair = p[8] & 1; s.fine = !!(p[8] >> 1 & 1); s.duration_ms = n === 15 ? u28(p,11) : u14(p,9);
      return true;
    case MSG.VIEW:
      if (n !== 4 || u14(p,0) >= u14(p,2)) return false;
      s.view = [u14(p,0),u14(p,2)]; s.peaks = []; return true;
    case MSG.PEAKS: {
      if (n < 1 || (n - 1) % 2) return false;
      const first = p[0], count = (n - 1) / 2;
      if (first + count > 100 || first > s.peaks.length) return false;
      for (let i = 0; i < count; i++) s.peaks[first + i] = [p[1 + 2 * i], p[2 + 2 * i]];
      return true;
    }
    case MSG.CURSOR: if (n < 2) return false; s.cursor = u14(p, 0); return true;
    case MSG.DESTINATION: if (n < 3 || p[0] < 1 || p[0] > 8) return false; s.dest = {pad: p[0], name: p[1], state: p[2]}; return true;
    case MSG.PHRASE: {
      if (n < 3 || (n - 3) % 7 || p[1] < 1) return false;
      const bar = p[2] & 63, more = p[2] >> 6 & 1, lo = bar * 96, hi = lo + 96;
      if (bar >= p[1]) return false;
      if (p[0] !== s.phrase_track) s.notes = [];
      s.phrase_track = p[0]; s.phrase_bars = p[1];
      s.notes = s.notes.filter(m => m[0] < p[1]*96 && (more || m[0] < lo || m[0] >= hi));
      for (let i = 3; i + 7 <= n && s.notes.length < PHRASE_NOTES; i += 7) {
        const m = [u14(p, i), u14(p, i + 2), p[i + 4], p[i + 5], p[i + 6]];
        if (m[0] < lo || m[0] >= hi || m[2] < 29 || m[2] > 103 || !m[1]) continue;
        s.notes.push(m);
      }
      return true;
    }
    case MSG.RACK:
      if (n < 24) return false;
      for (let t = 0; t < 8; t++) s.rack[t] = [p[3 * t], p[3 * t + 1], p[3 * t + 2] & 3];
      return true;
    case MSG.BUDDY: {
      if (n !== 48 || s.page !== 18 || u14(p,0) !== s.revision ||
          (p[2] > 80 && p[2] !== 127) || p[3] >= 5 || p[4] >= 20 || p[5] > 7 ||
          (p[6] > 31 && p[6] !== 127) || ![2,12].includes(p[7]) || !u14(p,8) || p[11] > 1) return false;
      const mask=u14(p,10), knobs=p.slice(12,32), phases=p.slice(32,40), pitches=p.slice(40,48);
      if (knobs.slice(14,19).some(v=>v!==0 && v!==127) || ![0,63,127].includes(knobs[19])) return false;
      for (let i=0;i<8;i++) {
        if (phases[i]>3 || (!!(mask&(1<<i)) !== (phases[i]!==0)) ||
            (phases[i]>=2 ? pitches[i]<29 || pitches[i]>103 : pitches[i]!==0)) return false;
      }
      s.buddy={preset:p[2],page:p[3],focus:p[4],flags:p[5],pack:p[6],pitchRange:p[7],modMs:u14(p,8),
        mask,knobs,phases,pitches};
      return true;
    }
    case MSG.PADNAME:
      if (s.page!==11 || n<1 || n>49 || p[0]>=8 || p.slice(1).some(v=>v<32 || v>126)) return false;
      s.kit_name[p[0]]=String.fromCharCode(...p.slice(1)); return true;
    case MSG.PADPEAKS:
      if (s.page!==11 || n!==33 || p[0]>=8) return false;
      for (let i=1;i<n;i+=2) if (p[i]>p[i+1]) return false;
      s.kit_wave[p[0]]=Array.from({length:16},(_,i)=>[p[1+2*i],p[2+2*i]]); return true;
    case MSG.KIT:
      if (n < 11 || p[2] > 7) return false;
      s.kit_held = p[0] | (p[1] & 1) << 7; s.kit_hit = p[1] >> 1 & 7; s.kit_selected = p[2]; s.kit_colour = [...p.slice(3, 11)];
      return true;
  }
  return false;
}

// Accept arbitrarily split MIDI bytes; returns how many messages were applied.
export function receive(s, bytes) {
  let applied = 0;
  for (const b of bytes) {
    if (b >= 0xF8) continue;
    if (b === 0xF0) { s._in = true; s._buf = []; continue; }
    if (!s._in) continue;
    if (b === 0xF7) {
      s._in = false;
      const m = s._buf;
      if (m.length >= 4 && m[0] === 0x7D && m[1] === 0x46 && m[2] === 0x53 && m[3] >= 0x10 && apply(s, m[3], m.slice(4))) { applied++; s.updates++; }
      continue;
    }
    if (b & 0x80) { s._in = false; continue; }
    if (s._buf.length < 64) s._buf.push(b); else s._in = false;
  }
  return applied;
}
