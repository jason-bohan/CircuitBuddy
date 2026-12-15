/* SPDX-License-Identifier: MPL-2.0 */
/* Buddy Play: eight samples from the active Rhythm pack on sample track 1. */
#include <module_common.h>

enum { TRACK = 0, DOWN = 19, UP = 20, PROJECTS = 26, NO_PAD = 255 };
enum { SAMPLE_SLOT = 0, SAMPLE_START = 7, LP_CUTOFF = 12 };
struct player {
    uint8_t pad_led[96], selected, sounding_pad, note, exit, refused, start, cutoff;
    int8_t octave;
};
#define PLAYER ((struct player *)MC_RAM)
_Static_assert(sizeof(struct player) <= 768, "module RAM");

/* Host ABI 3 word 5 queues an absolute 7-bit channel parameter. */
static unsigned set_param(unsigned index, unsigned value) {
    const volatile uint32_t *host = (const volatile uint32_t *)0x0806a570u;
    if (mc_abi() < 3) return 0;
    uint32_t fn = host[5];
    if (!(fn & 1) || fn < 0x08000001u || fn >= 0x08080000u) return 0;
    return ((uint32_t (*)(uint32_t,uint32_t,uint32_t))fn)(TRACK, index, value);
}

/* The bottom row is C D E F G A B C. Its accidentals are directly above. */
static int semitone(unsigned pad) {
    unsigned col = pad % 8;
    if (pad >= 24 && pad < 32) return 2*col - (col >= 3) - (col == 7);
    if (pad >= 16 && pad < 24 && col != 0 && col != 3 && col != 7)
        return 2*col - 1 - (col >= 4);
    return -1;
}

static void release(void) {
    if (PLAYER->sounding_pad != NO_PAD) {
        mc_note_port(TRACK, PLAYER->note, 0);
        PLAYER->sounding_pad = NO_PAD;
    }
}

void init(uint8_t *leds) {
    mc_clear(leds);
    mc_led_table(PLAYER->pad_led);
    PLAYER->selected = PLAYER->exit = PLAYER->refused = 0;
    PLAYER->octave = 0;
    PLAYER->start = 0;
    PLAYER->cutoff = 127;
    PLAYER->sounding_pad = NO_PAD;
}

void input(uint8_t *leds, uint32_t kind, uint32_t index, uint32_t value) {
    (void)leds;
    if (PLAYER->exit) return;
    if (kind == 5 && (index == 1 || index == 6) && (int16_t)value) {
        uint8_t *current = index == 1 ? &PLAYER->start : &PLAYER->cutoff;
        unsigned next = mc_clamp(*current, value, 0, 127);
        if (set_param(index == 1 ? SAMPLE_START : LP_CUTOFF, next)) {
            *current = next;
            PLAYER->refused = 0;
        } else PLAYER->refused = 20;
        return;
    }
    if (kind == 2 && value) {
        if (index == DOWN && PLAYER->octave > -2) PLAYER->octave--;
        if (index == UP && PLAYER->octave < 2) PLAYER->octave++;
        if (index == PROJECTS) { release(); PLAYER->exit = 1; }
        return;
    }
    if (kind != 1 || index >= 32) return;
    if (!(value & 256)) {
        if (index == PLAYER->sounding_pad) release();
        return;
    }
    int key = semitone(index);
    if (index >= 8 && key < 0) return;
    /* Pickers always audition at native speed. Only the keys transpose. */
    unsigned slot = index < 8 ? index : PLAYER->selected;
    unsigned note = index < 8 ? 60 : 60 + 12*PLAYER->octave + key;
    unsigned velocity = (value & 255)/2;
    release();
    if (set_param(SAMPLE_SLOT, slot)) {
        PLAYER->selected = slot;
        /* The SDK's default rec=0 auditions locally, even if stock Rec is armed. */
        if (mc_note_port(TRACK, note, velocity ? velocity : 1)) {
            PLAYER->sounding_pad = index;
            PLAYER->note = note;
            PLAYER->refused = 0;
            return;
        }
    }
    PLAYER->refused = 20;
}

void clock(uint8_t *leds, uint32_t event, uint32_t pos, uint32_t bpm) {
    (void)leds; (void)pos; (void)bpm;
    if (event == 1 || event == 3) release();
}

uint32_t frame(uint8_t *leds, uint32_t frame_no) {
    (void)frame_no;
    for (unsigned pad = 0; pad < 32; pad++) {
        unsigned r=0, g=0, b=0;
        if (pad == PLAYER->selected && PLAYER->refused) r=160;
        else if (pad == PLAYER->selected || pad == PLAYER->sounding_pad) r=g=b=200;
        else if (pad < 4) { r=45; g=16; b=65; }
        else if (pad < 8) { r=65; g=29; b=8; }
        else if (semitone(pad) >= 0) {
            g=pad >= 24 ? 40 : 12;
            b=pad >= 24 ? 52 : 18;
        }
        mc_rgb(PLAYER->pad_led, leds, pad, r,g,b);
    }
    if (PLAYER->refused) PLAYER->refused--;
    return !PLAYER->exit;
}
