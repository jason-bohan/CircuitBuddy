/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_PROTOCOL_H
#define CB_PROTOCOL_H

#include <stdint.h>

/* Shared CircuitBuddy firmware protocol constants, directional SysEx command IDs,
 * MIDI realtime / Buddy Grid control constants, RUSE v1 project offsets, and
 * unified FM-1 overlay layout IDs. Single-TU header: no static data or RAM cost. */

/* SysEx framing & manufacturer IDs */
enum {
    CB_SYSEX_START = 0xF0u,
    CB_SYSEX_END   = 0xF7u,
    CB_SYSEX_MFR   = 0x7Du,
    CB_SYSEX_ID0   = 0x43u, /* 'C' */
    CB_SYSEX_ID1   = 0x42u, /* 'B' */
    CB_FS_ID0      = 0x46u, /* 'F' (phone/second-screen display) */
    CB_FS_ID1      = 0x53u, /* 'S' */
};

/* MIDI System Realtime status bytes */
enum {
    CB_MIDI_RT_CLOCK    = 248u,
    CB_MIDI_RT_START    = 250u,
    CB_MIDI_RT_CONTINUE = 251u,
    CB_MIDI_RT_STOP     = 252u,
};

/* Buddy Grid polyphonic-pressure channel status bytes & 0xAF control keys */
enum {
    CB_GRID_KNOB_STATUS = 0xA5u,
    CB_GRID_NOTE_MIN    = 0xA6u,
    CB_GRID_ROLL_STATUS = 0xADu,
    CB_GRID_CTRL_STATUS = 0xAFu,
};

enum {
    CB_AF_KIT_PAD_FIRST   = 48u,
    CB_AF_KIT_PAD_LAST    = 55u,
    CB_AF_APPLIED_PROJECT = 67u, /* Buddy Grid: applied slot | load parity << 6 (#1048) */
    CB_AF_PARKING_KEY     = 75u,
    CB_AF_BP_STEP_FIRST   = 80u,
    CB_AF_BP_STEP_LAST    = 95u,
    CB_AF_ASSIGN_KEY      = 108u,
    CB_AF_REC_KEY         = 109u,
    CB_AF_MIXER_VOL       = 113u,
    CB_AF_MIXER_MUTE      = 114u,
    CB_AF_MIXER_SELECT    = 116u,
    CB_AF_BASS_REC_KEY    = 118u,
    CB_AF_TRACK_FOCUS_KEY = 119u,
    CB_AF_SECTION_CUE_KEY = 120u,
};

/* Rack / track engine kind identifiers (0 = unassigned) */
enum cb_engine_kind {
    CB_ENGINE_NONE     = 0,
    CB_ENGINE_DRUM     = 1,
    CB_ENGINE_WTS      = 2,
    CB_ENGINE_RESAMPLE = 3,
    CB_ENGINE_BASS     = 4,
    CB_ENGINE_CHORD    = 5,
    CB_ENGINE_FM       = 6,
    CB_ENGINE_ORGAN    = 7,
    CB_ENGINE_FORMANT  = 8,
};

/* Incoming CircuitBuddy SysEx commands (Bridge -> FM-1, p[3] after 7D 43 42).
 * Note: IDs 55, 56, 82, 88, 91, and 92 are directional and carry different
 * meanings in enum cb_cmd_out (FM-1 -> Bridge). */
enum cb_cmd_in {
    CB_CMD_IN_HELLO          = 5,
    CB_CMD_IN_KEEPALIVE      = 18,
    CB_CMD_IN_DIR_ENTRY      = 32,
    CB_CMD_IN_SAMPLE_HEADER  = 33,
    CB_CMD_IN_SAMPLE_CHUNK   = 34,
    CB_CMD_IN_TRANSFER_DONE  = 35,
    CB_CMD_IN_TRANSFER_ERR   = 36,
    CB_CMD_IN_DIR_PAGE       = 37,
    CB_CMD_IN_TAKE_READ      = 49,
    CB_CMD_IN_SAVE_STATUS    = 51,
    CB_CMD_IN_DRUM_OPEN      = 52,
    CB_CMD_IN_DRUM_TRIM      = 53,
    CB_CMD_IN_KIT_RETIRE     = 55, /* out 55 = SAMPLE_AUDITION */
    CB_CMD_IN_KIT_ALLOC      = 56, /* out 56 = SAMPLE_CHANGE */
    CB_CMD_IN_LIVE_ROLL      = 57,
    CB_CMD_IN_KIT_PCM        = 58,
    CB_CMD_IN_KIT_MAP        = 59,
    CB_CMD_IN_KIT_HIT_STATE  = 61,
    CB_CMD_IN_KIT_FLAGS      = 62,
    CB_CMD_IN_KIT_LAYOUT     = 63,
    CB_CMD_IN_ROLL_SEGMENTS  = 64,
    CB_CMD_IN_SLOT_FOCUS     = 65,
    CB_CMD_IN_SLOT_OPEN      = 67,
    CB_CMD_IN_CROP_STATUS    = 70,
    CB_CMD_IN_BASS_PATCH     = 72,
    CB_CMD_IN_TRACK_ASSIGN   = 74,
    CB_CMD_IN_LANE_TAKE_READ = 76,
    CB_CMD_IN_CLIP_HYDRATE   = 78,
    CB_CMD_IN_PROJECT_CHANGE = 80,
    CB_CMD_IN_WTS_PATCH      = 81,
    CB_CMD_IN_WTS_CC         = 82, /* bidirectional */
    CB_CMD_IN_ROLL_DETAIL    = 86,
    CB_CMD_IN_RACK_STATE     = 87,
    CB_CMD_IN_KIT_HIT        = 88, /* out 88 = OCTAVE */
    CB_CMD_IN_ZOOM_PEAKS     = 91, /* out 91 = ROLL_GO_CR */
    CB_CMD_IN_FM_PATCH       = 92, /* out 92 = KIT_PEAK_REQ */
    CB_CMD_IN_KIT_PEAKS      = 93,
    CB_CMD_IN_KIT_PROJECT    = 94,
    CB_CMD_IN_CHORD_PATCH    = 96,
    CB_CMD_IN_ORGAN_PATCH    = 98,
    CB_CMD_IN_ORGAN_SPEED    = 100,
    CB_CMD_IN_ORGAN_DELTA    = 101,
    CB_CMD_IN_SPLIT_KEYBOARD = 102,
    CB_CMD_IN_FORMANT        = 104,
    CB_CMD_IN_MIXER          = 107,
    CB_CMD_IN_BAND_OR_READOUT= 108,
    CB_CMD_IN_ARP            = 109,
    CB_CMD_IN_RECORD_STATE   = 110,
    CB_CMD_IN_LIVE_PACKS     = 113,
};

/* Outgoing CircuitBuddy SysEx commands (FM-1 -> Bridge, byte [4] after F0 7D 43 42). */
enum cb_cmd_out {
    CB_CMD_OUT_REQUEST        = 16,
    CB_CMD_OUT_ACK            = 17,
    CB_CMD_OUT_TAKE_SAVE      = 48,
    CB_CMD_OUT_TAKE_CHUNK     = 50,
    CB_CMD_OUT_DRUM_EDIT      = 54,
    CB_CMD_OUT_SAMPLE_AUDITION= 55, /* in 55 = KIT_RETIRE */
    CB_CMD_OUT_SAMPLE_CHANGE  = 56, /* in 56 = KIT_ALLOC */
    CB_CMD_OUT_KIT_SELECT     = 60,
    CB_CMD_OUT_SLOT_CHOOSE    = 66,
    CB_CMD_OUT_CROP_REQUEST   = 69,
    CB_CMD_OUT_BASS_PATCH     = 73,
    CB_CMD_OUT_TAKE_READY     = 75,
    CB_CMD_OUT_CLIP_ACK       = 79,
    CB_CMD_OUT_WTS_CC         = 82, /* bidirectional */
    CB_CMD_OUT_CAPABILITY     = 83,
    CB_CMD_OUT_FM_PATCH       = 84,
    CB_CMD_OUT_ROLL_CLEAR_LOCK= 85,
    CB_CMD_OUT_OCTAVE         = 88, /* in 88 = KIT_HIT */
    CB_CMD_OUT_ROLL_LOCK      = 89,
    CB_CMD_OUT_ZOOM_OR_PICK   = 90, /* 14 B zoom peak req, or 8-9 B roll pick */
    CB_CMD_OUT_ROLL_GO_CR     = 91, /* in 91 = ZOOM_PEAKS */
    CB_CMD_OUT_KIT_PEAK_REQ   = 92, /* in 92 = FM_PATCH */
    CB_CMD_OUT_CHORD_PATCH    = 95,
    CB_CMD_OUT_ORGAN_PATCH    = 97,
    CB_CMD_OUT_LOCAL_ORGAN    = 99,
    CB_CMD_OUT_SPLIT_ACK      = 102,
    CB_CMD_OUT_FORMANT_CTRL   = 105,
    CB_CMD_OUT_VIEW_CAP       = 106,
    CB_CMD_OUT_MIXER          = 107,
    CB_CMD_OUT_ARP            = 109,
    CB_CMD_OUT_WTS_UNISON     = 111,
    CB_CMD_OUT_LIVE_PACKS     = 113,
};

/* Circuit Rhythm RUSE v1 project file layout */
enum {
    CB_RUSE_PROJECT_SIZE     = 0x29484u,
    CB_RUSE_SAMPLE_SLOTS_OFF = 0x28CECu,
    CB_RUSE_SAMPLE_SLOTS_END = 0x28CF4u,
    CB_RUSE_TRACK_PARAMS_OFF = 0x28D21u,
    CB_RUSE_TRACK_STRIDE     = 41u,
    CB_RUSE_PARAM_START      = 0u,
    CB_RUSE_PARAM_LENGTH     = 1u,
    CB_RUSE_PARAM_LEVEL      = 15u,
    CB_RUSE_TRACK8_TUNE_REL  = 6u * 41u + 40u,
};

/* Unified FM-1 full-screen overlay layout sentinels (stored in panel_last_layout).
 * Distinct values prevent stale-frame skips when switching between overlays. */
enum cb_overlay_layout {
    CB_LAYOUT_MIXER        = 0x4000u,
    CB_LAYOUT_FM1_SETTINGS = 0x4001u,
    CB_LAYOUT_ARP          = 0x4002u,
    CB_LAYOUT_TRACK_FX     = 0x4003u,
    CB_LAYOUT_T2_PICKER    = 0x4004u,
    CB_LAYOUT_LIVE_PACKS   = 0x4005u,
    CB_LAYOUT_LIVE_MODULES = 0x4006u,
    CB_LAYOUT_VISUALIZER   = 0x4007u,
    CB_LAYOUT_KIT_FX       = 0x4008u,
};

#endif
