// CircuitBuddy SysEx vocabulary shared by the bridge pages: F0 7D 43 42 <command> ... F7.
// Command numbers mirror firmware/cb-protocol.h (tests/engines/protocol-parity.mjs keeps them equal).

export const CB_SYSEX_HEADER = Object.freeze([240, 125, 67, 66]);

/** Commands the FM-1 sends to the bridge (enum cb_cmd_out in firmware/cb-protocol.h). */
export const FM1_TX = Object.freeze({
  REQUEST: 16, ACK: 17, TAKE_SAVE: 48, TAKE_CHUNK: 50, DRUM_EDIT: 54, SAMPLE_AUDITION: 55,
  SAMPLE_CHANGE: 56, KIT_SELECT: 60, SLOT_CHOOSE: 66, CROP_REQUEST: 69, BASS_PATCH: 73,
  TAKE_READY: 75, CLIP_ACK: 79, WTS_CC: 82, CAPABILITY: 83, FM_PATCH: 84, ROLL_CLEAR_LOCK: 85,
  OCTAVE: 88, ROLL_LOCK: 89, ZOOM_OR_PICK: 90, ROLL_GO_CR: 91, KIT_PEAK_REQ: 92, CHORD_PATCH: 95,
  ORGAN_PATCH: 97, LOCAL_ORGAN: 99, SPLIT_ACK: 102, FORMANT_CTRL: 105, VIEW_CAP: 106, MIXER: 107,
  ARP: 109, WTS_UNISON: 111, LIVE_PACKS: 113,
});

/** True when bytes start with the CircuitBuddy header followed by command. */
export const isCbSysex = (bytes, command) =>
  CB_SYSEX_HEADER.every((byte, i) => bytes[i] === byte) && bytes[4] === command;
