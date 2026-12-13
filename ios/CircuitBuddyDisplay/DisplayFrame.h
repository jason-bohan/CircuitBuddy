/* SPDX-License-Identifier: MPL-2.0 */
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum { CB_SIDE = 240 };
typedef struct {
    uint8_t rgbx[CB_SIDE][CB_SIDE][4];
    uint8_t received[CB_SIDE][CB_SIDE / 8];
    unsigned pixel_count;
    uint8_t message[64]; /* CircuitBuddy sends at most 58 bytes per fragment. */
    size_t used;
} CBDisplayFrame;

/* Accept arbitrarily split MIDI bytes. True when any complete row fragment was applied. */
bool cb_display_receive(CBDisplayFrame *frame, const uint8_t *bytes, size_t count);
typedef enum { CB_SQUARE, CB_WAVEFORM, CB_JACQUARD, CB_PIANO_ROLL } CBDisplayLayout;
CBDisplayLayout cb_display_layout(const CBDisplayFrame *frame);
int cb_display_step(const CBDisplayFrame *frame);
