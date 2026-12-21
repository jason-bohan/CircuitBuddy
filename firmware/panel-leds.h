/* SPDX-License-Identifier: MPL-2.0 */
#pragma once
#include "plat.h"

enum cb_panel_record { CB_REC_OFF, CB_REC_ARMED, CB_REC_ACTIVE };

/* The UI supplies active modes, not buttons currently being pressed. The
 * transport owner supplies confirmed playback, never a clock pulse or local
 * Play press. Pass zero when transport is unknown or the link disconnects.
 * Keys are the physical key mask to light (held or sounding); MIDI notes need
 * not match this keyboard.
 * Every other button glows dim (plat_leds' glow level, DIM HI), so the
 * panel never goes dark. PLAY stays fully dark while stopped: a glowing Play
 * would read as a stopped blink. Armed Rec takes the mid level, above the glow. */
static inline void cb_panel_leds(uint32_t modes, uint32_t lit_keys,
                                 int playing, enum cb_panel_record record)
{
    const uint32_t rec = 1u << B_REC, play = 1u << B_PLAY;
    const uint32_t all = (1u << NB) - 1u;
    const uint32_t mode_mask = all & ~(rec | play);
    uint32_t bright = modes & mode_mask;
    uint32_t mid = record == CB_REC_ARMED ? rec : 0;
    if (playing) bright |= LED_PLAY_GREEN;
    if (record == CB_REC_ACTIVE) bright |= rec;
    uint32_t dim = all & ~(bright | play | mid);
    plat_lights(bright, lit_keys & ((1u << NKEYS) - 1u), dim, 0, 2);
    plat_lights_mid(mid, 0);
}
