import {CB_SYSEX_HEADER, cbSysex} from "./sysex.js";
// The FM-1 owns the octave. Its reply drives both the primary WTS and the assigned synth lanes.
export function splitKeyboard(send, recordPrimary, replay, report = () => {}, playPrimary = send) {
  const held = new Map();
  let slot = -1, octave = 2;
  let waiting = false, timer;
  const queued = [];
  function drain() {
    clearTimeout(timer);
    waiting = false;
    while (!waiting && queued.length) replay(queued.shift());
  }
  function select(next) {
    if (next === slot) return;
    clearTimeout(timer); waiting=false; queued.length=0;
    for (const pitch of held.values()) primary(pitch, 0);
    held.clear();
    if ((slot >= 0) !== (next >= 0)) send(cbSysex(102,Number(next >= 0)));
    slot = next;
  }
  function primary(pitch, velocity) {
    const message = [velocity ? 158 : 142, pitch, velocity];
    playPrimary(message);
    recordPrimary(message);
  }
  return {
    rack(data) {
      const index = Array.from({length:8}, (_, i) => i).find(i =>
        data[3*i+2] === 2 && [2,4,5,6,7,8].includes(data[3*i]));
      select(index ?? -1);
    },
    octaveReport(data) {
      if (data.length === 7 && CB_SYSEX_HEADER.every((b,i) => data[i] === b) &&
          data[4] === 88 && data[5] <= 4 && data[6] === 247) octave = data[5];
    },
    acknowledged(data) {
      if (waiting && data.length === 7 && CB_SYSEX_HEADER.every((b,i) => data[i] === b) &&
          data[4] === 102 && data[5] === 4 && data[6] === 247) drain();
    },
    receive(data) {
      if (data.length !== 3 || data[0] !== 165) return false;
      const [,key,velocity] = data;
      // Keep pad and arrow order across the USB round trip. Clocks and other lanes keep flowing.
      if (waiting) {
        queued.push(Array.from(data));
        return true;
      }
      if (key === 127) {
        if (slot >= 0 && (velocity === 63 || velocity === 65)) {
          waiting = true;
          timer = setTimeout(() => {
            report("FM-1 octave did not acknowledge. Check the linked-keyboard build.");
            drain();
          }, 180);
          send(cbSysex(102,velocity === 65 ? 3 : 2));
        }
        return true;
      }
      if (slot !== 1) return false; // Assigned lanes already route and record their own keys.
      if (key < 24 || key > 48) return true;
      if (velocity) {
        if (held.has(key)) return true;
        const pitch = 29 + 12 * (octave - 2) + key - 24;
        if (pitch < 29) return true;
        held.set(key,pitch);
        primary(pitch,velocity);
      } else if (held.has(key)) {
        primary(held.get(key),0);
        held.delete(key);
      }
      return true;
    },
    close() { select(-1); }
  };
}
