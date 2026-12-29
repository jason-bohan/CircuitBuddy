/* SPDX-License-Identifier: MPL-2.0 */
/* Logical second screen: decode the FM-1's state messages (docs/SECOND_SCREEN.md).
 * Plain C so the decoder runs and is tested on any laptop; the iPhone views draw
 * from CBLogicalState. */
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "LogicalPages.h"

enum {
    CB_LOGICAL_REQUEST = 0x02, /* phone -> FM-1: F0 7D 46 53 02 F7 */
    CB_MSG_HELLO = 0x10, CB_MSG_PAGE, CB_MSG_TITLE, CB_MSG_KNOBS, CB_MSG_TRANSPORT, CB_MSG_STATUS, CB_MSG_ENGINE,
    CB_MSG_MARKERS = 0x20, CB_MSG_PEAKS, CB_MSG_CURSOR, CB_MSG_DESTINATION, CB_MSG_VIEW,
    CB_MSG_PHRASE = 0x30, CB_MSG_RACK, CB_MSG_KIT, CB_MSG_PADPEAKS, CB_MSG_PADNAME, CB_MSG_BUDDY,
    CB_MSG_DIAG, /* opt-in diagnostic viewer only; normal display ignores it */
};
enum { CB_PEAK_BINS = 100, CB_TITLE_MAX = 80, CB_PHRASE_NOTES = 512, CB_TRACKS = 8 };
enum { CB_CURSOR_NONE = 0x3FFF };
enum { CB_TRACK_EMPTY, CB_TRACK_ACTIVE, CB_TRACK_SELECTED, CB_TRACK_MUTED };

typedef struct { uint16_t start, length; uint8_t pitch, velocity, flags; } CBNote; /* ticks: 96 per bar */
enum { CB_NOTE_ATTACK = 1, CB_NOTE_CHORD = 2 };

typedef struct {
    bool logical;                 /* a HELLO arrived: draw from this state, not pixels */
    uint8_t version, features;
    uint8_t page, track, engine;
    uint16_t revision;            /* PAGE revision; fragments of other revisions are dropped */
    char title[CB_TITLE_MAX + 1];
    uint8_t k1_label, k1_value, k2_label, k2_value;
    uint32_t k1_number, k2_number; /* what the strip prints, e.g. ms */
    uint32_t bar_origin; bool playing; uint8_t record_mode; uint8_t bar, step, tick; uint16_t bpm_x10;
    bool has_engine; uint8_t scan, chorus, tone, cutoff, resonance, poly, arp; /* ENGINE: WTS and Bass settings */
    bool has_chord; uint8_t chord_quality, chord_voicing, chord_strum, chord_root; /* ENGINE bytes 7-10; root 0 = none held */
    bool has_organ; uint8_t organ_stops, organ_speed;  /* ENGINE bytes 15–16 when engine == Organ */
    bool has_fm; uint8_t fm_ratio, fm_depth, fm_feedback, fm_decay;               /* ENGINE bytes 11-14; ratio is an index 0-7 */
    bool has_bass; uint8_t bass_envmod, bass_decay, bass_accent, bass_drive, bass_wave, bass_slide, bass_preset; /* ENGINE bytes 17-23 when engine == Bass; preset 0-15, 16 = Custom */
    bool has_buddy;
    uint8_t buddy_preset, buddy_page, buddy_focus, buddy_flags, buddy_pack, buddy_pitch_range;
    uint16_t buddy_mod_ms, buddy_mask;
    uint8_t buddy_knobs[20], buddy_phases[8], buddy_pitches[8];
    bool has_status; uint8_t cpu_pct; uint16_t xruns;   /* FM-1 audio load, % of render budget; dropouts since boot */
    uint8_t wave_read_phase; uint32_t wave_read_ms; uint16_t wave_read_misses; /* optional STATUS tail, 0 absent */
    uint16_t trim_in, trim_out, loop_in, loop_out; uint32_t duration_ms; uint8_t active_pair; bool fine;
    uint8_t peaks[CB_PEAK_BINS][2]; uint8_t peaks_known; /* bins received, in order */
    uint16_t cursor;
    uint16_t view_in, view_out;
    uint8_t dest_pad, dest_name, dest_state;
    uint8_t phrase_track, phrase_bars; CBNote notes[CB_PHRASE_NOTES]; unsigned note_count;
    struct { uint8_t engine, bars, state; } rack[CB_TRACKS];
    uint8_t kit_held, kit_hit, kit_selected, kit_colour[CB_TRACKS];
    char kit_name[CB_TRACKS][49];
    uint8_t kit_wave_mask, kit_wave[CB_TRACKS][16][2];
    unsigned updates;             /* increments on every applied message */
    uint8_t buf[64]; size_t used; bool in_sysex;
} CBLogicalState;

void cb_logical_reset(CBLogicalState *s);
/* Accept arbitrarily split MIDI bytes. Returns how many messages were applied. */
unsigned cb_logical_receive(CBLogicalState *s, const uint8_t *bytes, size_t count);
/* Play category of a Buddy Play preset (0-80), as in web/logical-state.js buddyCategory; "" if unknown. */
const char *cb_buddy_category(uint8_t preset);
/* The 6-byte request that asks the FM-1 for logical messages. */
extern const uint8_t cb_logical_request[6];
