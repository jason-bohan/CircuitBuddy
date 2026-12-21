// SPDX-License-Identifier: MPL-2.0
// The owner picks a native sample track. The paired FM-1 discovers Blunt on
// the loaded card, selects it with CC8 and plays the track's own MIDI channel.
// Note turns the 32 pads into Buddy Grid's two-octave keyboard (docs/SYNTH_PADS.md):
// the FM-1 plays those keys on the chosen tracks, two octaves below its own.
#include <module_common.h>

enum { BUTTON_NOTE = 9, BUTTON_DOWN = 19, BUTTON_UP = 20, BUTTON_PROJECTS = 26, BUTTON_SHIFT = 27 };
struct picker { uint8_t leds[96], mask, shift, closing, send, keyboard; uint32_t held; };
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
    if (k < 0 || !!(PICK->held & bit) == !!vel) return;
    if ((twin < 32 && (PICK->held >> twin & 1)) || midi(0xa5u | ((24u + (unsigned)k) << 8) | (vel << 16)))
        PICK->held = vel ? PICK->held | bit : PICK->held & ~bit;
}
static void release_keys(void) {
    for (unsigned p = 0; p < 32; ++p) if (PICK->held >> p & 1) piano(p, 0);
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
    PICK->mask = PICK->shift = PICK->closing = PICK->send = PICK->keyboard = 0;
    PICK->held = 0;
}

void input(uint8_t *leds, uint32_t kind, uint32_t index, uint32_t value) {
    (void)leds;
    if (PICK->closing) return;
    if (kind == 2 && index == BUTTON_SHIFT) { PICK->shift = !!value; return; }
    /* Shift + Note: one tap chooses tracks 3-8, six voices beside Buddy Backbeat's drums. */
    if (kind == 2 && value && index == BUTTON_NOTE && PICK->shift && !PICK->keyboard) {
        PICK->mask = 0xfcu; PICK->send = 1;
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
        PICK->mask = PICK->shift ? PICK->mask ^ bit : bit;
        PICK->send = 1;
    }
    if (kind == 2 && value && index == BUTTON_PROJECTS) {
        release_keys();
        PICK->mask = 0; PICK->send = PICK->closing = 1;
    }
}

uint32_t frame(uint8_t *leds, uint32_t frame_no) {
    if (PICK->send || (PICK->mask && !(frame_no % 8))) PICK->send = !announce();
    if (PICK->keyboard) {
        /* White keys dim, black keys dimmer, every C bright (the OXI's root); held keys white. */
        for (unsigned p = 0; p < 32; ++p) {
            int k = piano_key(p);
            unsigned shift = k < 0 ? 8 : k % 12 == 0 ? 0 : p / 8 & 1 ? 2 : 3;
            if (PICK->held >> p & 1) mc_rgb(PICK->leds, leds, p, 220, 225, 235);
            else mc_rgb(PICK->leds, leds, p, 190u >> shift, 140u >> shift, 250u >> shift);
        }
        return !PICK->closing;
    }
    for (unsigned i = 0; i < 8; ++i) {
        int selected = PICK->mask & (1u << i);
        mc_rgb(PICK->leds, leds, i, selected ? 170 : 12,
               selected ? 170 : 24, selected ? 170 : 35);
    }
    for (unsigned p = 8; p < 32; ++p) mc_rgb(PICK->leds, leds, p, 0, 0, 0);
    return !PICK->closing;
}
