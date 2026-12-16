// SPDX-License-Identifier: MPL-2.0
// The owner picks a native sample track. The paired FM-1 discovers Blunt on
// the loaded card, selects it with CC8 and plays the track's own MIDI channel.
#include <module_common.h>

struct picker { uint8_t leds[96], mask, shift, closing, send; };
#define PICK ((struct picker *)MC_RAM)

static unsigned announce(void) {
    const volatile uint32_t *table = (const volatile uint32_t *)0x0806a570u;
    if (mc_abi() < 3) return 0;
    uint32_t address = table[7];
    if (!(address & 1) || address < 0x08000001 || address >= 0x08080000) return 0;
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
    return ((uint32_t (*)(uint32_t))address)(msg);
}

void init(uint8_t *leds) {
    mc_clear(leds);
    mc_led_table(PICK->leds);
    PICK->mask = PICK->shift = PICK->closing = PICK->send = 0;
}

void input(uint8_t *leds, uint32_t kind, uint32_t index, uint32_t value) {
    (void)leds;
    if (PICK->closing) return;
    if (kind == 2 && index == 27) { PICK->shift = !!value; return; }
    if (index < 8 && ((kind == 1 && (value & 256)) || (kind == 2 && value))) {
        unsigned bit = 1u << index;
        PICK->mask = PICK->shift ? PICK->mask ^ bit : bit;
        PICK->send = 1;
    }
    if (kind == 2 && value && index == 26) {
        PICK->mask = 0; PICK->send = PICK->closing = 1;
    }
}

uint32_t frame(uint8_t *leds, uint32_t frame_no) {
    if (PICK->send || (PICK->mask && !(frame_no % 8))) PICK->send = !announce();
    for (unsigned i = 0; i < 8; ++i) {
        int selected = PICK->mask & (1u << i);
        mc_rgb(PICK->leds, leds, i, selected ? 170 : 12,
               selected ? 170 : 24, selected ? 170 : 35);
    }
    return !PICK->closing;
}
