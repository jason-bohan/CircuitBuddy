/* SPDX-License-Identifier: MPL-2.0 */
#pragma once
#include "plat.h"

enum cb_panel_record { CB_REC_OFF, CB_REC_ARMED, CB_REC_ACTIVE };

/* The UI supplies active modes, not buttons currently being pressed. The
 * transport owner supplies confirmed playback, never a clock pulse or local
 * Play press. Pass zero when transport is unknown or the link disconnects.
 * Keys are the physical key mask; MIDI notes need not match this keyboard. */
static inline void cb_panel_leds(uint32_t modes, uint32_t held_keys,
                                 int playing, enum cb_panel_record record)
{
    const uint32_t rec = 1u << B_REC;
    const uint32_t mode_mask = ((1u << NB) - 1u) & ~(rec | (1u << B_PLAY));
    uint32_t bright = modes & mode_mask;
    uint32_t dim = record == CB_REC_ARMED ? rec : 0;
    if (playing) bright |= LED_PLAY_GREEN;
    if (record == CB_REC_ACTIVE) bright |= rec;
    plat_lights(bright, held_keys & ((1u << NKEYS) - 1u), dim, 0, dim ? 1 : 0);
}
