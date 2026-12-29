// SPDX-License-Identifier: MPL-2.0
// The owner picks a native sample track. The paired FM-1 discovers Blunt on
// the loaded card, selects it with CC8 and plays the track's own MIDI channel.
// Note turns the 32 pads into Buddy Grid's two-octave keyboard (docs/SYNTH_PADS.md):
// the FM-1 plays those keys on the chosen tracks, two octaves below its own.
#include <module_common.h>
#include "../dock-log.h"

/* On host 7474 (abi 4) the picker reads, never writes, the loaded patterns to light
 * the free tracks: the request block follows the image, the handshake is MAILBOX[0]. */
MC_CAPABILITY(MC_CAP_PW, 0x3f4);
#define MAILBOX ((volatile uint32_t *)0x3f4u)

enum { BUTTON_NOTE = 9, BUTTON_MIXER = 14, BUTTON_SAMPLE_REC = 18, BUTTON_DOWN = 19, BUTTON_UP = 20, BUTTON_PROJECTS = 26, BUTTON_SHIFT = 27 };
struct picker {
    uint8_t leds[96], mask, shift, closing, send, keyboard, bend, mixer;
    uint8_t used, known, op, seq, bank, wait;   /* tracks with notes, tracks read, the read in flight */
    uint8_t running;                            /* the transport runs (clock START/PULSE until STOP) */
    uint8_t auto_pick;                          /* 1: fresh scan requested; 2: drain pre-Note read first */
    uint32_t held, release_pending;  /* accepted note still sounding after a refused off */
};
#define PICK ((struct picker *)MC_RAM)

static unsigned midi(unsigned msg) {
    const volatile uint32_t *table = (const volatile uint32_t *)0x0806a570u;
    if (mc_abi() < 3) return 0;
    uint32_t address = table[7];
    if (!(address & 1) || address < 0x08000001 || address >= 0x08080000) return 0;
    return ((uint32_t (*)(uint32_t))address)(msg);
}

/* Buddy Grid's layout: two rows per octave, black keys above white, the upper
 * octave on top. Semitone above the lower C, or -1 for a gap. */
static int piano_key(unsigned p) {
    unsigned col = p % 8, row = p / 8; int s;
    if (row & 1) s = 2*col - (col >= 3) - (col == 7);
    else { if (col == 0 || col == 3 || col == 7) return -1; s = 2*col - 1 - (col >= 4); }
    return s + (row < 2 ? 12 : 0);
}

/* Poly pressure on channel 6, as Buddy Grid sends it: key 24 + semitone, value the
 * velocity (0 releases). Pads 8 and 31 are one pitch: one attack, one release. */
static void piano(unsigned pad, unsigned vel) {
    int k = piano_key(pad);
    unsigned bit = 1u << pad, twin = pad == 8 ? 31 : pad == 31 ? 8 : 32;
    if (k < 0) return;
    /* A re-press before the off could be sent continues the sounding note.
     * Never deliver that obsolete off underneath a fresh physical hold. */
    if (vel) PICK->release_pending &= ~bit;
    if (!!(PICK->held & bit) == !!vel) return;
    if ((twin < 32 && (PICK->held >> twin & 1)) || midi(0xa5u | ((24u + (unsigned)k) << 8) | (vel << 16))) {
        PICK->held = vel ? PICK->held | bit : PICK->held & ~bit;
        PICK->release_pending &= ~bit;
    } else if (!vel) PICK->release_pending |= bit;
}
static void release_keys(void) {
    for (unsigned p = 0; p < 32; ++p) if (PICK->held >> p & 1) piano(p, 0);
}

/* Read four tracks' current patterns at a time, tracks 1-4 then 5-8, again every
 * second or so, so a pattern recorded while the picker is open is seen. */
static void read_patterns(void) {
    if (mc_abi() < 4) return;
    volatile struct mc_pw_req *q = mc_pw_block();
    unsigned word = MAILBOX[0], tag = word >> 24;
    if (PICK->op) {
        if (tag != MC_PW_D || ((word >> 16) & 255) != PICK->seq) return;
        mc_dmb();
        unsigned ok = (word & 65535) == MC_PW_OK;
        PICK->known &= (uint8_t)~(15u << (4u * PICK->bank)); /* failed/missing rows are not verified */
        if (ok) for (unsigned i = 0; i < q->n && i < 4; ++i) {
            unsigned t = q->e[i].track, notes = 0;
            if (t >= 8) continue;
            for (unsigned s = 0; s < 32; ++s) notes |= q->e[i].old[s][1];
            PICK->used = notes ? PICK->used | 1u << t : PICK->used & ~(1u << t);
            PICK->known |= 1u << t;
        }
        MAILBOX[0] = 0;
        PICK->op = 0;
        if (PICK->auto_pick == 2) {
            /* The host may have captured this reply before Note. Do not use it
             * to authorize a new lane, even if the reply itself is valid. */
            PICK->auto_pick = 1;
            PICK->known = PICK->bank = PICK->wait = 0;
            return;
        }
        if (!ok && PICK->auto_pick) PICK->known = PICK->bank = 0;
        if (ok) PICK->bank ^= 1;
        PICK->wait = !ok ? 24 : PICK->bank ? 1 : 48;
        return;
    }
    if (PICK->wait) { PICK->wait--; return; }
    if (tag && tag != MC_PW_D) return;
    q->magic = MC_PW_MAGIC;
    q->zero = 0; q->zero2 = 0;
    q->n = 4;
    for (unsigned i = 0; i < 4; ++i) { q->e[i].track = (uint8_t)(4u * PICK->bank + i); q->e[i].flags = 0; }
    q->op = PICK->op = MC_PW_READ;
    q->seq = ++PICK->seq;
    mc_dmb();
    MAILBOX[0] = (MC_PW_P << 24) | ((unsigned)PICK->seq << 16);
}

static void choose_free(void) {
    PICK->mask = (uint8_t)~PICK->used;  /* all eight read; zero is a valid result */
    PICK->auto_pick = 0;
    PICK->send = 1;
}

static unsigned announce(void) {
    unsigned mask=PICK->mask, lane=0;
    // Single-lane and close beacons also work with the first Blunt build.
    unsigned msg;
    if (!(mask & (mask-1))) {
        while (mask) { lane++; mask >>= 1; }
        msg=0x7eabu | ((0x50u+lane)<<16);
    } else {
        // Both halves of the eight-track mask arrive in one MIDI packet.
        msg=0xabu | ((124u+(mask>>7))<<8) | ((mask&127u)<<16);
    }
    return midi(msg);
}

void init(uint8_t *leds) {
    mc_clear(leds);
    mc_led_table(PICK->leds);
    PICK->mask = PICK->shift = PICK->closing = PICK->send = PICK->keyboard = PICK->bend = PICK->mixer = 0;
    PICK->held = PICK->release_pending = 0;
    PICK->used = PICK->known = PICK->op = PICK->seq = PICK->bank = PICK->wait = 0;
    PICK->running = PICK->auto_pick = 0;
}

/* The module owns every light, Play's too: follow the transport so Play stays lit green
 * while the beat runs (as Buddy Grid does). START comes at the next pulse if it already runs. */
void clock(uint8_t *leds, uint32_t event, uint32_t pos, uint32_t bpm) {
    (void)leds; (void)pos; (void)bpm;
    PICK->running = event != 3;
}

void input(uint8_t *leds, uint32_t kind, uint32_t index, uint32_t value) {
    (void)leds;
    if (PICK->closing) return;
    if (kind == 2 && index == BUTTON_SHIFT) { PICK->shift = !!value; return; }
    /* The eight Rhythm knobs play the preset's eight macros on the FM-1, as the simulator's
     * Rhythm panel does: Buddy Grid's relative knob words, AF 80+knob, 64 + detents. */
    /* Held Sample Rec: the slides and shoegaze moves on the FM-1, AF 88+knob: 1 Pitch and
     * 2 Mod slow, 3 and 4 fast, 5 Wash, 6 Echo, 7 Fuzz, 8 Swirl. */
    if (kind == 2 && index == BUTTON_SAMPLE_REC) { PICK->bend = !!value; return; }
    /* Held Mixer: knob k is track k's level, AF 48+k (as Buddy Grid's held-Mixer word). The
     * FM-1 sends a drum track its Level and turns Output for the Buddy Play tracks. */
    if (kind == 2 && index == BUTTON_MIXER) { PICK->mixer = !!value; return; }
    if (kind == 5 && index < 8 && value && PICK->mask) {
        int d = 64 + (int16_t)value;
        unsigned base = PICK->mixer ? 48u : PICK->bend ? 88u : 80u;
        midi(0xafu | ((base + index) << 8) | ((unsigned)(d < 1 ? 1 : d > 127 ? 127 : d) << 16));
        return;
    }
    /* Note with no track chosen (or Shift + Note in the simulator): one tap chooses
     * every track with no notes in its current pattern. On ABI 4, defer until both
     * banks are read and never guess if all are busy. The documented older-host
     * fallback (no pattern read) is tracks 3-8 beside Buddy Backbeat's drums.
     * The Arrhythmia host keeps Shift for its own UI, so plain Note is the gesture. */
    if (kind == 2 && value && index == BUTTON_NOTE && !PICK->keyboard && (PICK->shift || !PICK->mask)) {
        if (mc_abi() < 4) { PICK->mask = 0xfcu; PICK->send = 1; }
        else if (PICK->auto_pick) PICK->auto_pick = 0;
        else {
            /* LED cache is informational only. Both authorization reads must
             * be posted after this gesture; an older in-flight read must drain. */
            PICK->auto_pick = PICK->op ? 2 : 1;
            PICK->known = 0;
            if (!PICK->op) PICK->bank = PICK->wait = 0;
        }
        return;
    }
    if (kind == 2 && value && index == BUTTON_NOTE && (PICK->mask || PICK->keyboard)) {
        release_keys();
        PICK->keyboard = !PICK->keyboard;
        return;
    }
    if (PICK->keyboard) {
        /* The FM-1 owns the octave: send a direction, never a local offset. */
        if (kind == 2 && value && (index == BUTTON_UP || index == BUTTON_DOWN)) {
            midi(0xa5u | (127u << 8) | ((index == BUTTON_UP ? 65u : 63u) << 16));
            return;
        }
        if (kind == 1 && index < 32) {
            unsigned vel = (value & 256) ? (value & 255) / 2 : 0;
            piano(index, (value & 256) && !vel ? 1 : vel);
            return;
        }
    }
    if (index < 8 && ((kind == 1 && (value & 256)) || (kind == 2 && value))) {
        unsigned bit = 1u << index;
        /* A tap adds or removes one track: Shift never reaches a module on the Rhythm. */
        PICK->auto_pick = 0;
        PICK->mask ^= bit;
        PICK->send = 1;
    }
    if (kind == 2 && value && index == BUTTON_PROJECTS) {
        release_keys();
        PICK->auto_pick = 0;
        PICK->mask = 0; PICK->send = PICK->closing = 1;
    }
}

uint32_t frame(uint8_t *leds, uint32_t frame_no) {
    if (PICK->closing && PICK->op) {
        /* Withdraw a read not yet taken; one the host took must finish before exit. */
        unsigned tag = MAILBOX[0] >> 24;
        if (tag == MC_PW_P) { MAILBOX[0] = 0; PICK->op = 0; }
        else { read_patterns(); if (PICK->op) return 1; }
    } else if (!PICK->closing) read_patterns();
    if (!PICK->closing && PICK->auto_pick == 1 && PICK->known == 0xffu) choose_free();
    /* Retry only refused note-offs, even after returning to the track picker.
     * Projects still exits with its zero-mask/lease safety net. */
    for (unsigned p = 0; p < 32; ++p) if (PICK->release_pending >> p & 1) piano(p, 0);
    if (PICK->send || (PICK->mask && !(frame_no % 8))) PICK->send = !announce();
    /* dock-log.h: module 8, transport, Projects exit, the chosen tracks; the project byte is kept. */
    dl_frame(frame_no, 8u | PICK->running << 8 | PICK->closing << 9 | (DL->last & 0xff0000u) | (uint32_t)PICK->mask << 24);
    leds[179] = PICK->running ? 185 : 16;   /* Play's green: bright while the beat runs */
    if (PICK->keyboard) {
        /* White keys dim, black keys dimmer, every C bright (the OXI's root); held keys white. */
        for (unsigned p = 0; p < 32; ++p) {
            int k = piano_key(p);
            unsigned shift = k < 0 ? 8 : k % 12 == 0 ? 0 : p / 8 & 1 ? 2 : 3;
            if ((PICK->held & ~PICK->release_pending) >> p & 1) mc_rgb(PICK->leds, leds, p, 220, 225, 235);
            else mc_rgb(PICK->leds, leds, p, 190u >> shift, 140u >> shift, 250u >> shift);
        }
        return !PICK->closing;
    }
    for (unsigned i = 0; i < 8; ++i) {
        int selected = PICK->mask & (1u << i);
        /* Chosen white; a free track (no notes) dim green; a track with notes, or not read yet, dim blue. */
        int free = (PICK->known & ~PICK->used) >> i & 1;
        mc_rgb(PICK->leds, leds, i, selected ? 170 : 12,
               selected ? 170 : free ? 60 : 24, selected ? 170 : free ? 30 : 35);
    }
    for (unsigned p = 8; p < 32; ++p) mc_rgb(PICK->leds, leds, p, 0, 0, 0);
    return !PICK->closing;
}
