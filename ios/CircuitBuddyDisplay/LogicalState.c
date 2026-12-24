/* SPDX-License-Identifier: MPL-2.0 */
#include "LogicalState.h"
#include <string.h>

const uint8_t cb_logical_request[6] = {0xF0, 0x7D, 0x46, 0x53, CB_LOGICAL_REQUEST, 0xF7};

void cb_logical_reset(CBLogicalState *s) {
    memset(s, 0, sizeof *s);
    s->cursor = CB_CURSOR_NONE;
    s->view_out = 16383;
    for (unsigned i = 0; i < CB_TRACKS; i++) s->kit_colour[i] = i;
}

static uint16_t u14(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 7); }

static uint32_t u28(const uint8_t *p) { return u14(p) | (uint32_t)u14(p+2) << 14; }

/* p: payload after the command byte; n: its length. */
static bool apply(CBLogicalState *s, uint8_t cmd, const uint8_t *p, size_t n) {
    switch (cmd) {
    case CB_MSG_HELLO:
        if (n < 2) return false;
        s->logical = true; s->version = p[0]; s->features = p[1];
        return true;
    case CB_MSG_PAGE: {
        if (n < 5) return false;
        uint16_t rev = u14(p + 3);
        if (rev != s->revision || s->page != p[0] || s->track != p[1]) {
            /* A new page: what belonged to the old one is gone. */
            s->has_engine = s->has_organ = s->has_bass = s->has_fm = s->has_chord = s->has_buddy = false;
            s->peaks_known = 0; s->note_count = 0; s->title[0] = 0; s->cursor = CB_CURSOR_NONE;
            s->view_in = 0; s->view_out = 16383;
            s->trim_in = s->trim_out = s->loop_in = s->loop_out = s->duration_ms = 0;
            s->active_pair = s->fine = 0;
            s->dest_state = s->dest_pad = s->k1_label = s->k2_label = 0;
            s->k1_value = s->k2_value = 0; s->k1_number = s->k2_number = 0; /* as web/logical-state.js */
            s->phrase_track = s->phrase_bars = s->kit_held = s->kit_wave_mask = 0;
            memset(s->kit_name, 0, sizeof s->kit_name);
        }
        s->page = p[0]; s->track = p[1]; s->engine = p[2]; s->revision = rev;
        return true;
    }
    case CB_MSG_TITLE: {
        if (n < 1) return false;
        size_t at = (size_t)p[0] * 40, len = n - 1;
        if (at + len > CB_TITLE_MAX) return false;
        memcpy(s->title + at, p + 1, len);
        s->title[at + len] = 0;
        return true;
    }
    case CB_MSG_KNOBS:
        if (n < 8) return false;
        s->k1_label = p[0]; s->k1_value = p[1]; s->k1_number = u14(p + 2);
        s->k2_label = p[4]; s->k2_value = p[5]; s->k2_number = u14(p + 6);
        if (n == 16) { s->k1_number = u28(p+8); s->k2_number = u28(p+12); }
        return true;
    case CB_MSG_TRANSPORT:
        if (n < 7 || p[3] >= 96 || p[2] >= 16) return false;
        s->playing = p[0] & 1; s->record_mode = p[0] >> 1;
        s->bar_origin = n == 10 ? (u14(p+7) + ((uint32_t)p[9] << 14)) * 64 : 0;
        s->bar = p[1]; s->step = p[2]; s->tick = p[3]; s->bpm_x10 = u14(p + 4);
        return true;
    case CB_MSG_ENGINE:
        if (n < 7 || p[1] > 3 || p[5] > 1 || p[6] > 3) return false;
        s->has_engine = true; s->scan = p[0]; s->chorus = p[1]; s->tone = p[2];
        s->cutoff = p[3]; s->resonance = p[4]; s->poly = p[5]; s->arp = p[6];
        s->has_chord = n >= 11 && p[7] < 10 && p[8] < 4 && p[9] < 4 && (p[10] == 0 || (p[10] >= 29 && p[10] <= 103));
        if (s->has_chord) { s->chord_quality = p[7]; s->chord_voicing = p[8]; s->chord_strum = p[9]; s->chord_root = p[10]; }
        s->has_fm = n >= 15 && p[11] < 8 && p[12] < 128 && p[13] < 128 && p[14] < 128;
        if (s->has_fm) { s->fm_ratio = p[11]; s->fm_depth = p[12]; s->fm_feedback = p[13]; s->fm_decay = p[14]; }
        s->has_organ = s->engine == 7 && n >= 17 && p[15] < 4 && p[16] < 128;
        if (s->has_organ) { s->organ_stops = p[15]; s->organ_speed = p[16]; }
        /* Bytes 17-23 (Bass page only): env mod, decay, accent, drive, wave, slide, preset (16: Custom). */
        s->has_bass = s->engine == 4 && n >= 24 && p[17] < 128 && p[18] < 128 && p[19] < 128 && p[20] < 128
                      && p[21] < 128 && p[22] < 128 && p[23] <= 16;
        if (s->has_bass) { s->bass_envmod = p[17]; s->bass_decay = p[18]; s->bass_accent = p[19]; s->bass_drive = p[20];
                           s->bass_wave = p[21]; s->bass_slide = p[22]; s->bass_preset = p[23]; }
        return true;
    case CB_MSG_STATUS:
        if (n < 5) return false;
        s->has_status = true; s->cpu_pct = p[0]; s->xruns = u14(p + 1);
        s->wave_read_phase = n == 12 && p[5]>=1 && p[5]<=3 ? p[5] : 0;
        s->wave_read_ms = s->wave_read_phase == 2 ? u28(p+6) : 0;
        s->wave_read_misses = s->wave_read_phase == 2 ? u14(p+10) : 0;
        return true;
    case CB_MSG_MARKERS:
        if (n < 11 || u14(p) >= u14(p + 2) || u14(p + 4) >= u14(p + 6)) return false;
        s->trim_in = u14(p); s->trim_out = u14(p + 2); s->loop_in = u14(p + 4); s->loop_out = u14(p + 6);
        s->active_pair = p[8] & 1; s->fine = (p[8] >> 1) & 1; s->duration_ms = n == 15 ? u28(p+11) : u14(p+9);
        return true;
    case CB_MSG_VIEW:
        if (n != 4 || u14(p) >= u14(p + 2)) return false;
        s->view_in = u14(p); s->view_out = u14(p + 2); s->peaks_known = 0;
        return true;
    case CB_MSG_PEAKS: {
        if (n < 1 || (n - 1) % 2) return false;
        unsigned first = p[0], count = (unsigned)(n - 1) / 2;
        if (first + count > CB_PEAK_BINS || first > s->peaks_known) return false; /* gap: wait for a resend */
        for (unsigned i = 0; i < count; i++) { s->peaks[first + i][0] = p[1 + 2 * i]; s->peaks[first + i][1] = p[2 + 2 * i]; }
        if (first + count > s->peaks_known) s->peaks_known = (uint8_t)(first + count);
        return true;
    }
    case CB_MSG_CURSOR:
        if (n < 2) return false;
        s->cursor = u14(p);
        return true;
    case CB_MSG_DESTINATION:
        if (n < 3 || p[0] < 1 || p[0] > 8) return false;
        s->dest_pad = p[0]; s->dest_name = p[1]; s->dest_state = p[2];
        return true;
    case CB_MSG_PHRASE: {
        /* track, bars, bar index (bit 6: continues the previous message for this bar),
         * then notes of 7 bytes. The first message for a bar replaces that bar's notes. */
        if (n < 3 || (n - 3) % 7 || p[1] < 1) return false;
        unsigned bar = p[2] & 63, more = p[2] >> 6 & 1, lo = bar * 96u, hi = lo + 96u;
        if (bar >= p[1]) return false;
        if (p[0] != s->phrase_track) s->note_count = 0;
        bool shorter = p[1] < s->phrase_bars;
        s->phrase_track = p[0]; s->phrase_bars = p[1];
        if (!more || shorter) {
            unsigned keep = 0;
            for (unsigned i = 0; i < s->note_count; i++)
                if (s->notes[i].start < p[1]*96u && (more || s->notes[i].start < lo || s->notes[i].start >= hi)) s->notes[keep++] = s->notes[i];
            s->note_count = keep;
        }
        for (size_t i = 3; i + 7 <= n && s->note_count < CB_PHRASE_NOTES; i += 7) {
            CBNote note = {u14(p + i), u14(p + i + 2), p[i + 4], p[i + 5], p[i + 6]};
            if (note.start < lo || note.start >= hi || note.pitch < 29 || note.pitch > 103 || !note.length) continue;
            s->notes[s->note_count++] = note;
        }
        return true;
    }
    case CB_MSG_RACK:
        if (n < 3 * CB_TRACKS) return false;
        for (unsigned t = 0; t < CB_TRACKS; t++) {
            s->rack[t].engine = p[3 * t]; s->rack[t].bars = p[3 * t + 1]; s->rack[t].state = p[3 * t + 2] & 3;
        }
        return true;
    case CB_MSG_BUDDY: {
        if (n != 48 || s->page != CB_PAGE_BUDDY_PLAY || u14(p) != s->revision ||
            (p[2] > 80 && p[2] != 127) || p[3] >= 5 || p[4] >= 20 || p[5] > 7 ||
            (p[6] > 31 && p[6] != 127) || (p[7] != 2 && p[7] != 12) ||
            !u14(p+8) || p[11] > 1) return false;
        unsigned mask=u14(p+10);
        const uint8_t *knobs=p+12,*phases=p+32,*pitches=p+40;
        for (unsigned i=14;i<19;i++) if(knobs[i]!=0 && knobs[i]!=127) return false;
        if(knobs[19]!=0 && knobs[19]!=63 && knobs[19]!=127) return false;
        for(unsigned i=0;i<8;i++){
            if(phases[i]>3 || (!!(mask&(1u<<i)) != (phases[i]!=0)) ||
               (phases[i]>=2 ? pitches[i]<29 || pitches[i]>103 : pitches[i]!=0)) return false;
        }
        s->has_buddy=true; s->buddy_preset=p[2]; s->buddy_page=p[3]; s->buddy_focus=p[4];
        s->buddy_flags=p[5]; s->buddy_pack=p[6]; s->buddy_pitch_range=p[7];
        s->buddy_mod_ms=u14(p+8); s->buddy_mask=(uint16_t)mask;
        memcpy(s->buddy_knobs,knobs,20);memcpy(s->buddy_phases,phases,8);memcpy(s->buddy_pitches,pitches,8);
        return true;
    }
    case CB_MSG_PADNAME:
        if (s->page != CB_PAGE_KIT || n < 1 || n > 49 || p[0] >= CB_TRACKS) return false;
        for (size_t i=1;i<n;i++) if (p[i]<32 || p[i]>126) return false;
        memcpy(s->kit_name[p[0]],p+1,n-1);
        s->kit_name[p[0]][n-1]=0;
        return true;
    case CB_MSG_PADPEAKS:
        if (s->page != CB_PAGE_KIT || n != 33 || p[0] >= CB_TRACKS) return false;
        for (size_t i=1;i<n;i+=2) if (p[i]>p[i+1]) return false;
        memcpy(s->kit_wave[p[0]],p+1,32);
        s->kit_wave_mask |= 1u << p[0];
        return true;
    case CB_MSG_KIT:
        if (n < 3 + CB_TRACKS || p[2] > 7) return false;
        s->kit_held = p[0] | (p[1] & 1) << 7; s->kit_hit = (p[1] >> 1) & 7; s->kit_selected = p[2];
        memcpy(s->kit_colour, p + 3, CB_TRACKS);
        return true;
    }
    return false;
}

unsigned cb_logical_receive(CBLogicalState *s, const uint8_t *bytes, size_t count) {
    unsigned applied = 0;
    for (size_t i = 0; i < count; i++) {
        uint8_t b = bytes[i];
        if (b >= 0xF8) continue; /* MIDI clock may arrive inside SysEx. */
        if (b == 0xF0) { s->in_sysex = true; s->used = 0; continue; }
        if (!s->in_sysex) continue;
        if (b == 0xF7) {
            s->in_sysex = false;
            /* 7D 46 53 cmd payload… (pixel rows, cmd 1, belong to DisplayFrame.c) */
            if (s->used >= 4 && s->buf[0] == 0x7D && s->buf[1] == 0x46 && s->buf[2] == 0x53 && s->buf[3] >= 0x10
                && apply(s, s->buf[3], s->buf + 4, s->used - 4)) { applied++; s->updates++; }
            continue;
        }
        if (b & 0x80) { s->in_sysex = false; continue; } /* status byte inside SysEx: drop the message */
        if (s->used < sizeof s->buf) s->buf[s->used++] = b; else s->in_sysex = false;
    }
    return applied;
}

/* Buddy Play's 81 presets in firmware/buddy-play-names.h order fall into Play's six
   categories, one Rhythm pack each (tools/stage_buddy_play.py). BUDDY carries the preset,
   so naming its category needs no FM-1 bytes; the pack number differs from card to card. */
const char *cb_buddy_category(uint8_t preset){
    static const struct {const char *name; uint8_t first;} categories[]={
        {"Lead",0},{"Bass",10},{"Pad",25},{"Keys",46},{"SFX",59},{"Kits",71}};
    if(preset>80)return "";
    unsigned i=sizeof categories/sizeof categories[0];
    while(preset<categories[--i].first){}
    return categories[i].name;
}
